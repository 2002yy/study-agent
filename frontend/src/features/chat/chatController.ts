import { humanizeUiError } from "../../utils/uiLabels";
import { requestUuid } from "./requestUuid";
import { answerCopyText } from "../answer-ui/answerUiProtocol";
import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import {
  archiveSession,
  cancelChatResearchRuns,
  cancelChatTurn,
  createNewSession,
  loadSessionDetail,
  hasMemoryInScope,
  sendChatStream,
  steerResearchRun,
  queueResearchFollowup,
  completeResearchFollowup,
  loadResearchQueue,
} from "../../api";
import { operationRegistry } from "../../app/operationRegistry";
import { mergeResearchProgress } from "../web-lookup/researchApproach";
import { mergeResearchReplies } from "../web-lookup/researchReplies";
import { emptyTiming, mergeTiming, type ResearchTimingState, type TimingEvent } from "../web-lookup/researchTiming";
import { useWorkspace } from "../../app/WorkspaceProvider";
import type { StreamRecoveryState } from "../../app/workspaceReducer";
import type {
  ChatMessage,
  ChatResearchProgress,
  ChatResearchReply,
  ChatResponse,
  ChatSettings,
  RagSettings,
  SessionDetailResponse,
} from "../../types";
import {
  buildContinuationHistory,
  buildRetryHistory,
  sanitizeSingleChatMessages,
  seedMessages,
  tailInterruptedTurn,
  toChatHistoryPayload,
} from "../single-chat/chatHistory";
import { evidenceFromResponse, evidenceFromSessionTurns, pedagogySummaryFromSnapshot } from "../evidence/evidenceHelpers";
import { phaseTrail } from "../pedagogy/pedagogyLabels";
import { turnStatusCopy } from "./turnStatusCopy";
import { openers } from "../roles/fishTopics";
import { observeResearchAnswer, observeTurnStatus, readTurnStatus, type AnswerOwner } from "./observeResearchAnswer";

const WEB_CONSENT_MARKER = "__STUDY_AGENT_WEB_CONSENT__";

type ControllerOptions = {
  chatSettings: ChatSettings;
  chatSettingsDefaults: ChatSettings;
  setChatSettings: Dispatch<SetStateAction<ChatSettings>>;
  ragSettings: RagSettings;
  ragSettingsDefaults: RagSettings;
  setRagSettings: Dispatch<SetStateAction<RagSettings>>;
  ragEnabled: boolean;
  setRagEnabled: Dispatch<SetStateAction<boolean>>;
  keepCurrentRole: boolean;
  setKeepCurrentRole: Dispatch<SetStateAction<boolean>>;
  conversationInstruction: (question: string) => string;
  setConversationInstruction: Dispatch<SetStateAction<string>>;
  webLookupSource: string;
  webLookupRunId?: string;
  useWebLookup: boolean;
  webPolicy?: string;
  // G16: memory ask inputs resolved from runtime settings + memory status.
  // Consent state is checked per-send against the backend session detail.
  memoryPolicy?: string;
  memoryAvailable?: boolean;
  setUseWebLookup: Dispatch<SetStateAction<boolean>>;
  setInput: Dispatch<SetStateAction<string>>;
  setOperationError: Dispatch<SetStateAction<string>>;
  clearChatArtifacts: () => void;
  refresh: () => Promise<void>;
  onResearchRunDiscovered: (runId: string, refresh?: boolean) => void;
};

type SendOptions = {
  restoredOperation?: { runId: string; operationId: string };
  openerIndex?: number;
  continuationOfTurnId?: string;
  answerRunId?: string;
  onCompleted?: (turnId: string) => Promise<void>;
  retryOfTurnId?: string;
  partialReply?: string;
  turnId?: string;
  attachmentIds?: string[];
};

// Two tabs observing the same execution must agree on the identity of a
// repeated submit, including a retry after the acknowledgement was lost.
async function sharedRequestId(operation: NonNullable<SendOptions["restoredOperation"]>,
  kind: "steer" | "queue", content: string, attachments: string[]) {
  const payload = JSON.stringify([operation.runId, operation.operationId, kind, content.trim(), attachments]);
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(payload));
  return kind + "_" + Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
}

export function createEmptyRag(): ChatResponse["rag"] {
  return {
    status: "waiting",
    query: "",
    retrieval_mode: "",
    reason: "",
    context: "",
    sources: "",
    result_count: 0,
    results: [],
    debug: {},
    attempts: [],
    rewritten_query: "",
  };
}

