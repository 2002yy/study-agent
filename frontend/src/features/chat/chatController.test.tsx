// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, renderHook } from "@testing-library/react";
import { useEffect, useRef, type Dispatch, type SetStateAction } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { operationRegistry } from "../../app/operationRegistry";
import { WorkspaceProvider } from "../../app/WorkspaceProvider";
import type { ChatSettings, RagSettings, ChatResearchProgress } from "../../types";
import { useChatController } from "./chatController";

const apiMocks = vi.hoisted(() => ({
  archiveSession: vi.fn(),
  cancelChatResearchRuns: vi.fn(),
  cancelChatTurn: vi.fn(),
  getChatTurnStatus: vi.fn(),
  commitTurn: vi.fn(),
  createNewSession: vi.fn(),
  loadSessionDetail: vi.fn(),
  sendChatStream: vi.fn(),
  steerResearchRun: vi.fn(),
  queueResearchFollowup: vi.fn(),
  completeResearchFollowup: vi.fn(),
  loadResearchQueue: vi.fn().mockResolvedValue({ messages: [] }),
}));

vi.mock("../../api", () => apiMocks);

const chatSettings: ChatSettings = {
  selectedRole: "auto",
  selectedMode: "auto",
  selectedModel: "auto",
  relationshipMode: "default",
  contextMode: "fast",
};
const ragSettings: RagSettings = {
  retrievalMode: "hybrid",
  topK: 5,
  chatTopK: 3,
  minScore: 0,
};

function setter<T>(): Dispatch<SetStateAction<T>> {
  return vi.fn<(value: SetStateAction<T>) => void>();
}

function controllerHarness(
  recoveredResearch: { source: string; runId: string; use: boolean } = {
    source: "",
    runId: "",
    use: false,
  },
  initialState?: Record<string, unknown>,
  selectedRole = "auto",
  restoreOnMount = false,
) {
  const onResearchRunDiscovered = vi.fn();
  const setUseWebLookup = setter<boolean>();
  const setInput = setter<string>();
  const { result } = renderHook(
    () => {
      const controller = useChatController({
        chatSettings: { ...chatSettings, selectedRole },
        chatSettingsDefaults: chatSettings,
        setChatSettings: setter<ChatSettings>(),
        ragSettings,
        ragSettingsDefaults: ragSettings,
        setRagSettings: setter<RagSettings>(),
        ragEnabled: false,
        setRagEnabled: setter<boolean>(),
        keepCurrentRole: false,
        setKeepCurrentRole: setter<boolean>(),
        conversationInstruction: () => "",
        setConversationInstruction: setter<string>(),
        webLookupSource: recoveredResearch.source,
        webLookupRunId: recoveredResearch.runId || undefined,
        useWebLookup: recoveredResearch.use,
        setUseWebLookup,
        setInput,
        setOperationError: setter<string>(),
        clearChatArtifacts: vi.fn(),
        refresh: vi.fn().mockResolvedValue(undefined),
        onResearchRunDiscovered,
      });
      const started = useRef(false);
      useEffect(() => {
        if (restoreOnMount && !started.current) {
          started.current = true;
          void controller.hydrateSession("chat-live");
        }
      }, [controller]);
      return controller;
    },
    {
      reactStrictMode: restoreOnMount,
      wrapper: ({ children }) =>
        initialState ? (
          <WorkspaceProvider initialState={initialState}>{children}</WorkspaceProvider>
        ) : (
          <WorkspaceProvider>{children}</WorkspaceProvider>
        ),
    },
  );
  return { result, onResearchRunDiscovered, setUseWebLookup, setInput };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}