export function useChatController(options: ControllerOptions) {
  const { state, dispatch } = useWorkspace();
  const [isSending, setIsSending] = useState(false);
  const [researchProgress, setResearchProgress] = useState<ChatResearchProgress | null>(null);
  const [researchReplies, setResearchReplies] = useState<ChatResearchReply[]>([]);
  const [isSteering, setIsSteering] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const stoppingRef = useRef(false);
  const steeringInFlightRef = useRef(false);
  const sendingRef = useRef(false);
  const answerReader = useRef<AbortController | null>(null);
  const [waitingAnswer, setWaitingAnswer] = useState<AnswerOwner | null>(null);
  const [restoredAnswerId, setRestoredAnswerId] = useState<string>();
  const stopReadingAnswer = useCallback(() => {
    answerReader.current?.abort();
    answerReader.current = null;
    setWaitingAnswer(null);
    setRestoredAnswerId(undefined);
  }, []);
  // Replaying effects in StrictMode is not navigation. Only a new request,
  // send or transition supersedes a one-shot session load.
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      answerReader.current?.abort();
    };
  }, []);
  const researchProgressRef = useRef<ChatResearchProgress | null>(null);
  const researchRepliesRef = useRef<ChatResearchReply[]>([]);
  // Latency marks for the current turn, all from one browser monotonic clock.
  const researchTimingRef = useRef<ResearchTimingState>(emptyTiming());
  // An index into the local catalog, never another stored chat message.
  const [usedOpener, setUsedOpener] = useState<{session: string; turn: string; index: number} | null>(null);
  // The turn this window observes, so a previous answer cannot report into it.
  const [answerTurnId, setAnswerTurnId] = useState<string | null>(null);
  const noteTiming = (event: TimingEvent) => {
    researchTimingRef.current = mergeTiming(researchTimingRef.current, event);
  };
  // Reported by the component that actually renders a reply, per content state.
  const onReplyVisible = (reply: ChatResearchReply, at: number) => {
    noteTiming({ kind: "reply_visible", at, reply });
    publishTiming();
  };
  // Reported by the component that renders the final answer, not by the event.
  const onAnswerVisible = (turnId?: string) => {
    noteTiming({ kind: "answer_visible", at: performance.now(), turnId });
    publishTiming();
  };
  const publishTiming = () => {
    if (import.meta.env.DEV) {
      (window as unknown as { __studyAgentTimings?: ResearchTimingState }).__studyAgentTimings =
        researchTimingRef.current;
    }
  };

  const sessionEpoch = useRef(0);
  const supplementAttemptRef = useRef<{ runId: string; content: string; id: string; kind: "steer" | "queue"; attachmentKey?: string } | null>(null);
  const activeTurnIdRef = useRef<string | null>(null);
  // G18: the run id of an in-flight deep-research journey; while set, main
  // input messages become mid-run steering (decision 12).
  const deepRunIdRef = useRef<string | null>(null);
  // G12 decision 13: the server is the only writer of partial replies. The
  // controller only reflects durable turn states; commitTurn is gone.
  const stopRef = useRef<(() => void) | null>(null);

  const cancelActiveResearch = useCallback((turnId: string) => {
    const epoch = sessionEpoch.current;
    void cancelChatResearchRuns(turnId)
      .then((runs) => {
        const runId = runs[0]?.id;
        if (runId && sessionEpoch.current === epoch) {
          setResearchProgress(null);
          options.onResearchRunDiscovered(runId, true);
        }
      })
      .catch(() => undefined);
  }, [options.onResearchRunDiscovered]);

  const setMessages: Dispatch<SetStateAction<ChatMessage[]>> = useCallback(
    (value) => dispatch({ type: "SET_CHAT_MESSAGES", value }),
    [dispatch]
  );
  const setLastChat: Dispatch<SetStateAction<ChatResponse | null>> = useCallback(
    (value) => dispatch({ type: "SET_LAST_CHAT", value }),
    [dispatch]
  );
  const setStreamRecovery = useCallback(
    (value: StreamRecoveryState | null) => dispatch({ type: "SET_STREAM_RECOVERY", value }),
    [dispatch]
  );
  const setThreadId = useCallback(
    (threadId?: string) => dispatch({ type: "SET_ACTIVE_CHAT_THREAD", threadId }),
    [dispatch]
  );
  const transitionSession = useCallback(
    (
      threadId: string,
      messages: ChatMessage[],
      lastChat: ChatResponse | null,
      streamRecovery: StreamRecoveryState | null = null
    ) => {
      // Switching / restoring a session must not leak another run's research
      // opening into the new one.
      stopReadingAnswer();
      operationRegistry.invalidate("chat");
      activeTurnIdRef.current = null;
      stopRef.current = null;
      sendingRef.current = false;
      setIsSending(false);
      stoppingRef.current = false;
      setIsStopping(false);
      setResearchProgress(null);
      researchProgressRef.current = null;
      researchRepliesRef.current = [];
      setResearchReplies([]);
      deepRunIdRef.current = null;
      sessionEpoch.current += 1;
      supplementAttemptRef.current = null;
      steeringInFlightRef.current = false;
      setIsSteering(false);
      return dispatch({
        type: "TRANSITION_CHAT_SESSION",
        threadId,
        messages,
        lastChat,
        streamRecovery,
      });
    },
    [dispatch, stopReadingAnswer]
  );

  const cancelWorkspaceRuns = useCallback(() => {
    stopReadingAnswer();
    sessionEpoch.current += 1;
    deepRunIdRef.current = null;
    steeringInFlightRef.current = false;
    setIsSteering(false);
    const activeTurnId = activeTurnIdRef.current;
    if (activeTurnId) void cancelChatResearchRuns(activeTurnId).catch(() => undefined);
    activeTurnIdRef.current = null;
    stopRef.current = null;
    stoppingRef.current = false;
    setIsStopping(false);
    operationRegistry.invalidate("chat");
    sendingRef.current = false;
    setIsSending(false);
  }, [stopReadingAnswer]);

  const send = async (
    question: string,
    historyBase = state.chatMessages,
    extraOpts: SendOptions = {}
  ) => {
    const answerOnly = !!extraOpts.answerRunId;
    if (!question.trim()) return false;
    if (answerOnly && (sendingRef.current || waitingAnswer || options.webPolicy === "off")) return false;
    const needsConsent = answerOnly && options.webPolicy === "ask";
    if (needsConsent && !window.confirm("允许将上次已读的网页资料交给模型生成回答吗？不会重新搜索。")) return false;
    if (sendingRef.current && stoppingRef.current) return false;

    // G18 decision 12: while a deep-research run is streaming, a message from
    // the main input becomes mid-run steering instead of a new chat turn.
    const restored = extraOpts.restoredOperation;
    const steeringRun = restored?.runId ?? (sendingRef.current ? deepRunIdRef.current : null);
    if (steeringRun) {
      if (steeringInFlightRef.current) return false;
      const runId = steeringRun;
      const epoch = sessionEpoch.current;
      const previousAttempt = supplementAttemptRef.current;
      const attachmentIds = [...new Set(extraOpts.attachmentIds ?? [])].sort();
      const attachmentKey = JSON.stringify(attachmentIds);
      let requestId = previousAttempt?.kind === "steer" && previousAttempt.runId === runId && previousAttempt.content === question && previousAttempt.attachmentKey === attachmentKey
        ? previousAttempt.id : `steer_${requestUuid()}`;
      supplementAttemptRef.current = { runId, content: question, id: requestId, kind: "steer", attachmentKey };
      steeringInFlightRef.current = true;
      setIsSteering(true);
      // T0 is the moment the user submits, before any network or persistence
      // time: measuring from the server's acknowledgement would understate it.
      const submittedAt = performance.now();
      try {
        const operationId = restored?.operationId ?? researchProgressRef.current?.supplement_operation_id ?? undefined;
        if (operationId) requestId = await sharedRequestId({ runId, operationId }, "steer", question, attachmentIds);
        if (sessionEpoch.current !== epoch) return false;
        const response = await steerResearchRun(runId, question, { requestId, operationId, ...(attachmentIds.length ? { attachmentIds } : {}) });
        if (sessionEpoch.current !== epoch) return false;
        const context = response.research_context ?? {};
        const entries = (context.claim_engine_steering ?? (context.deep as { steering?: unknown[] } | undefined)?.steering ?? []) as
          Array<{ id?: string; request_id?: string; content: string; received_at?: string; status?: "pending" | "applied" | "late"; incorporated_in_round?: number | null }>;
        const receipt = entries.find(entry => entry.request_id === requestId);
        if (!receipt) throw new Error("服务端未返回追加要求的接收记录");
        const id = receipt.id ?? `${receipt.received_at ?? ""}:${receipt.content}`;
        const streamedReceipt = researchProgressRef.current?.steering?.find(entry => entry.id === id);
        setMessages((current) => current.some(m => m.researchSteering?.id === id) ? current : [
          ...current,
          {
            role: "user" as const,
            content: question,
            avatarRole: "user" as const,
            transient: true,
            turnId: activeTurnIdRef.current ?? undefined,
            researchSteering: { runId, id, status: streamedReceipt?.status ?? receipt.status ??
              (receipt.incorporated_in_round != null ? "applied" : "pending"),
              ...(streamedReceipt?.effects ? { effects: streamedReceipt.effects } : {}) },
          },
        ]);
        options.setInput(current => current.trim() === question.trim() ? "" : current);
        options.setOperationError("");
        supplementAttemptRef.current = null;
        noteTiming({ kind: "submit", at: submittedAt, steeringId: id });
        return true;
      } catch (error) {
        if (sessionEpoch.current !== epoch) return false;
        options.setOperationError(
          `研究方向注入失败：${error instanceof Error ? error.message : "未知错误"}`
        );
        return false;
      } finally {
        if (sessionEpoch.current === epoch) {
          steeringInFlightRef.current = false;
          setIsSteering(false);
        }
      }
    }
    if (sendingRef.current || waitingAnswer) return false;
    stopReadingAnswer();

    const operationOwner = state.activeChatThreadId;
    const { operationId, controller: abortController, generationId } = operationRegistry.start(
      "chat",
      operationOwner
    );
    const isCurrent = () =>
      operationRegistry.isCurrent(operationId, generationId, operationOwner);
    const isOwned = () =>
      operationRegistry.isOwned(operationId, generationId, operationOwner);
    sessionEpoch.current += 1;
    supplementAttemptRef.current = null;
    sendingRef.current = true;
    stoppingRef.current = false;
    setIsStopping(false);
    researchProgressRef.current = null;
    researchRepliesRef.current = [];
    setResearchReplies([]);
    deepRunIdRef.current = null;
    const isContinuation = Boolean(extraOpts.continuationOfTurnId);
    const nextMessages: ChatMessage[] = isContinuation
      ? [...historyBase]
      : [...historyBase, { role: "user", content: question, avatarRole: "user" }];
    const userIndex = answerOnly
      ? nextMessages.findIndex(item => item.role === "user" && item.turnId === extraOpts.turnId && !item.transient)
      : isContinuation ? -1 : nextMessages.length - 1;
    const reuseAssistant = isContinuation && !answerOnly;
    const assistantIndex = reuseAssistant ? nextMessages.length - 1 : nextMessages.length;

    setMessages(
      reuseAssistant
        ? nextMessages
        : [...nextMessages, { role: "assistant", content: "", avatarRole: "auto" }]
    );
    if (!answerOnly) options.setInput("");
    setStreamRecovery(null);
    setResearchProgress(null);
    options.setOperationError("");
    setIsSending(true);
    let streamedReply = "";
    let reasoningStartedAt: number | null = null;
    let reasoningElapsedMs = 0;
    // Null means the server has not published a final reply. An explicitly
    // empty final reply must never fall back to unverified streamed tokens.
    let fullReply: string | null = null;
    let streamedRoute: Record<string, unknown> = {};
    let connectionLost = false;
    let observedResearch = false;
    let streamedRag: ChatResponse["rag"] | null = null;
    let activeSessionId = state.activeChatThreadId ?? "";
    let activeTurnId =
      extraOpts.turnId ?? `turn_${requestUuid()}`;
    activeTurnIdRef.current = activeTurnId;
    // Each send is a new observation window: start it before anything can report.
    noteTiming({ kind: "run_start", at: performance.now(), turnId: activeTurnId });
    setAnswerTurnId(activeTurnId);
    publishTiming();
    // G12 decision 20: the official client pre-allocates the operation handle
    // so cancellation can target (turn_id, expected_operation_id) even before
    // the server assigns its own operation id.
    const clientOperationId = extraOpts.turnId && !answerOnly ? undefined : `op_${requestUuid()}`;
    let activeOperationId = clientOperationId ?? "";
    let settled = false;
    let clearPoll: (() => void) | undefined;
    const mark = (status: string, partial?: string) => {
      const cancelNotice = turnStatusCopy(status) ?? status;
      setMessages(current => current.map((message, index) => {
        if (index !== userIndex && index !== assistantIndex) return message;
        return {
          ...message,
          ...(index === assistantIndex && partial !== undefined ? { content: partial } : {}),
          transient: status !== "completed",
          turnId: activeTurnId,
          turnStatus: status,
          cancelNotice,
        };
      }));
    };
    // An explicit new research command must reach the researcher, even if the
    // previous answer offered a one-shot evidence block for follow-up.
    const freshResearch = question.trimStart().startsWith("请深度研究：");
    if (freshResearch && options.useWebLookup) options.setUseWebLookup(false);
    const shouldConsumeWebLookup = !freshResearch && options.useWebLookup && Boolean(options.webLookupSource);
    // Only the request sees this visible, authored line. Do not add it to nextMessages,
    // user_input, saved instructions, or later history.
    const history = toChatHistoryPayload(answerOnly ? historyBase.slice(0, userIndex) : historyBase);
    const openerIndex = options.chatSettings.selectedRole === "dafeiyu" && !shouldConsumeWebLookup &&
      !extraOpts.attachmentIds?.length && (!history.length || isContinuation) ? extraOpts.openerIndex : undefined;
    const opener = openerIndex === undefined ? undefined : openers[openerIndex];
    if (opener) history.unshift({ role: "assistant", avatarRole: "dafeiyu", content: opener.line });
    // These callbacks belong to this send, never to whichever stream is
    // active when a delayed cancellation response happens to arrive.
    const settleStop = (status: string, reply: string) => {
      if (!isCurrent() || settled) return;
      settled = true;
      clearPoll?.();
      mark(status, reply);
      setStreamRecovery(status === "completed" ? null : {
        openerIndex, question, reply, reason: "已停止生成",
        sessionId: activeSessionId || undefined, turnId: activeTurnId,
      });
    };
    stopRef.current = () => {
      if (!isCurrent() || stoppingRef.current || settled) return;
      stoppingRef.current = true;
      setIsStopping(true);
      deepRunIdRef.current = null;
      const turnId = activeTurnId;
      const expected = activeOperationId;
      cancelActiveResearch(turnId);
      if (!expected) {
        operationRegistry.abort("chat");
        return;
      }
      mark("cancelling");
      const ownsStop = () => isCurrent() && !settled && turnId === activeTurnId && expected === activeOperationId;
      const fail = (message: string) => {
        if (!ownsStop()) return;
        options.setOperationError(message);
        operationRegistry.abort("chat");
      };
      void cancelChatTurn(turnId, expected).then(result => {
        if (!ownsStop()) return;
        if (result.turn_id !== turnId || !["accepted", "already_terminal", "already_completed"].includes(result.outcome)) {
          return fail("停止请求失败：无法定位进行中的回答");
        }
        // The POST confirms registration only. SSE carries a suffix, while
        // the status endpoint already includes the persisted prefix.
        clearPoll = observeTurnStatus({ turnId, operationId: expected }, abortController.signal, turn => {
          if (!ownsStop()) return;
          if (!turn) return fail("无法确认原回答的停止状态");
          settleStop(turn.status, turn.assistant_message ?? "");
          operationRegistry.abort("chat");
        }, () => { if (ownsStop()) mark("cancelling-slow"); });
      }).catch(() => fail("停止请求失败：取消请求未送达"));
    };
    let turnWebContext = shouldConsumeWebLookup ? options.webLookupSource : "";
    if (
      !answerOnly && !turnWebContext &&
      options.webPolicy === "ask" &&
      window.confirm("允许本轮联网搜索吗？搜索词会发送给外部搜索服务。")
    ) {
      turnWebContext = WEB_CONSENT_MARKER;
    }
    // G16 decisions 4-5, 9, 12: ask for cross-session memory only when the
    // policy demands it and memory is non-empty. The grant state is checked
    // against the backend session detail (authoritative), so restored
    // sessions never re-prompt after a prior consent.
    let memoryConsent = false;
    if (options.memoryPolicy === "ask" && options.memoryAvailable !== false && options.chatSettings.contextMode !== "none") {
      let granted = false;
      const sessionIdForConsent = state.activeChatThreadId;
      if (sessionIdForConsent) {
        try {
          const detail = await loadSessionDetail(sessionIdForConsent);
          granted = detail.session_id === sessionIdForConsent && Boolean(detail.settings?.memory_consent_granted);
        } catch {
          granted = false;
        }
      }
      if (!granted && !extraOpts.continuationOfTurnId && !extraOpts.retryOfTurnId) {
        const available = options.memoryAvailable ?? await hasMemoryInScope(options.chatSettings.contextMode || "").catch(() => false);
        if (isCurrent() && available) {
          memoryConsent = window.confirm(
            "允许本会话使用跨会话记忆吗？包括与你的问题相关的共同记忆、学习者画像和历史摘要。同意后可随时撤销。"
          );
        }
      }
    }

    try {
      if (!isCurrent()) return false;
      const response = await sendChatStream(
        question,
        history,
        {
          ragEnabled: options.ragEnabled,
          sessionId: state.activeChatThreadId,
          chatSettings: options.chatSettings,
          ragSettings: options.ragSettings,
          keepCurrentRole: options.keepCurrentRole,
          previousMode:
            typeof state.lastChat?.route?.mode === "string"
              ? String(state.lastChat.route.mode)
              : undefined,
          conversationInstruction: options.conversationInstruction(question),
          webContext: turnWebContext,
          webContextRunId: extraOpts.answerRunId ?? (shouldConsumeWebLookup ? options.webLookupRunId : undefined),
          answerOnly,
          webConsent: needsConsent,
          memoryConsent,
          continuationOfTurnId: extraOpts.continuationOfTurnId,
          retryOfTurnId: extraOpts.retryOfTurnId,
          partialReply: extraOpts.partialReply ?? "",
          turnId: activeTurnId,
          operationId: clientOperationId,
          attachmentIds: extraOpts.attachmentIds ?? []
        },
        {
          onSession: (sessionId, meta) => {
            if (!isCurrent()) return;
            activeSessionId = sessionId;
            activeTurnId = meta?.turnId ?? activeTurnId;
            activeTurnIdRef.current = activeTurnId;
            activeOperationId = meta?.operationId ?? activeOperationId;
            setThreadId(sessionId);
            if (activeTurnId) {
              setMessages((current) =>
                current.map((message, index) =>
                  index === userIndex || index === assistantIndex
                    ? { ...message, turnId: activeTurnId, turnStatus: "streaming" }
                    : message
                )
              );
            }
          },
          onRoute: (route) => {
            if (!isCurrent()) return;
            streamedRoute = route;
            setLastChat((current) => ({
              reply: current?.reply ?? streamedReply,
              session_id: current?.session_id ?? state.activeChatThreadId ?? "streaming",
              route,
              rag: current?.rag ?? createEmptyRag(),
            }));
            setMessages((current) =>
              current.map((message, index) =>
                index === assistantIndex
                  ? { ...message, avatarRole: String(route.role ?? "auto") }
                  : message
              )
            );
          },
          onRag: (rag) => {
            if (!isCurrent()) return;
            streamedRag = rag;
            const researchRunId = rag.web_tools?.run_id;
            if (researchRunId) options.onResearchRunDiscovered(researchRunId);
            setLastChat((current) => ({
              reply: current?.reply ?? streamedReply,
              session_id: current?.session_id ?? state.activeChatThreadId ?? "streaming",
              route: current?.route ?? {},
              rag,
            }));
          },
          onResearch: (progress) => {
            if (!isCurrent()) return;
            observedResearch = Boolean(progress.run_id);
            if (!activeSessionId && progress.owner_thread_id) {
              activeSessionId = progress.owner_thread_id;
              setThreadId(activeSessionId);
            }
            // Carry the research opening ("研究开场") forward: a progress event
            // without it (legacy server) or with a stale sequence must not erase
            // a known summary.
            const merged = mergeResearchProgress(researchProgressRef.current, progress)!;
            researchProgressRef.current = merged;
            setResearchProgress(merged);
            // Provisional replies merge by content version only: a late or
            // duplicated event can never overwrite newer content.
            const nextReplies = mergeResearchReplies(researchRepliesRef.current, merged.replies);
            if (nextReplies !== researchRepliesRef.current) {
              researchRepliesRef.current = nextReplies;
              setResearchReplies(nextReplies);
            }
            if (merged.replies?.length) {
              noteTiming({ kind: "replies", at: performance.now(), replies: merged.replies });
            }
            setMessages(current => current.map((message, index) => {
              if (index === assistantIndex) return { ...message, researchProgress: merged };
              if (message.researchSteering?.runId !== merged.run_id) return message;
              const receipt = merged.steering?.find(item => item.id === message.researchSteering?.id);
              return receipt
                ? { ...message, researchSteering: { ...message.researchSteering!, status: receipt.status,
                    ...(receipt.effects ? { effects: receipt.effects } : {}) } }
                : message;
            }));
            // G18: a deep run (round field present) opens the steering
            // channel while it runs; terminal states close it.
            {
              deepRunIdRef.current =
                ["completed", "partial", "failed", "cancelled"].includes(
                  merged.status
                ) || stoppingRef.current || !(merged.steering_supported ?? (merged.round != null))
                  ? null
                  : merged.run_id;
            }
            options.onResearchRunDiscovered(
              progress.run_id,
              ["completed", "partial", "failed", "cancelled"].includes(progress.status),
            );
          },
          onComputation: (payload) => {
            // A server-validated computation result is bound to the owning
            // assistant message; the renderer refuses anything unvalidated.
            if (!isCurrent()) return;
            setMessages(current => current.map((message, index) =>
              index === assistantIndex ? { ...message, computation: payload } : message,
            ));
          },
          onCancelled: (data) => {
            if ((data.turn_id && data.turn_id !== activeTurnId) ||
                (data.operation_id && activeOperationId && data.operation_id !== activeOperationId)) return;
            const suffix = typeof data.partial === "string" ? data.partial : "";
            const reply = (extraOpts.partialReply ?? "") + suffix;
            settleStop(reply ? "interrupted" : "cancelled", reply);
          },
          onReasoning: (text) => {
            if (!isCurrent() || settled) return;
            if (reasoningStartedAt === null) reasoningStartedAt = performance.now();
            setMessages((current) =>
              current.map((message, index) =>
                index === assistantIndex
                  ? { ...message, reasoning: `${message.reasoning ?? ""}${text}` }
                  : message
              )
            );
          },
          onToken: (token) => {
            if (!isCurrent() || settled) return;
            if (reasoningStartedAt !== null && reasoningElapsedMs === 0) {
              reasoningElapsedMs = Math.max(1, Math.round(performance.now() - reasoningStartedAt));
            }
            streamedReply += token;
            setMessages((current) =>
              current.map((message, index) =>
                index === assistantIndex
                  ? {
                      ...message,
                      content: `${message.content}${token}`,
                      ...(reasoningElapsedMs && !message.reasoningMs
                        ? { reasoningMs: reasoningElapsedMs }
                        : {}),
                    }
                  : message
              )
            );
            setLastChat((current) => (current ? { ...current, reply: streamedReply } : current));
          },
          onDone: (done) => {
            if (!isCurrent() || settled) return;
            if (done.generation && typeof done.generation === "object") {
              streamedRoute = { ...streamedRoute, generation: done.generation };
            }
            // The answer state is committed now; the next frame is the first
            // point at which the reader can actually see it.
            noteTiming({ kind: "answer_done", at: performance.now() });
            if (typeof done.session_id === "string") {
              activeSessionId = done.session_id;
              setThreadId(done.session_id);
            }
            if (typeof done.turn_id === "string") activeTurnId = done.turn_id;
            if (typeof done.reply === "string") {
              fullReply = done.reply;
              const donePedagogy = (done as { pedagogy?: ChatResponse["pedagogy"] }).pedagogy;
              const serverReasoning = typeof done.reasoning === "string" ? done.reasoning : "";
              const serverReasoningMs = typeof done.reasoning_ms === "number" ? done.reasoning_ms : 0;
              setMessages((current) =>
                current.map((message, index) =>
                  index === assistantIndex
                    ? {
                        ...message,
                        content: done.reply as string,
                        ...(message.reasoning || serverReasoning
                          ? { reasoning: message.reasoning || serverReasoning }
                          : {}),
                        ...(message.reasoningMs || serverReasoningMs || reasoningElapsedMs
                          ? { reasoningMs: serverReasoningMs || message.reasoningMs || reasoningElapsedMs }
                          : {}),
                        turnStatus: "completed",
                        evidence: { ...message.evidence, pedagogy: donePedagogy, route: streamedRoute, rag: streamedRag ?? undefined },
                      }
                    : index === userIndex
                      ? { ...message, turnStatus: "completed" }
                      : message
                )
              );
              if (donePedagogy?.phase) {
                dispatch({
                  type: "SET_PEDAGOGY_PHASES",
                  value: phaseTrail([...state.pedagogyPhases, donePedagogy.phase]),
                });
              }
            }
          },
          onError: (data) => {
            if (!isCurrent()) return;
            if (data.generation && typeof data.generation === "object") {
              connectionLost = (data.generation as { status?: string }).status === "connection_error";
              streamedRoute = { ...streamedRoute, generation: data.generation };
              setMessages(current => current.map((message, index) => index === assistantIndex
                ? { ...message, evidence: { ...message.evidence, route: streamedRoute } } : message));
            }
          },
        },
        { signal: abortController.signal }
      );
      if (!isCurrent()) return;
      activeSessionId = response.session_id;
      activeTurnId = response.turn_id ?? activeTurnId;
      setThreadId(response.session_id);
      if (settled) {
        // onCancelled already applied the persisted terminal state and
        // recoverable partial. The success path below would overwrite that
        // visible text with whatever tokens happened to reach this browser.
        setLastChat(response);
        await options.refresh();
        return;
      }
      if (opener && openerIndex !== undefined && activeTurnId) {
        setUsedOpener({session: response.session_id, turn: activeTurnId, index: openerIndex});
      }
      const effectiveReply = fullReply ?? response.reply;
      setLastChat(fullReply !== null ? { ...response, reply: effectiveReply } : response);
      options.setOperationError("");
      if (shouldConsumeWebLookup) options.setUseWebLookup(false);
      setMessages((current) =>
        current.map((message, index) =>
          index === assistantIndex
            ? {
                ...message,
                content: effectiveReply,
                ...(message.reasoning || response.reasoning
                  ? { reasoning: message.reasoning || response.reasoning }
                  : {}),
                ...(message.reasoningMs || response.reasoning_ms
                  ? { reasoningMs: message.reasoningMs || response.reasoning_ms }
                  : {}),
                avatarRole: String(response.route.role ?? "auto"),
                evidence: evidenceFromResponse(response),
              }
            : message
        )
      );
      await options.refresh();
      if (isCurrent() && !settled) await extraOpts.onCompleted?.(activeTurnId);
    } catch (error) {
      if (!isOwned() || settled) return;
      const isAbort = error instanceof DOMException && error.name === "AbortError";
      const detached = connectionLost && !isAbort && freshResearch && (observedResearch || answerOnly);
      if ((detached || stoppingRef.current) && activeSessionId && activeTurnId && activeOperationId) {
        // The original server-side writer is independent of the broken stream.
        // Observe it rather than offering a second submission for this question.
        setResearchProgress(null);
        researchProgressRef.current = null;
        setMessages(current => current.filter((_, index) => index !== assistantIndex));
        followAnswer({ sessionId: activeSessionId, turnId: activeTurnId, operationId: activeOperationId });
        return;
      }
      const message = isAbort
        ? "已停止生成"
        : error instanceof Error
          ? humanizeUiError(error, "本次回答未能完成，请稍后重试。")
          : "聊天请求失败";
      const fullPartial = extraOpts.partialReply
        ? extraOpts.partialReply + streamedReply
        : streamedReply;
      if (answerOnly && !fullPartial) {
        // Another tab may already have claimed or completed this same turn.
        const detail = await loadSessionDetail(activeSessionId).catch(() => null);
        if (!isOwned()) return;
        if (detail?.session_id === activeSessionId) applySessionDetail(detail, "refresh");
        else setMessages(historyBase);
        if (detail?.turns?.[detail.turns.length - 1]?.status !== "completed") options.setOperationError(message);
        return;
      }
      const preserved = fullPartial
        ? `${fullPartial}\n\n---\n生成中断：${message}`
        : `生成中断：${message}`;
      setStreamRecovery({
        openerIndex,
        question,
        reply: fullPartial,
        reason: message,
        sessionId: activeSessionId || undefined,
        turnId: activeTurnId || null,
      });
      if (!isAbort) options.setOperationError(`聊天请求失败：${message}`);
      setMessages((current) =>
        current.map((item, index) =>
          index === userIndex
            ? {
                ...item,
                transient: true,
                turnId: activeTurnId || item.turnId,
                turnStatus: "interrupted",
              }
            : index === assistantIndex
              ? {
                  ...item,
                  avatarRole: item.avatarRole ?? "auto",
                  content: preserved,
                  transient: true,
                  turnId: activeTurnId || item.turnId,
                  turnStatus: "interrupted",
                }
              : item
        )
      );
    } finally {
      clearPoll?.();
      const ownsSettlement = isOwned();
      if (ownsSettlement) {
        activeTurnIdRef.current = null;
        stopRef.current = null;
        stoppingRef.current = false;
        setIsStopping(false);
        deepRunIdRef.current = null;
        sendingRef.current = false;
        steeringInFlightRef.current = false;
        setIsSteering(false);
      }
      operationRegistry.complete(operationId);
      if (ownsSettlement) setIsSending(false);
    }
  };

  const queue = async (question: string, selectedIds: string[] = [], restored?: SendOptions["restoredOperation"]) => {
    const runId = restored?.runId ?? researchProgressRef.current?.run_id;
    const parentTurnId = activeTurnIdRef.current ?? undefined;
    if ((!sendingRef.current && !restored) || stoppingRef.current || !runId || steeringInFlightRef.current || !question.trim()) return false;
    const epoch = sessionEpoch.current;
    const previousAttempt = supplementAttemptRef.current;
    const attachmentIds = [...new Set(selectedIds)].sort();
    const attachmentKey = JSON.stringify(attachmentIds);
    let id = previousAttempt?.kind === "queue" && previousAttempt.runId === runId && previousAttempt.content === question && previousAttempt.attachmentKey === attachmentKey
      ? previousAttempt.id : `queue_${requestUuid()}`;
    supplementAttemptRef.current = { runId, content: question, id, kind: "queue", attachmentKey };
    steeringInFlightRef.current = true;
    setIsSteering(true);
    try {
      const operationId = restored?.operationId ?? researchProgressRef.current?.supplement_operation_id;
      if (operationId) id = await sharedRequestId({ runId, operationId }, "queue", question, attachmentIds);
      if (sessionEpoch.current !== epoch) return false;
      if (operationId) await queueResearchFollowup(runId, question, id, attachmentIds, operationId);
      else await queueResearchFollowup(runId, question, id, attachmentIds);
      if (sessionEpoch.current !== epoch) return false;
      setMessages(current => current.some(m => m.researchQueued?.id === id) ? current : [...current, {
        role: "user", content: question, avatarRole: "user", transient: true,
        researchQueued: { runId, parentTurnId, id, status: "pending", attachmentIds },
      }]);
      options.setInput(current => current.trim() === question.trim() ? "" : current);
      options.setOperationError("");
      supplementAttemptRef.current = null;
      return true;
    } catch (error) {
      if (sessionEpoch.current === epoch) options.setOperationError(`排队失败：${error instanceof Error ? error.message : "未知错误"}`);
      return false;
    } finally {
      if (sessionEpoch.current === epoch) { steeringInFlightRef.current = false; setIsSteering(false); }
    }
  };

  const sendQueued = async (id: string) => {
    if (sendingRef.current) return;
    const message = state.chatMessages.find(item => item.researchQueued?.id === id);
    if (!message?.researchQueued) return;
    const { runId, parentTurnId } = message.researchQueued;
    const turnId = `turn_${id}`;
    const epoch = sessionEpoch.current;
    function retain(deliveryNotice: string) {
      if (sessionEpoch.current !== epoch || sendingRef.current) return;
      setMessages(current => current.map(item => item.researchQueued?.id === id
        ? { ...item, researchQueued: { ...item.researchQueued, deliveryNotice } } : item));
    }
    let existing: Awaited<ReturnType<typeof readTurnStatus>> | undefined;
    try { existing = await readTurnStatus(turnId); } catch (error) {
      if (!(error instanceof Error && /^404\b/.test(error.message))) {
        if (sessionEpoch.current === epoch) retain("无法核对排队问题的执行状态，请稍后重试。");
        return;
      }
    }
    if (sessionEpoch.current !== epoch || sendingRef.current) return;
    const saved = existing?.status === "completed" ? turnId : existing?.completed_retry_turn_id;
    if (saved) {
      // A different tab may have answered a retry. Confirm that exact turn,
      // then restore the server transcript without discarding the local draft.
      try { await completeResearchFollowup(runId, id, saved); }
      catch { retain("回答已保存，尚未确认排队记录。再次点击只会核对状态。"); return; }
      const sessionId = state.activeChatThreadId;
      if (sessionEpoch.current !== epoch || !sessionId) return;
      const detail = await loadSessionDetail(sessionId).catch(() => null);
      if (sessionEpoch.current !== epoch || sendingRef.current) return;
      if (detail?.session_id === sessionId &&
          detail.turns?.some(turn => turn.turn_id === saved && turn.status === "completed")) {
        applySessionDetail(detail, "refresh");
      } else retain("回答已保存，请重新打开会话查看。");
      return;
    }
    if (existing?.status === "superseded") {
      retain("原问题已有新版本，请重新打开会话查看。");
      return;
    }
    if (existing && ["pending", "streaming"].includes(existing.status)) {
      retain("这个排队问题已有执行中的回答，请恢复该会话后继续。");
      return;
    }
    // A finished lookup or a closed SSE connection does not imply a saved chat turn.
    // Check only before new delivery. Already completed children can still be acknowledged.
    if (parentTurnId) {
      try {
        const parent = await readTurnStatus(parentTurnId);
        if (sessionEpoch.current !== epoch || sendingRef.current) return;
        if (!["completed", "cancelled", "interrupted", "failed"].includes(parent.status)) {
          retain("上一轮回答还未保存完成。排队问题已保留，请稍后再发送。");
          return;
        }
      } catch {
        if (sessionEpoch.current === epoch) retain("无法确认上一轮回答的状态，排队问题已保留。请稍后再发送。");
        return;
      }
    }
    await send(message.content, state.chatMessages.filter(item => item !== message), {
      ...(existing ? { retryOfTurnId: turnId } : { turnId }),
      attachmentIds: message.researchQueued.attachmentIds ?? [],
      onCompleted: async deliveredTurn => {
        const deliveryEpoch = sessionEpoch.current;
        try { await completeResearchFollowup(runId, id, deliveredTurn); }
        catch {
          if (sessionEpoch.current === deliveryEpoch) options.setOperationError("回答已保存，排队记录暂未同步，无需重新发送。");
        }
      },
    });
  };

  const retry = async (allowOpener = false) => {
    const recovery = state.streamRecovery;
    if (!recovery || isSending) return;
    const trimmedHistory = buildRetryHistory(state.chatMessages, recovery);
    await send(recovery.question, trimmedHistory, {
      retryOfTurnId: recovery.turnId ?? undefined,
      openerIndex: allowOpener ? recovery.openerIndex : undefined,
    });
  };

  const continueInterrupted = async (allowOpener = false) => {
    const recovery = state.streamRecovery;
    if (!recovery?.reply || isSending) return;
    if (!recovery.turnId) {
      options.setOperationError("缺少中断 Turn ID，无法安全续写；请改用重试。");
      return;
    }
    const history = buildContinuationHistory(state.chatMessages, recovery);
    setStreamRecovery(null);
    await send(recovery.question, history, {
      continuationOfTurnId: recovery.turnId,
      openerIndex: allowOpener ? recovery.openerIndex : undefined,
      partialReply: recovery.reply,
      turnId: recovery.turnId,
    });
  };

  const copyInterrupted = async () => {
    if (state.streamRecovery?.reply) {
      await navigator.clipboard.writeText(answerCopyText(state.streamRecovery.reply));
    }
  };

  const applySessionDetail = (
    detail: SessionDetailResponse,
    mode: "switch" | "hydrate" | "refresh" = "switch",
  ) => {
    const restoredMessages = detail.messages.filter(
      (message) => message.role === "user" || message.role === "assistant"
    );
    const restoredSettings = detail.settings ?? {};
    const restoredRagSettings = restoredSettings.ragSettings ?? {};
    const hasFullSettings =
      typeof restoredSettings.selectedRole === "string" ||
      typeof restoredSettings.selectedMode === "string" ||
      typeof restoredSettings.relationshipMode === "string";
    const nextChatSettings: ChatSettings = hasFullSettings
      ? {
          selectedRole:
            typeof restoredSettings.selectedRole === "string"
              ? restoredSettings.selectedRole
              : options.chatSettingsDefaults.selectedRole,
          selectedMode:
            typeof restoredSettings.selectedMode === "string"
              ? restoredSettings.selectedMode
              : options.chatSettingsDefaults.selectedMode,
          selectedModel: "flash",
          relationshipMode:
            typeof restoredSettings.relationshipMode === "string"
              ? restoredSettings.relationshipMode
              : options.chatSettingsDefaults.relationshipMode,
          contextMode:
            typeof restoredSettings.contextMode === "string"
              ? restoredSettings.contextMode
              : options.chatSettingsDefaults.contextMode,
        }
      : options.chatSettings;
    const nextRagSettings: RagSettings =
      typeof restoredSettings.ragEnabled === "boolean"
        ? { ...options.ragSettingsDefaults, ...restoredRagSettings }
        : options.ragSettings;
    const lastAssistant = [...restoredMessages]
      .reverse()
      .find((message) => message.role === "assistant");
    const baseRoute = detail.route ?? {};
    const committedLearningState = detail.learning_state ?? {};
    const restoredRoute = Object.keys(committedLearningState).length
      ? { ...baseRoute, learning_state: committedLearningState }
      : baseRoute;
    const restoredRag =
      detail.rag && Object.keys(detail.rag).length
        ? (detail.rag as ChatResponse["rag"])
        : createEmptyRag();
    const interrupted = tailInterruptedTurn(detail.turns);
    const restoredLastChat: ChatResponse | null =
      Object.keys(restoredRoute).length || lastAssistant
        ? {
            reply: lastAssistant?.content ?? "",
            session_id: detail.session_id,
            turn_id: interrupted?.turn_id ?? null,
            route: restoredRoute,
            rag: restoredRag,
            pedagogy: pedagogySummaryFromSnapshot(detail.pedagogy),
          }
        : null;
    const restoredRecovery = interrupted?.assistant_message
      ? {
          question: interrupted.user_message,
          reply: interrupted.assistant_message,
          reason: "上次生成中断",
          sessionId: detail.session_id,
          turnId: interrupted.turn_id,
        }
      : null;
    const originalTools = interrupted?.rag_snapshot?.web_tools as { run_id?: string } | undefined;
    const restoredResearchRunId = interrupted ? originalTools?.run_id : restoredRag.web_tools?.run_id;
    if (restoredResearchRunId) options.onResearchRunDiscovered(restoredResearchRunId);

    const evidenceByTurn = evidenceFromSessionTurns(detail.turns ?? []);
    const restoredWithEvidence = restoredMessages.map((message) =>
      message.turnId && evidenceByTurn.has(message.turnId)
        ? { ...message, evidence: evidenceByTurn.get(message.turnId) }
        : message
    );

    transitionSession(
      detail.session_id,
      restoredWithEvidence.length ? restoredWithEvidence : seedMessages,
      restoredLastChat,
      restoredRecovery
    );
    const restoredEpoch = sessionEpoch.current;
    void loadResearchQueue(detail.session_id).then(response => {
      if (sessionEpoch.current !== restoredEpoch) return;
      if (interrupted && !restoredResearchRunId && !interrupted.assistant_message) {
        // The research may have committed just before the turn snapshot.
        const run = response.progress?.find(item => item.turn_id === interrupted.turn_id);
        if (run?.run_id) options.onResearchRunDiscovered(run.run_id);
      }
      // Merge once outside the workspace reducer: React may replay an updater.
      let replies = researchRepliesRef.current;
      for (const message of restoredWithEvidence) {
        if (message.role !== "assistant" || !message.turnId) continue;
        const progress = response.progress?.find(item => item.turn_id === message.turnId);
        replies = mergeResearchReplies(replies, progress?.replies);
      }
      if (replies !== researchRepliesRef.current) {
        researchRepliesRef.current = replies;
        setResearchReplies(replies);
      }
      setMessages(current => [...current.flatMap(message => {
        const progress = response.progress?.find(item => item.turn_id === message.turnId);
        if (message.role !== "assistant" || !progress) return [message];
        return [{ ...message, researchProgress: progress }, ...(progress.steering ?? []).map(receipt => ({
          role: "user" as const, content: receipt.content, avatarRole: "user", transient: true,
          turnId: message.turnId, researchSteering: { runId: progress.run_id, id: receipt.id, status: receipt.status,
            ...(receipt.effects ? { effects: receipt.effects } : {}) },
        }))];
      }), ...response.messages.map(item => ({
        role: "user" as const, content: item.content, avatarRole: "user", transient: true,
        researchQueued: {
          parentTurnId: response.progress?.find(progress => progress.run_id === item.run_id)?.turn_id,
          runId: item.run_id, id: item.id, status: "pending" as const,
          attachmentIds: (item.attachment_refs ?? []).map(ref => ref.attachment_id),
        },
      }))]);
    }).catch(() => undefined);
    const phases = phaseTrail(
      (detail.turns ?? [])
        .filter((turn) => turn.status === "completed")
        .map((turn) => {
          const snap = turn.pedagogy_snapshot ?? {};
          const committed = snap.committed_learning_state;
          if (committed && typeof committed === "object") {
            return String((committed as { phase?: string }).phase ?? "");
          }
          return String((snap as { phase?: string }).phase ?? "");
        })
        .filter(Boolean)
    );
    dispatch({ type: "SET_PEDAGOGY_PHASES", value: phases });
    const tail = detail.turns?.[detail.turns.length - 1];
    if (tail?.operation_id && ["pending", "streaming"].includes(tail.status) &&
        tail.user_message.trimStart().startsWith("请深度研究：")) {
      followAnswer({ sessionId: detail.session_id, turnId: tail.turn_id, operationId: tail.operation_id });
    }
    if (mode === "refresh") {
      // A passive refresh must not discard a draft, attachments or settings.
      if (tail?.status === "completed" && tail.assistant_message) setRestoredAnswerId(tail.turn_id);
      if (tail?.status === "failed" || (tail?.status === "interrupted" && !tail.assistant_message && !restoredResearchRunId)) {
        options.setOperationError("这次回答未能完成，已保存的研究资料仍可查看。");
      }
      return;
    }
    options.setChatSettings(nextChatSettings);
    options.setRagSettings(nextRagSettings);
    if (typeof restoredSettings.ragEnabled === "boolean") {
      options.setRagEnabled(restoredSettings.ragEnabled);
    }
    if (typeof restoredSettings.keepCurrentRole === "boolean") {
      options.setKeepCurrentRole(restoredSettings.keepCurrentRole);
    }
    options.setConversationInstruction(detail.conversation_instruction ?? "");
    // During startup the composer already belongs to this session. A late
    // response must not erase text the user entered while it was loading.
    if (mode === "switch") options.setInput("");
    options.clearChatArtifacts();
  };

  const followAnswer = (owner: AnswerOwner) => {
    const controller = new AbortController();
    answerReader.current?.abort();
    answerReader.current = controller;
    setWaitingAnswer(owner);
    observeResearchAnswer(owner, controller.signal, (detail) => {
      if (detail) applySessionDetail(detail, "refresh");
      else {
        stopReadingAnswer();
        options.setOperationError("未能确认原回答的状态，请重新打开会话查看。");
      }
    });
  };

  const openSession = async (sessionId: string, hydrate: boolean, cachedMessages?: ChatMessage[]) => {
    if (hydrate) setThreadId(sessionId);
    else {
      options.setOperationError("");
      cancelWorkspaceRuns();
    }
    const epoch = ++sessionEpoch.current;
    try {
      const detail = await loadSessionDetail(sessionId);
      if (!mounted.current || epoch !== sessionEpoch.current) return;
      if (detail.session_id !== sessionId) throw new Error("返回的会话与当前选择不符");
      applySessionDetail(detail, hydrate ? "hydrate" : "switch");
    } catch (error) {
      if (!mounted.current || epoch !== sessionEpoch.current) return;
      if (!hydrate) options.setOperationError(
        `会话恢复失败：${error instanceof Error ? error.message : "会话恢复失败"}`
      );
      else if (cachedMessages?.length) transitionSession(sessionId, sanitizeSingleChatMessages(cachedMessages), null);
      else setMessages(seedMessages);
    }
  };
  const restoreSession = async (id: string) => openSession(id, false);
  const hydrateSession = async (id: string, cached?: ChatMessage[]) => openSession(id, true, cached);

  const archiveCurrentSession = async (sessionId: string) => {
    options.setOperationError("");
    cancelWorkspaceRuns();
    let epoch = sessionEpoch.current;
    try {
      // Both queued and immediate archives leave the active conversation.
      await archiveSession(sessionId);
      if (mounted.current && sessionId === state.activeChatThreadId && epoch === sessionEpoch.current) {
        const created = await createNewSession();
        if (!mounted.current || epoch !== sessionEpoch.current) return;
        transitionSession(created.session_id, seedMessages, null);
        epoch = sessionEpoch.current;
        options.setInput("");
        options.clearChatArtifacts();
        options.setConversationInstruction("");
      }
      await options.refresh();
    } catch (error) {
      if (mounted.current && epoch === sessionEpoch.current) options.setOperationError(
        `会话归档失败：${error instanceof Error ? error.message : "会话归档失败"}`
      );
    }
  };

  // Slice C: a first multimodal question must not require sending an empty
  // message first; the composer can create the session on demand.
  const ensureSession = async (): Promise<string | undefined> => {
    const existing = state.activeChatThreadId;
    if (existing) return existing;
    const epoch = ++sessionEpoch.current;
    try {
      const created = await createNewSession();
      if (!mounted.current || epoch !== sessionEpoch.current) return;
      transitionSession(created.session_id, seedMessages, null);
      return created.session_id;
    } catch (error) {
      if (mounted.current && epoch === sessionEpoch.current) options.setOperationError(
        `无法创建会话：${error instanceof Error ? error.message : "未知错误"}`
      );
      return undefined;
    }
  };

  const startNewSession = async (branch?: { question: string; created: (id: string) => void }) => {
    options.setOperationError("");
    cancelWorkspaceRuns();
    let epoch = sessionEpoch.current;
    try {
      const created = await createNewSession();
      if (!mounted.current || epoch !== sessionEpoch.current) return;
      transitionSession(created.session_id, seedMessages, null);
      epoch = sessionEpoch.current;
      options.setInput(branch?.question ?? "");
      branch?.created(created.session_id);
      options.clearChatArtifacts();
      options.setConversationInstruction("");
      const settings = created.settings ?? {};
      options.setChatSettings({
        ...options.chatSettingsDefaults,
        selectedRole: branch ? options.chatSettings.selectedRole :
          typeof settings.selected_role === "string"
            ? settings.selected_role
            : options.chatSettingsDefaults.selectedRole,
        selectedMode:
          typeof settings.selected_mode === "string"
            ? settings.selected_mode
            : options.chatSettingsDefaults.selectedMode,
        selectedModel: "flash",
        relationshipMode:
          typeof settings.relationship_mode === "string"
            ? settings.relationship_mode
            : options.chatSettingsDefaults.relationshipMode,
        contextMode:
          typeof settings.context_mode === "string"
            ? settings.context_mode
            : options.chatSettingsDefaults.contextMode,
      });
      options.setRagEnabled(
        typeof settings.rag_enabled === "boolean" ? settings.rag_enabled : true
      );
      options.setRagSettings({
        ...options.ragSettingsDefaults,
        retrievalMode:
          settings.rag_retrieval_mode ?? options.ragSettingsDefaults.retrievalMode,
        topK:
          settings.rag_search_top_k ??
          settings.rag_top_k ??
          options.ragSettingsDefaults.topK,
        chatTopK:
          settings.rag_chat_top_k ??
          settings.rag_top_k ??
          options.ragSettingsDefaults.chatTopK,
        minScore: settings.rag_min_score ?? options.ragSettingsDefaults.minScore,
      });
      options.setKeepCurrentRole(false);
      await options.refresh();
    } catch (error) {
      if (mounted.current && epoch === sessionEpoch.current) options.setOperationError(
        `新建会话失败：${error instanceof Error ? error.message : "新建会话失败"}`
      );
    }
  };

  // Queued questions and steering receipts can follow the interrupted question.
  let index = state.chatMessages.length - 1;
  while (index >= 0 && state.chatMessages[index].transient) index--;
  const tail = state.chatMessages[index];
  const interruptedTurnId = tail?.role === "user" && tail.turnStatus === "interrupted" &&
    tail.content.trimStart().startsWith("请深度研究：") && options.webPolicy !== "off" ? tail.turnId : undefined;
  const recoverAnswer = async (runId: string) => {
    const sessionId = state.activeChatThreadId;
    const turnId = interruptedTurnId;
    if (!turnId || !sessionId || sendingRef.current || waitingAnswer) return;
    const epoch = sessionEpoch.current;
    const current = await readTurnStatus(turnId).catch(() => null);
    if (epoch !== sessionEpoch.current || sendingRef.current) return;
    if (!current) {
      options.setOperationError("未能确认原回答的状态，请稍后再试。");
      return;
    }
    if (current.status !== "interrupted" || current.assistant_message || current.cancel_requested_at) {
      if (current.operation_id) followAnswer({ sessionId, turnId, operationId: current.operation_id });
      return;
    }
    await send(tail.content, state.chatMessages, { turnId, continuationOfTurnId: turnId, answerRunId: runId });
  };
  return {
    recoverAnswer,
    interruptedTurnId,
    threadId: state.activeChatThreadId,
    messages: state.chatMessages,
    waitingAnswer,
    restoredAnswerId,
    stopWaitingAnswer: () => {
      if (!waitingAnswer) return;
      const reader = answerReader.current;
      void cancelChatTurn(waitingAnswer.turnId, waitingAnswer.operationId).catch(() => {
        if (reader && !reader.signal.aborted) options.setOperationError("停止请求未送达，请重试。");
      });
    },
    usedOpener,
    lastChat: state.lastChat,
    streamRecovery: state.streamRecovery,
    isSending,
    isSteering,
    canSteer: isSending && !isStopping && Boolean(deepRunIdRef.current),
    canQueue: isSending && !isStopping && Boolean(researchProgress?.run_id) && !["failed", "cancelled"].includes(researchProgress?.status ?? ""),
    researchProgress,
    researchReplies,
    onReplyVisible,
    onAnswerVisible,
    answerTurnId,
    setMessages,
    setLastChat,
    setStreamRecovery,
    setThreadId,
    transitionSession,
    applySessionDetail,
    send,
    queue,
    sendQueued,
    stop: () => stopRef.current?.(),
    retry,
    continueInterrupted,
    copyInterrupted,
    restoreSession,
    hydrateSession,
    archiveCurrentSession,
    startNewSession,
    ensureSession,
    cancelWorkspaceRuns,
  };
}