describe("continuous research conversation", () => {
  let callbacks: NonNullable<Parameters<typeof import("../../api").sendChatStream>[3]>;
  let finish: () => void;
  let signal: AbortSignal | undefined;
  const progress = (overrides: Partial<ChatResearchProgress> = {}): ChatResearchProgress => ({
    run_id: "run-live", status: "running", stage: "searching", provider_status: "",
    stop_reason: "", error: "", query_attempt_count: 1, selected_source_count: 0,
    version: 1, steering_supported: true, ...overrides,
  });
  beforeEach(() => {
    operationRegistry.cancelAll();
    vi.resetAllMocks();
    apiMocks.loadResearchQueue.mockResolvedValue({ messages: [] });
    apiMocks.sendChatStream.mockImplementation((_q, _h, _o, cb, request) => {
      callbacks = cb;
      signal = request.signal;
      cb.onSession("chat-live", { turnId: "turn-live" });
      cb.onResearch(progress());
      return new Promise(resolve => { finish = () => resolve({
        reply: "final answer", session_id: "chat-live", turn_id: "turn-live", route: {}, rag: {},
      }); });
    });
    apiMocks.steerResearchRun.mockImplementation((_run, _question, request) => Promise.resolve({
      id: "run-live", research_context: { claim_engine_steering: [{
        id: "steer-1", request_id: request.requestId, content: "add omega", status: "pending",
      }] },
    }));
  });

  it("restores once when StrictMode replays setup without navigating", async () => {
    const initial = deferred<unknown>();
    apiMocks.loadSessionDetail.mockReturnValueOnce(initial.promise);
    const { result } = controllerHarness(undefined, undefined, "auto", true);
    await act(async () => { initial.resolve({
      session_id: "chat-live", messages: [{ role: "user", content: "saved" }], turns: [],
    }); });
    expect(apiMocks.loadSessionDetail).toHaveBeenCalledOnce();
    expect(result.current.messages[0]?.content).toBe("saved");
  });

  it("keeps live model reasoning separate from the answer content", async () => {
    const { result } = controllerHarness();
    await act(async () => { void result.current.send("显示思考过程"); });
    act(() => {
      callbacks.onReasoning?.("先核对条件");
      callbacks.onReasoning?.("，再作答");
      callbacks.onToken?.("候选回答");
    });
    const streaming = result.current.messages.find(m => m.role === "assistant");
    expect(streaming?.reasoning).toBe("先核对条件，再作答");
    expect(streaming?.content).toBe("候选回答");

    await act(async () => { finish(); });
    const done = result.current.messages.find(m => m.role === "assistant");
    expect(done?.reasoning).toBe("先核对条件，再作答");
    expect(done?.content).toBe("final answer");
    expect(done?.reasoningMs).toBeGreaterThanOrEqual(1);
  });

  it("leaves typing intact during hydration but clears it on an explicit session switch", async () => {
    const detail = { messages: [], turns: [], route: {}, rag: {} };
    apiMocks.loadSessionDetail
      .mockResolvedValueOnce({ ...detail, session_id: "starting" })
      .mockResolvedValueOnce({ ...detail, session_id: "other" });
    const { result, setInput } = controllerHarness();
    await act(async () => { await result.current.hydrateSession("starting"); });
    expect(setInput).not.toHaveBeenCalled();
    await act(async () => { await result.current.restoreSession("other"); });
    expect(setInput).toHaveBeenCalledExactlyOnceWith("");
  });

  it("restores saved reasoning with its duration when reopening a session", async () => {
    apiMocks.loadSessionDetail.mockResolvedValueOnce({
      session_id: "chat-live",
      messages: [
        { role: "user", content: "问题" },
        {
          role: "assistant",
          content: "回答",
          reasoning: "保存的思考",
          reasoningMs: 2400,
          turnId: "turn-saved",
          turnStatus: "completed",
        },
      ],
      turns: [],
      route: {},
      rag: {},
    });
    const { result } = controllerHarness();
    await act(async () => { await result.current.restoreSession("chat-live"); });
    const assistant = result.current.messages.find(m => m.role === "assistant");
    expect(assistant?.content).toBe("回答");
    expect(assistant?.reasoning).toBe("保存的思考");
    expect(assistant?.reasoningMs).toBe(2400);
  });

  it.each(["restoreSession", "hydrateSession"] as const)("ignores an older %s response after navigation", async method => {
    const first = deferred<unknown>();
    apiMocks.loadSessionDetail.mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce({ session_id: "current", messages: [], turns: [] });
    const { result, onResearchRunDiscovered } = controllerHarness();
    let pending!: Promise<void>;
    await act(async () => { pending = result.current[method]("old"); });
    await act(async () => { await result.current.restoreSession("current"); });
    await act(async () => {
      first.resolve({ session_id: "old", messages: [], turns: [], rag: { web_tools: { run_id: "old-run" } } });
      await pending;
    });
    expect(result.current.threadId).toBe("current");
    expect(onResearchRunDiscovered).not.toHaveBeenCalled();
    expect(apiMocks.loadResearchQueue).toHaveBeenCalledTimes(1);
  });

  it("does not abort the next stream when a previous stop is acknowledged late", async () => {
    const delayed = deferred<unknown>();
    apiMocks.cancelChatTurn.mockReturnValueOnce(delayed.promise);
    apiMocks.cancelChatResearchRuns.mockResolvedValue([]);
    const { result } = controllerHarness();
    await act(async () => { void result.current.send("first"); });
    const finishOld = finish;
    act(() => result.current.stop());
    act(() => result.current.transitionSession("other", [], null));
    await act(async () => { void result.current.send("second"); });
    await act(async () => {
      delayed.resolve({ turn_id: "turn-live", outcome: "already_completed" });
      finishOld();
    });
    expect(signal?.aborted).toBe(false);
    expect(result.current.messages[0].turnStatus).toBe("streaming");
    await act(async () => { finish(); });
  });

  it.each(["failed", "superseded", "completed"])("recovers a saved answer for a %s queue root without sending", async status => {
    const saved = status === "completed" ? "turn_queued" : "retry2";
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    apiMocks.loadSessionDetail.mockResolvedValueOnce({ session_id: "chat-live", messages: [], turns: [] })
      .mockResolvedValueOnce({
        session_id: "chat-live",
        messages: [{ role: "user", content: "follow up", turnId: saved }, { role: "assistant", content: "saved answer", turnId: saved }],
        turns: [{ turn_id: saved, status: "completed", user_message: "follow up", assistant_message: "saved answer" }],
      });
    apiMocks.loadResearchQueue.mockResolvedValueOnce({ messages: [
      { run_id: "run", id: "queued", content: "follow up", status: "pending" },
    ] });
    apiMocks.getChatTurnStatus.mockResolvedValue({
      turn_id: "turn_queued", status, completed_retry_turn_id: status === "completed" ? null : saved,
    });
    await act(async () => { await result.current.hydrateSession("chat-live"); });
    await act(async () => { await result.current.sendQueued("queued"); });
    expect(apiMocks.completeResearchFollowup).toHaveBeenCalledExactlyOnceWith("run", "queued", saved);
    expect(apiMocks.sendChatStream).not.toHaveBeenCalled();
    expect(result.current.messages.some(m => m.role === "assistant" && m.content === "saved answer")).toBe(true);
    expect(result.current.messages.some(m => m.researchQueued)).toBe(false);
  });

  it("keeps the queued question when the status belongs to another turn", async () => {
    apiMocks.loadSessionDetail.mockResolvedValue({ session_id: "chat-live", messages: [], turns: [] });
    apiMocks.loadResearchQueue.mockResolvedValue({ messages: [
      { run_id: "run", id: "queued", content: "follow up", status: "pending" },
    ] });
    apiMocks.getChatTurnStatus.mockResolvedValue({ turn_id: "other", status: "completed" });
    const { result } = controllerHarness();
    await act(async () => { await result.current.hydrateSession("chat-live"); });
    await act(async () => { await result.current.sendQueued("queued"); });
    expect(apiMocks.completeResearchFollowup).not.toHaveBeenCalled();
    expect(apiMocks.sendChatStream).not.toHaveBeenCalled();
    expect(result.current.messages.some(m => m.researchQueued?.id === "queued")).toBe(true);
  });

  it("keeps the selected opener only for the interrupted request and its explicit retry", async () => {
    const { result } = controllerHarness(undefined, undefined, "dafeiyu");
    apiMocks.sendChatStream.mockRejectedValueOnce(new Error("offline")).mockResolvedValue({
      reply:"那瓶药水都快成传家宝了。",session_id:"chat-fish",route:{role:"dafeiyu"},rag:{},
    });
    await act(async () => { await result.current.send("哈哈哈", undefined, {openerIndex:3}); });
    expect(result.current.streamRecovery?.openerIndex).toBe(3);
    await act(async () => { await result.current.retry(true); });
    for (const [question, history] of apiMocks.sendChatStream.mock.calls) {
      expect(question).toBe("哈哈哈");
      expect(history).toEqual([{role:"assistant",avatarRole:"dafeiyu",content:expect.stringContaining("背包里最珍贵")}]);
    }
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(2);
    expect(JSON.stringify(result.current.messages)).not.toContain("背包里最珍贵");
    await act(async () => { await result.current.send("聊点别的"); });
    expect(JSON.stringify(apiMocks.sendChatStream.mock.calls[2][1])).not.toContain("背包里最珍贵");
  });

  it("renders the final published answer instead of an earlier streamed draft", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-final", { turnId: "turn-final" });
      callbacks.onToken("unverified draft");
      callbacks.onDone({ session_id: "chat-final", turn_id: "turn-final", reply: "verified final answer" });
      return { reply: "unverified draft", session_id: "chat-final", turn_id: "turn-final", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-final" });
    await act(async () => { await result.current.send("verify my answer"); });
    const last = result.current.messages[result.current.messages.length - 1];
    expect(last?.content).toBe("verified final answer");
    expect(last?.turnStatus).toBe("completed");
  });

  it("does not resurrect streamed candidate text when the final publication is empty", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-empty-final", { turnId: "turn-empty" });
      callbacks.onToken("unpublished candidate");
      callbacks.onDone({ session_id: "chat-empty-final", turn_id: "turn-empty", reply: "" });
      return { reply: "unpublished candidate", session_id: "chat-empty-final", turn_id: "turn-empty", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-empty-final" });
    await act(async () => { await result.current.send("verify my answer"); });
    expect(result.current.messages[result.current.messages.length - 1]?.content).toBe("");
  });

  it("keeps the saved cancellation partial visible even with zero delivered tokens", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-cancel", { turnId: "turn-cancel" });
      callbacks.onCancelled({ turn_id: "turn-cancel", stage: "generation", partial: "saved partial" });
      return { reply: "", session_id: "chat-cancel", turn_id: "turn-cancel", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-cancel" });
    await act(async () => { await result.current.send("interruptible task"); });
    const last = result.current.messages[result.current.messages.length - 1];
    expect(last?.content).toBe("saved partial");
    expect(last?.turnStatus).toBe("interrupted");
  });

  it("uses the persisted cancellation partial for the visible answer and recovery, not stale tokens", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-cancel-stale", { turnId: "turn-cancel-stale" });
      callbacks.onToken("transient tokens that did not persist");
      callbacks.onCancelled({ turn_id: "turn-cancel-stale", stage: "generation", partial: "saved truth" });
      return { reply: "transient tokens that did not persist", session_id: "chat-cancel-stale", turn_id: "turn-cancel-stale", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-cancel-stale" });
    await act(async () => { await result.current.send("stop this task"); });
    const last = result.current.messages[result.current.messages.length - 1];
    expect(last?.content).toBe("saved truth");
    expect(last?.turnStatus).toBe("interrupted");
    expect(result.current.streamRecovery?.reply).toBe("saved truth");
  });

  it("removes an unpublished draft when cancellation persisted no text", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-cancel-empty", { turnId: "turn-cancel-empty" });
      callbacks.onToken("unpublished draft");
      callbacks.onCancelled({ turn_id: "turn-cancel-empty", stage: "generation", partial: "" });
      return { reply: "unpublished draft", session_id: "chat-cancel-empty", turn_id: "turn-cancel-empty", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-cancel-empty" });
    await act(async () => { await result.current.send("stop this task"); });
    const last = result.current.messages[result.current.messages.length - 1];
    expect(last?.content).toBe("");
    expect(last?.turnStatus).toBe("cancelled");
    expect(result.current.streamRecovery?.reply).toBe("");
  });

  it("rebuilds a cancelled continuation from its saved prefix and server suffix", async () => {
    apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, callbacks) => {
      callbacks.onSession("chat-resume-stop", { turnId: "turn-resume-stop" });
      callbacks.onToken("browser-only suffix");
      callbacks.onCancelled({ turn_id: "turn-resume-stop", stage: "generation", partial: " saved suffix" });
      return { reply: "browser-only suffix", session_id: "chat-resume-stop", turn_id: "turn-resume-stop", route: {}, rag: {} };
    });
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-resume-stop" });
    await act(async () => {
      await result.current.send(
        "resume",
        [
          { role: "user", content: "resume" },
          { role: "assistant", content: "saved prefix", avatarRole: "auto" },
        ],
        { continuationOfTurnId: "turn-resume-stop", partialReply: "saved prefix" },
      );
    });
    const last = result.current.messages[result.current.messages.length - 1];
    expect(last?.content).toBe("saved prefix saved suffix");
    expect(result.current.streamRecovery?.reply).toBe("saved prefix saved suffix");
  });

  it("submits into the same run, keeps streaming to the assistant, and reflects application", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    expect(result.current.canSteer).toBe(true);
    await act(async () => { await result.current.send("add omega"); });
    expect(apiMocks.steerResearchRun).toHaveBeenCalledWith("run-live", "add omega", { requestId: expect.stringMatching(/^steer_/) });
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(1);
    expect(apiMocks.cancelChatTurn).not.toHaveBeenCalled();
    expect(signal?.aborted).toBe(false);
    expect(result.current.messages[result.current.messages.length - 1].researchSteering?.status).toBe("pending");
    await act(async () => {
      callbacks.onToken?.("continued output");
      callbacks.onResearch?.(progress({ version: 2, steering: [{ id: "steer-1", content: "add omega", status: "applied" }] }));
    });
    expect(result.current.messages.find(message => message.role === "assistant" && message.content === "continued output")).toBeTruthy();
    expect(result.current.messages[result.current.messages.length - 1].researchSteering?.status).toBe("applied");
    await act(async () => { finish(); await stream!; });
    expect(result.current.canSteer).toBe(false);
  });

  it("guards duplicate submits and discards receipts after a session transition", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    let receive: (value: unknown) => void = () => {};
    apiMocks.steerResearchRun.mockImplementation(() => new Promise(resolve => { receive = resolve; }));
    let supplement: ReturnType<typeof result.current.send>;
    await act(async () => {
      supplement = result.current.send("add omega");
      await result.current.send("duplicate");
    });
    expect(apiMocks.steerResearchRun).toHaveBeenCalledTimes(1);
    await act(async () => {
      result.current.transitionSession("chat-other", [{ role: "user", content: "other session" }], null);
      receive({ research_context: { deep: { steering: [{ id: "steer-1", content: "add omega" }] } } });
      await supplement!;
    });
    expect(result.current.messages).toEqual([{ role: "user", content: "other session" }]);
    expect(result.current.researchProgress).toBeNull();
    await act(async () => { finish(); await stream!; });
    expect(result.current.messages).toEqual([{ role: "user", content: "other session" }]);
  });

  it("keeps selected attachments and the request identity on a failed supplement retry", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    apiMocks.steerResearchRun.mockRejectedValueOnce(new Error("response lost"));
    let accepted: unknown;
    await act(async () => {
      accepted = await result.current.send("use these files", undefined, { attachmentIds: ["att-b", "att-a"] });
    });
    expect(accepted).toBe(false);
    const firstRequest = apiMocks.steerResearchRun.mock.calls[0][2];
    expect(firstRequest.attachmentIds).toEqual(["att-a", "att-b"]);
    await act(async () => {
      accepted = await result.current.send("use these files", undefined, { attachmentIds: ["att-a", "att-b", "att-a"] });
    });
    expect(accepted).toBe(true);
    expect(apiMocks.steerResearchRun.mock.calls[1][2]).toEqual(firstRequest);
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(1);
    expect(signal?.aborted).toBe(false);
    await act(async () => { finish(); await stream!; });
  });

  it("uses a new request identity when the attachment selection changes after failure", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    apiMocks.steerResearchRun.mockRejectedValue(new Error("response lost"));
    await act(async () => {
      await result.current.send("use this file", undefined, { attachmentIds: ["att-a"] });
      await result.current.send("use this file", undefined, { attachmentIds: ["att-b"] });
    });
    const requests = apiMocks.steerResearchRun.mock.calls.map(call => call[2]);
    expect(requests[1].requestId).not.toBe(requests[0].requestId);
    expect(requests[1].attachmentIds).toEqual(["att-b"]);
    await act(async () => { finish(); await stream!; });
  });

  it("never sends a new chat turn when the current executor cannot steer", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    await act(async () => { callbacks.onResearch?.(progress({ version: 2, steering_supported: false })); });
    expect(result.current.canSteer).toBe(false);
    await act(async () => { await result.current.send("add omega"); });
    expect(apiMocks.steerResearchRun).not.toHaveBeenCalled();
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(1);
    await act(async () => { finish(); await stream!; });
  });

  it("persists a queued next question without touching the active stream", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    apiMocks.queueResearchFollowup.mockResolvedValue({ id: "run-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    await act(async () => { await result.current.queue("next question"); });
    expect(apiMocks.queueResearchFollowup).toHaveBeenCalledWith("run-live", "next question", expect.stringMatching(/^queue_/), []);
    expect(apiMocks.steerResearchRun).not.toHaveBeenCalled();
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(1);
    expect(signal?.aborted).toBe(false);
    expect(result.current.messages[result.current.messages.length - 1].researchQueued?.status).toBe("pending");
    await act(async () => { finish(); await stream!; });
  });

  it("retries an attachment queue with the same identity and changes it for a new selection", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    let stream: ReturnType<typeof result.current.send>;
    await act(async () => { stream = result.current.send("compare alpha"); });
    apiMocks.queueResearchFollowup.mockRejectedValue(new Error("response lost"));
    await act(async () => {
      expect(await result.current.queue("next task", ["att-a"])).toBe(false);
      expect(await result.current.queue("next task", ["att-a", "att-a"])).toBe(false);
      expect(await result.current.queue("next task", ["att-b"])).toBe(false);
    });
    const calls = apiMocks.queueResearchFollowup.mock.calls;
    expect(calls[0]).toEqual(calls[1]);
    expect(calls[2][2]).not.toBe(calls[1][2]);
    expect(calls[2][3]).toEqual(["att-b"]);
    expect(apiMocks.sendChatStream).toHaveBeenCalledTimes(1);
    await act(async () => { finish(); await stream!; });
  });

  it("keeps a recovered queue intact while the parent is still streaming or unavailable", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    apiMocks.loadSessionDetail.mockResolvedValue({ session_id:"chat-live", messages:[], turns:[] });
    apiMocks.loadResearchQueue.mockResolvedValue({
      messages:[{run_id:"run-live", id:"queue-old",content:"follow up",status:"pending"}],
      progress:[{...progress({status:"completed"}), turn_id:"turn-parent"}],
    });
    await act(async () => { await result.current.hydrateSession("chat-live"); });
    for (const status of ["pending","streaming","unknown","unavailable"]) {
      apiMocks.getChatTurnStatus.mockRejectedValueOnce(new Error("404 Not Found"));
      if (status === "unavailable") apiMocks.getChatTurnStatus.mockRejectedValueOnce(new Error("offline"));
      else apiMocks.getChatTurnStatus.mockResolvedValueOnce({turn_id:"turn-parent",status});
      await act(async () => { await result.current.sendQueued("queue-old"); });
      expect(apiMocks.getChatTurnStatus).toHaveBeenLastCalledWith("turn-parent");
      expect(result.current.messages[result.current.messages.length - 1]?.researchQueued?.id).toBe("queue-old");
      expect(apiMocks.sendChatStream).not.toHaveBeenCalled();
    }
  });

  it("restores queued attachments and sends only that selection in the later turn", async () => {
    const { result } = controllerHarness(undefined, { activeChatThreadId: "chat-live" });
    apiMocks.loadSessionDetail.mockResolvedValue({ session_id: "chat-live", messages: [], turns: [] });
    apiMocks.loadResearchQueue.mockResolvedValue({ messages: [{
      run_id: "run-old", id: "queue-old", content: "use the saved file", status: "pending",
      attachment_refs: [{ attachment_id: "att-saved", content_hash: "hash-saved" }],
    }] });
    apiMocks.getChatTurnStatus.mockRejectedValue(new Error("404 Not Found"));
    await act(async () => { await result.current.hydrateSession("chat-live"); });
    expect(result.current.messages[result.current.messages.length - 1]?.researchQueued?.attachmentIds).toEqual(["att-saved"]);
    let delivery: Promise<void>;
    await act(async () => { delivery = result.current.sendQueued("queue-old"); });
    expect(apiMocks.sendChatStream.mock.calls[0][2].attachmentIds).toEqual(["att-saved"]);
    expect(apiMocks.sendChatStream.mock.calls[0][2].turnId).toBe("turn_queue-old");
    await act(async () => { finish(); await delivery!; });
  });
});

describe("useChatController stop behavior", () => {
  beforeEach(() => {
    operationRegistry.cancelAll();
    vi.clearAllMocks();
    apiMocks.cancelChatResearchRuns.mockResolvedValue([]);
    apiMocks.cancelChatTurn.mockResolvedValue({
      turn_id: "turn-stop",
      outcome: "accepted",
      status: "streaming",
      cancel_requested_at: "2026-08-21T00:00:00+00:00",
    });
    apiMocks.getChatTurnStatus.mockResolvedValue({
      turn_id: "turn-stop",
      status: "interrupted",
      assistant_message: "partial token",
    });
  });

  it.each([
    ["interrupted", "persisted partial"], ["cancelled", ""], ["completed", "persisted answer"],
  ])("uses the durable %s result if the stop event never arrives", async (status, text) => {
    vi.useFakeTimers();
    try {
      apiMocks.getChatTurnStatus.mockResolvedValue({
        turn_id: "turn-stop", operation_id: "server-op", status, assistant_message: text,
      });
      apiMocks.sendChatStream.mockImplementation(async (_q, _h, _o, cb, request) => {
        cb.onSession("chat-stop", { turnId: "turn-stop", operationId: "server-op" });
        cb.onToken("unverified draft");
        return new Promise((_resolve, reject) => request.signal.addEventListener("abort",
          () => reject(new DOMException("closed", "AbortError"))));
      });
      const { result } = controllerHarness();
      await act(async () => { void result.current.send("question"); });
      await act(async () => { result.current.stop(); });
      expect(apiMocks.cancelChatTurn).toHaveBeenCalledWith("turn-stop", "server-op");
      await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
      expect(result.current.messages[1]).toMatchObject({ content: text, turnStatus: status });
      expect(result.current.isSending).toBe(false);
      expect(result.current.streamRecovery?.reply).toBe(status === "completed" ? undefined : text);
      expect(operationRegistry.size).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("registers a cooperative cancel, polls the durable state, and never commits partials", async () => {
    apiMocks.cancelChatResearchRuns.mockResolvedValue([{ id: "research-stop" }]);
    apiMocks.sendChatStream.mockImplementation(
      async (_question, _history, _options, callbacks, requestOptions) =>
        new Promise((resolve, reject) => {
          callbacks.onSession("chat-stop", {
            turnId: "turn-stop",
            operationId: "op-stop",
          });
          callbacks.onRoute({ role: "nahida", mode: "normal", model_profile: "flash" });
          callbacks.onRag({ web_tools: { run_id: "research-rag" } });
          callbacks.onResearch({
            run_id: "research-stop",
            status: "running",
            stage: "searching",
            provider_status: "",
            stop_reason: "",
            error: "",
            query_attempt_count: 0,
            selected_source_count: 0,
            version: 1,
          });
          callbacks.onToken("partial token");
          // The cooperative cancel closes the stream from the server side:
          // the cancelled SSE event arrives, then the request ends normally.
          apiMocks.cancelChatTurn.mockImplementation(async () => {
            callbacks.onCancelled({
              turn_id: "turn-stop",
              operation_id: "op-stop",
              stage: "generation",
              partial: "partial token",
            });
            resolve({
              reply: "partial token",
              session_id: "chat-stop",
              turn_id: "turn-stop",
              route: { role: "nahida" },
              rag: {},
            });
            return {
              turn_id: "turn-stop",
              outcome: "accepted",
              status: "streaming",
              cancel_requested_at: "2026-08-21T00:00:00+00:00",
            };
          });
        }),
    );

    const { result, onResearchRunDiscovered } = controllerHarness(
      { source: "", runId: "", use: false },
      { activeChatThreadId: "chat-stop" },
    );

    let sendPromise: ReturnType<typeof result.current.send> | undefined;
    await act(async () => {
      sendPromise = result.current.send("question");
      await Promise.resolve();
    });
    expect(result.current.isSending).toBe(true);

    await act(async () => {
      result.current.stop();
      await sendPromise;
    });

    // G12 decision 20: the POST carries the client's expected operation id
    // and only confirms registration.
    expect(apiMocks.cancelChatTurn).toHaveBeenCalledWith(
      "turn-stop",
      expect.any(String),
    );
    // eslint-disable-next-line no-console
    console.log(
      "DEBUG cancel impl used:",
      apiMocks.cancelChatTurn.getMockImplementation() ? "custom" : "default",
    );
    // The cancelled SSE event delivered the durable terminal state; the UI
    // must reflect it (cancelled with no output, interrupted with partial).
    await vi.waitFor(() => {
      const lastMessage =
        result.current.messages[result.current.messages.length - 1];
      expect(lastMessage?.turnStatus).toBe("interrupted");
      expect(lastMessage?.content).toContain("partial token");
    });
    // Decision 13: the frontend never commits partials.
    expect(apiMocks.commitTurn).not.toHaveBeenCalled();
    expect(result.current.isSending).toBe(false);
    expect(apiMocks.cancelChatResearchRuns).toHaveBeenCalledWith("turn-stop");
    await vi.waitFor(() => {
      expect(onResearchRunDiscovered).toHaveBeenCalledWith("research-rag");
      expect(onResearchRunDiscovered).toHaveBeenCalledWith("research-stop", true);
      expect(result.current.researchProgress).toBeNull();
    });
    expect(operationRegistry.size).toBe(0);
  });

  it("consumes one recovered ResearchRun and keeps its id in turn evidence", async () => {
    const recoveredRag = {
      status: "found",
      query: "recovered",
      retrieval_mode: "hybrid",
      reason: "",
      context: "",
      sources: "",
      result_count: 0,
      results: [],
      debug: {},
      attempts: [],
      rewritten_query: "",
      web_context: {
        used: true,
        run_id: "research-recovered-1",
        source: "research_run",
      },
    };
    apiMocks.sendChatStream.mockImplementation(
      async (_question, _history, _options, callbacks) => {
        callbacks.onSession("chat-recovered", { turnId: "turn-recovered" });
        callbacks.onRoute({ role: "nahida" });
        callbacks.onRag(recoveredRag);
        callbacks.onDone({
          session_id: "chat-recovered",
          turn_id: "turn-recovered",
          reply: "answer from recovered sources",
        });
        return {
          reply: "answer from recovered sources",
          session_id: "chat-recovered",
          turn_id: "turn-recovered",
          route: { role: "nahida" },
          rag: recoveredRag,
        };
      },
    );

    const { result, setUseWebLookup } = controllerHarness(
      { source: "RECOVERED SOURCE BLOCK", runId: "research-recovered-1", use: true },
      { activeChatThreadId: "chat-recovered" },
    );

    await act(async () => {
      await result.current.send("use the recovered evidence");
    });

    expect(apiMocks.sendChatStream.mock.calls[0]?.[2]).toEqual(
      expect.objectContaining({
        webContext: "RECOVERED SOURCE BLOCK",
        webContextRunId: "research-recovered-1",
      }),
    );
    expect(setUseWebLookup).toHaveBeenCalledWith(false);
    const messages = result.current.messages;
    const assistant = messages[messages.length - 1];
    expect(assistant?.evidence?.rag?.web_context?.run_id).toBe("research-recovered-1");
  });

  it("does not attach the previous source block to a fresh research command", async () => {
    apiMocks.sendChatStream.mockResolvedValue({
      session_id: "chat-new-topic", route: {}, rag: {}, reply: "new topic",
    });
    const { result, setUseWebLookup } = controllerHarness(
      { source: "OLD SOURCE", runId: "old", use: true },
      { activeChatThreadId: "chat-new-topic" },
    );
    await act(async () => { await result.current.send("请深度研究：another subject"); });
    expect(apiMocks.sendChatStream.mock.calls[0]?.[2]).toMatchObject({
      webContext: "", webContextRunId: undefined,
    });
    expect(setUseWebLookup).toHaveBeenCalledWith(false);
  });

  it("restores committed learning state instead of interrupted attempted state", async () => {
    apiMocks.loadSessionDetail.mockResolvedValue({
      session_id: "chat-restore",
      kind: "active",
      path: "",
      messages: [
        { role: "user", content: "继续", turnId: "turn-interrupted", turnStatus: "interrupted" },
        { role: "assistant", content: "partial", avatarRole: "nahida", turnId: "turn-interrupted", turnStatus: "interrupted" },
      ],
      settings: {},
      route: {
        learning_state: {
          protocol: "socratic_rediscovery",
          objective: "planned objective must not win",
          phase: "complete",
          unresolved_gap: "planned gap",
        },
      },
      rag: {},
      learning_state: {
        protocol: "socratic_rediscovery",
        objective: "committed objective",
        phase: "repair",
        unresolved_gap: "committed gap",
        hint_level: 0,
        turn_count: 2,
        payload: { pedagogy_evaluation: { final_decision: "reject", reasons: ["reasoning_incomplete"] } },
      },
      summary: {},
      navigation: {},
      pedagogy: { mode: "socratic_rediscovery", phase: "repair", move: "minimal_repair" },
      latest_attempted_pedagogy: { phase: "complete" },
      conversation_instruction: "",
      turns: [
        { turn_id: "turn-completed", status: "completed", user_message: "explain", assistant_message: "answer", pedagogy_snapshot: { committed_learning_state: { phase: "repair" } } },
        { turn_id: "turn-interrupted", status: "interrupted", user_message: "继续", assistant_message: "partial", pedagogy_snapshot: { learning_state_after: { phase: "complete" } } },
      ],
      raw: "",
    });

    const { result } = controllerHarness();
    await act(async () => {
      await result.current.restoreSession("chat-restore");
    });

    const restoredLearningState = result.current.lastChat?.route?.learning_state as
      | Record<string, unknown>
      | undefined;
    expect(restoredLearningState?.objective).toBe("committed objective");
    expect(restoredLearningState?.phase).toBe("repair");
    expect(restoredLearningState?.unresolved_gap).toBe("committed gap");
    expect(restoredLearningState?.objective).not.toBe("planned objective must not win");
  });
});
