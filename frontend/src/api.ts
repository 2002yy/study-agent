import { consumePendingRepairTarget } from "./features/answer-ui/repairTarget";
import type {
  ApiSnapshot,
  ChatMessage,
  ChatResponse,
  ChatResearchProgress,
  ChatSettings,
  ComputationPayload,
  HealthResponse,
  MemoryStatusResponse,
  MemoryRunResponse,
  MemoryUpdate,
  WebLookupRunResponse,
  RagSettings,
  ReasoningClearResponse,
  ReasoningStorageStats,
  RagStatusResponse,
  RagRunResponse,
  KnowledgeDocumentListResponse,
  RoleResponse,
  SessionDetailResponse,
  SessionArchiveResponse,
  SessionNewResponse,
  SessionRow,
  ToolRunResponse,
  ToolSpec,
  WechatMessageItem,
  WechatMessageResponse,
  WechatSearchResponse,
  WechatStateResponse,
  WorkflowRunDetail,
  WorkflowRunSummary,
  RuntimeSettingsResponse,
  SearchProviderHealthResponse
} from "./types";
import { consumePendingRestoreTarget } from "./features/answer-ui/restoreTarget";
import { consumePendingSkillSelection } from "./features/skills/skillSelection";
import { authHeaders } from "./apiToken";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export type LocalSkill = { id: string; name: string; description: string; content: string; enabled: boolean };
export function listLocalSkills(): Promise<{ skills: LocalSkill[] }> {
  return requestJson("/skills");
}
export function importLocalSkill(content: string): Promise<LocalSkill> {
  return requestJson("/skills", { method: "POST", body: JSON.stringify({ content }) });
}
export function setLocalSkillEnabled(id: string, enabled: boolean): Promise<LocalSkill> {
  return requestJson(`/skills/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ enabled }) });
}
export function deleteLocalSkill(id: string): Promise<{ deleted: boolean }> {
  return requestJson(`/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
}

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  // Merge, don't replace: spreading the whole options object after `headers`
  // let any caller with its own Content-Type (cancel, steer, follow-up) drop the
  // token header and get a 401 in a deployment that requires one.
  const { headers, ...rest } = options ?? {};
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...(headers ?? {}),
    },
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }
  return (await response.json()) as T;
}

async function uploadForm<T>(path: string, formData: FormData): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: authHeaders(),
    body: formData
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }
  return (await response.json()) as T;
}

type ChatRequestOptions = {
  ragEnabled: boolean;
  sessionId?: string;
  chatSettings: ChatSettings;
  ragSettings: RagSettings;
  keepCurrentRole?: boolean;
  webContext?: string;
  webContextRunId?: string;
  answerOnly?: boolean;
  webConsent?: boolean;
  conversationInstruction?: string;
  previousMode?: string;
  scene?: "single" | "group";
  continuationOfTurnId?: string;
  retryOfTurnId?: string;
  partialReply?: string;
  turnId?: string;
  operationId?: string;
  /** This message's attachment selection (validated server-side). */
  attachmentIds?: string[];
  // G16 decision 6: frontend confirm-dialog consent for cross-session
  // memory (ask policy). Persisted server-side as a session-level grant.
  memoryConsent?: boolean;
};

type ChatStreamHandlers = {
  onSession?: (sessionId: string, meta?: { turnId?: string; operationId?: string
  }) => void;
  onCancelled?: (data: Record<string, unknown>) => void;
  onRoute?: (route: Record<string, unknown>) => void;
  onRag?: (rag: ChatResponse["rag"]) => void;
  onResearch?: (progress: ChatResearchProgress) => void;
  // Slice B: a server-validated, evidence-bound computation result.
  onComputation?: (payload: ComputationPayload) => void;
  // Live model reasoning (separate from answer text; never part of `reply`).
  onReasoning?: (text: string) => void;
  onToken?: (token: string) => void;
  onUsage?: (usage: Record<string, unknown>) => void;
  onDone?: (done: Record<string, unknown>) => void;
  onError?: (error: Record<string, unknown>) => void;
};

type WechatStreamHandlers = {
  onSession?: (meta: { groupThreadId: string; messageId?: string; operationId?: string }) => void;
  onRag?: (rag: Record<string, unknown>) => void;
  onReasoning?: (text: string) => void;
  onToken?: (token: string) => void;
  onDone?: (done: Record<string, unknown>) => void;
  onError?: (error: Record<string, unknown>) => void;
};

type SseMessage = {
  event: string;
  data: Record<string, unknown>;
};

function buildChatPayload(userInput: string, history: ChatMessage[], options: ChatRequestOptions): Record<string, unknown> {
  // Identity only: the server resolves the source from saved turns, and the
  // choice belongs to this one message.
  const restore = options.answerOnly ? undefined : consumePendingRestoreTarget();
  const repair = options.answerOnly ? undefined : consumePendingRepairTarget(userInput, options.sessionId);
  return {
    user_input: userInput,
    selected_skill_ids: options.answerOnly || (options.scene && options.scene !== "single") ? [] : consumePendingSkillSelection(),
    selected_role: options.chatSettings.selectedRole,
    selected_mode: options.chatSettings.selectedMode,
    selected_model: "flash",
    relationship_mode: options.chatSettings.relationshipMode,
    scene: options.scene ?? "single",
    conversation_instruction: options.conversationInstruction ?? "",
    performance_mode: null,
    context_mode: options.chatSettings.contextMode || null,
    previous_mode: options.previousMode ?? null,
    chat_history: history.map((message) => ({
      role: message.role,
      content: message.content,
      avatarRole: message.avatarRole
    })),
    keep_current_role: options.keepCurrentRole ?? false,
    session_id: options.sessionId,
    rag_enabled: options.ragEnabled,
    rag_top_k: options.ragSettings.chatTopK,
    rag_search_top_k: options.ragSettings.topK,
    rag_chat_top_k: options.ragSettings.chatTopK,
    rag_retrieval_mode: options.ragSettings.retrievalMode,
    rag_min_score: options.ragSettings.minScore,
    web_context: options.webContext ?? "",
    web_context_run_id: options.webContextRunId ?? null,
    ...(options.answerOnly ? { answer_only: true, web_consent: !!options.webConsent } : {}),
    memory_consent: options.memoryConsent ?? false,
    continuation_of_turn_id: options.continuationOfTurnId ?? null,
    retry_of_turn_id: options.retryOfTurnId ?? null,
    partial_reply: options.partialReply ?? "",
    turn_id: options.turnId ?? null,
    operation_id: options.operationId ?? null,
    // Message-level attachment identity: only this message's selection.
    attachment_ids: options.attachmentIds ?? [],
    // Explicit older-version choice; the HTML never travels from the browser.
    interactive_repair: !options.retryOfTurnId && !options.continuationOfTurnId && (!options.scene || options.scene === "single") ? repair : null,
    interactive_restore: restore ? { id: restore.id, revision: restore.revision } : null
  };
}

function parseSseMessages(raw: string): SseMessage[] {
  return raw
    .split(/\r?\n\r?\n/)
    .map((block) => block.trim())
    .filter(Boolean)
    .map((block) => {
      let event = "message";
      const dataLines: string[] = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          event = line.slice("event:".length).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice("data:".length).trimStart());
        }
      }
      const dataText = dataLines.join("\n") || "{}";
      return {
        event,
        data: JSON.parse(dataText) as Record<string, unknown>
      };
    });
}

let _lastSnapshot: ApiSnapshot | null = null;
let _refreshGeneration = 0;

export async function loadApiSnapshot(): Promise<ApiSnapshot> {
  const generation = ++_refreshGeneration;
  const results = await Promise.allSettled([
    requestJson<HealthResponse>("/health"),
    requestJson<RagStatusResponse>("/rag/status"),
    requestJson<{ tools: ToolSpec[] }>("/tools"),
    requestJson<{ runs: WorkflowRunSummary[] }>("/workflows/runs"),
    requestJson<{ sessions: SessionRow[] }>("/sessions"),
    requestJson<RuntimeSettingsResponse>("/runtime/settings"),
    requestJson<MemoryStatusResponse>("/memory"),
    requestJson<WechatStateResponse>("/wechat")
  ]);
  const errors: Record<string, string> = {};
  const read = <T>(index: number, key: string): T | null => {
    const result = results[index];
    if (result.status === "fulfilled") {
      return result.value as T;
    }
    errors[key] = result.reason instanceof Error ? result.reason.message : String(result.reason);
    return null;
  };

  const health = read<HealthResponse>(0, "health");
  const ragStatus = read<RagStatusResponse>(1, "rag");
  const tools = read<{ tools: ToolSpec[] }>(2, "tools");
  const workflows = read<{ runs: WorkflowRunSummary[] }>(3, "workflows");
  const sessions = read<{ sessions: SessionRow[] }>(4, "sessions");
  const runtimeSettings = read<RuntimeSettingsResponse>(5, "settings");
  const memoryStatus = read<MemoryStatusResponse>(6, "memory");
  const wechat = read<WechatStateResponse>(7, "wechat");

  if (generation !== _refreshGeneration) {
    // A newer refresh started while this one was in-flight — discard
    return _lastSnapshot ?? {
      health: null, ragStatus: null, tools: [], workflowRuns: [],
      sessions: [], runtimeSettings: null, memoryStatus: null, wechat: null,
      error: "snapshot refresh superseded", errors: {}
    };
  }

  const next: ApiSnapshot = {
    health,
    ragStatus,
    tools: tools?.tools ?? [],
    workflowRuns: workflows?.runs ?? [],
    sessions: sessions?.sessions ?? [],
    runtimeSettings,
    memoryStatus,
    wechat,
    error: errors.health ?? "",
    errors
  };

  // Preserve last-good data for failed modules
  if (_lastSnapshot) {
    const nameMap: Array<[keyof ApiSnapshot, string]> = [
      ["ragStatus", "rag"], ["tools", "tools"],
      ["workflowRuns", "workflows"], ["sessions", "sessions"],
      ["runtimeSettings", "settings"], ["memoryStatus", "memory"],
      ["wechat", "wechat"],
    ];
    for (const [key, errorKey] of nameMap) {
      if (errors[errorKey] && _lastSnapshot[key] != null) {
        (next as Record<string, unknown>)[key] = _lastSnapshot[key];
      }
    }
  }

  _lastSnapshot = next;
  return next;
}

export async function checkSearchProviderHealth(
  options: { signal?: AbortSignal } = {},
): Promise<SearchProviderHealthResponse> {
  return requestJson<SearchProviderHealthResponse>("/health/providers/probe", {
    method: "POST",
    signal: options.signal,
  });
}

export async function saveRuntimeSettings(payload: Partial<RuntimeSettingsResponse["settings"]>): Promise<RuntimeSettingsResponse> {
  return requestJson<RuntimeSettingsResponse>("/runtime/settings", {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export async function loadReasoningStorage(): Promise<ReasoningStorageStats> {
  return requestJson<ReasoningStorageStats>("/runtime/reasoning-storage");
}

export async function clearReasoningStorage(): Promise<ReasoningClearResponse> {
  return requestJson<ReasoningClearResponse>("/runtime/reasoning-storage", {
    method: "DELETE"
  });
}

export async function loadRole(roleId: string): Promise<RoleResponse> {
  return requestJson<RoleResponse>(`/roles/${encodeURIComponent(roleId)}`);
}

export async function createMemoryRun(updates: MemoryUpdate[]): Promise<MemoryRunResponse> {
  return requestJson<MemoryRunResponse>("/memory-runs", {
    method: "POST",
    body: JSON.stringify({ updates })
  });
}

export async function loadMemoryRun(runId: string): Promise<MemoryRunResponse> {
  return requestJson<MemoryRunResponse>(`/memory-runs/${encodeURIComponent(runId)}`);
}

export async function commitMemoryRun(runId: string): Promise<MemoryRunResponse> {
  return requestJson<MemoryRunResponse>(
    `/memory-runs/${encodeURIComponent(runId)}/commit`,
    { method: "POST" }
  );
}

export async function loadWechatState(groupThreadId?: string): Promise<WechatStateResponse> {
  const suffix = groupThreadId ? `?group_thread_id=${encodeURIComponent(groupThreadId)}` : "";
  return requestJson<WechatStateResponse>(`/wechat${suffix}`);
}

export async function resetWechat(groupThreadId?: string): Promise<WechatStateResponse> {
  const suffix = groupThreadId ? `?group_thread_id=${encodeURIComponent(groupThreadId)}` : "";
  return requestJson<WechatStateResponse>(`/wechat/threads${suffix}`, { method: "POST" });
}

export async function markWechatRead(groupThreadId?: string): Promise<WechatStateResponse> {
  if (groupThreadId) {
    return requestJson<WechatStateResponse>(
      `/wechat/threads/${encodeURIComponent(groupThreadId)}`,
      { method: "PATCH" }
    );
  }
  return requestJson<WechatStateResponse>("/wechat/mark-read", { method: "POST" });
}

export async function createWechatOpening(chatSettings: ChatSettings, groupThreadId?: string): Promise<WechatStateResponse> {
  return requestJson<WechatStateResponse>("/wechat/opening", {
    method: "POST",
    body: JSON.stringify({
      selected_role: chatSettings.selectedRole,
      selected_model: "flash",
      relationship_mode: chatSettings.relationshipMode,
      performance_mode: null,
      group_thread_id: groupThreadId
    })
  });
}

export async function sendWechatMessage(
  message: string,
  options: {
    groupThreadId?: string;
    ragEnabled: boolean;
    chatSettings: ChatSettings;
    ragSettings: RagSettings;
  }
): Promise<WechatMessageResponse> {
  return requestJson<WechatMessageResponse>("/wechat/message", {
    method: "POST",
    body: JSON.stringify(buildWechatPayload(message, options))
  });
}

function buildWechatPayload(
  message: string,
  options: {
    groupThreadId?: string;
    ragEnabled: boolean;
    chatSettings: ChatSettings;
    ragSettings: RagSettings;
  }
): Record<string, unknown> {
  return {
    message,
    group_thread_id: options.groupThreadId,
    selected_model: "flash",
    relationship_mode: options.chatSettings.relationshipMode,
    performance_mode: null,
    rag_enabled: options.ragEnabled,
    rag_top_k: options.ragSettings.chatTopK,
    rag_search_top_k: options.ragSettings.topK,
    rag_chat_top_k: options.ragSettings.chatTopK,
    rag_retrieval_mode: options.ragSettings.retrievalMode,
    rag_min_score: options.ragSettings.minScore
  };
}

// Transport framing only. Each endpoint owns its terminal, cancellation and error policy.
async function consumeSse(
  read: () => Promise<ReadableStreamReadResult<Uint8Array>>,
  handleMessage: (message: SseMessage) => void
): Promise<void> {
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? "";
    for (const message of parseSseMessages(parts.join("\n\n"))) {
      handleMessage(message);
    }
  }

  buffer += decoder.decode();
  for (const message of parseSseMessages(buffer)) {
    handleMessage(message);
  }
}

export async function sendWechatMessageStream(
  message: string,
  options: {
    groupThreadId?: string;
    ragEnabled: boolean;
    chatSettings: ChatSettings;
    ragSettings: RagSettings;
  },
  handlers: WechatStreamHandlers = {},
  requestOptions: { signal?: AbortSignal } = {}
): Promise<WechatMessageResponse> {
  const response = await fetch(`${API_BASE_URL}/wechat/message/stream`, {
    method: "POST",
    signal: requestOptions.signal,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders()
    },
    body: JSON.stringify(buildWechatPayload(message, options))
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }
  if (!response.body) {
    return sendWechatMessage(message, options);
  }

  const reader = response.body.getReader();
  let reply = "";
  let sessionId = options.groupThreadId ?? "";
  let content = "";
  let messages: WechatMessageItem[] = [];
  let reasoning = "";
  let reasoningMs = 0;
  let state: Record<string, unknown> = {};
  let rag: Record<string, unknown> = {};

  const handleMessage = (sseMessage: SseMessage) => {
    if (sseMessage.event === "session") {
      if (typeof sseMessage.data.group_thread_id === "string") {
        sessionId = sseMessage.data.group_thread_id;
        handlers.onSession?.({
          groupThreadId: sessionId,
          messageId: typeof sseMessage.data.message_id === "string" ? sseMessage.data.message_id : undefined,
          operationId: typeof sseMessage.data.operation_id === "string" ? sseMessage.data.operation_id : undefined
        });
      }
      return;
    }
    if (sseMessage.event === "rag") {
      rag = sseMessage.data.rag && typeof sseMessage.data.rag === "object" ? (sseMessage.data.rag as Record<string, unknown>) : sseMessage.data;
      handlers.onRag?.(rag);
      return;
    }
    if (sseMessage.event === "reasoning") {
      const text = typeof sseMessage.data.text === "string" ? sseMessage.data.text : "";
      if (text) handlers.onReasoning?.(text);
      return;
    }
    if (sseMessage.event === "token") {
      const text = typeof sseMessage.data.text === "string" ? sseMessage.data.text : "";
      reply += text;
      handlers.onToken?.(text);
      return;
    }
    if (sseMessage.event === "done") {
      if (typeof sseMessage.data.session_id === "string") {
        sessionId = sseMessage.data.session_id;
      }
      if (typeof sseMessage.data.reply === "string") {
        reply = sseMessage.data.reply;
      }
      if (typeof sseMessage.data.content === "string") {
        content = sseMessage.data.content;
      }
      if (Array.isArray(sseMessage.data.messages)) {
        messages = sseMessage.data.messages as WechatMessageItem[];
      }
      if (typeof sseMessage.data.reasoning === "string") {
        reasoning = sseMessage.data.reasoning;
      }
      if (typeof sseMessage.data.reasoning_ms === "number") {
        reasoningMs = sseMessage.data.reasoning_ms;
      }
      if (sseMessage.data.state && typeof sseMessage.data.state === "object") {
        state = sseMessage.data.state as Record<string, unknown>;
      }
      if (sseMessage.data.rag && typeof sseMessage.data.rag === "object") {
        rag = sseMessage.data.rag as Record<string, unknown>;
      }
      handlers.onDone?.(sseMessage.data);
      return;
    }
    if (sseMessage.event === "error") {
      handlers.onError?.(sseMessage.data);
      const detail = typeof sseMessage.data.message === "string" ? sseMessage.data.message : "微信群流式请求失败";
      throw new Error(detail);
    }
  };

  await consumeSse(() => reader.read(), handleMessage);

  return {
    reply,
    content,
    messages,
    reasoning,
    reasoning_ms: reasoningMs,
    state,
    session_id: sessionId,
    group_thread_id: sessionId,
    rag
  };
}

export async function searchWechat(keyword: string, maxResults = 10, groupThreadId?: string): Promise<WechatSearchResponse> {
  const params = new URLSearchParams({
    keyword,
    max_results: String(maxResults),
  });
  if (groupThreadId) params.set("group_thread_id", groupThreadId);
  return requestJson<WechatSearchResponse>(`/wechat/messages?${params.toString()}`);
}

// G4: server-side paged + searchable listing so older sessions stay
// reachable from the navigator.
export async function searchSessions(options: {
  query?: string;
  limit?: number;
  offset?: number;
}): Promise<{ sessions: SessionRow[]; total: number }> {
  const params = new URLSearchParams();
  if (options.query) params.set("q", options.query);
  params.set("limit", String(options.limit ?? 50));
  params.set("offset", String(options.offset ?? 0));
  return requestJson<{ sessions: SessionRow[]; total: number }>(
    `/sessions?${params.toString()}`
  );
}

export async function loadSessionDetail(sessionId: string): Promise<SessionDetailResponse> {
  return requestJson<SessionDetailResponse>(`/sessions/${encodeURIComponent(sessionId)}`);
}

export async function createNewSession(): Promise<SessionNewResponse> {
  return requestJson<SessionNewResponse>("/sessions", { method: "POST" });
}

export async function archiveSession(sessionId: string): Promise<SessionArchiveResponse> {
  return requestJson<SessionArchiveResponse>(`/sessions/${encodeURIComponent(sessionId)}/archive`, { method: "POST" });
}

export type InteractiveStateSnapshot = {
  component_id: string;
  revision: number;
  state: Record<string, unknown>;
  updated_at: string;
};

/** Host-owned snapshot of where the learner left one generated document. */
export async function saveInteractiveState(
  sessionId: string,
  componentId: string,
  revision: number,
  state: Record<string, unknown>
): Promise<InteractiveStateSnapshot> {
  return requestJson<InteractiveStateSnapshot>(
    `/sessions/${encodeURIComponent(sessionId)}/interactive-state`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ component_id: componentId, revision, state })
    }
  );
}

export async function loadInteractiveState(
  sessionId: string,
  componentId: string,
  revision: number
): Promise<InteractiveStateSnapshot> {
  return requestJson<InteractiveStateSnapshot>(
    `/sessions/${encodeURIComponent(sessionId)}/interactive-state/${encodeURIComponent(componentId)}?revision=${revision}`
  );
}

export async function createRagQueryRun(query: string, settings: RagSettings): Promise<RagRunResponse> {
  return requestJson<RagRunResponse>("/rag-runs/query", {
    method: "POST",
    body: JSON.stringify({
      query,
      top_k: settings.topK,
      min_score: settings.minScore,
      retrieval_mode: settings.retrievalMode
    })
  });
}

export async function createRagWriteRun(
  files: File[],
  mode: "upload" | "rebuild"
): Promise<RagRunResponse> {
  const formData = new FormData();
  files.forEach((file) => formData.append("files", file));
  return uploadForm<RagRunResponse>(
    mode === "rebuild" ? "/rag-runs/rebuild" : "/rag-runs/upload",
    formData
  );
}

export async function loadRagRun(runId: string): Promise<RagRunResponse> {
  return requestJson<RagRunResponse>(`/rag-runs/${encodeURIComponent(runId)}`);
}

export async function loadKnowledgeDocuments(): Promise<KnowledgeDocumentListResponse> {
  return requestJson<KnowledgeDocumentListResponse>("/knowledge-base/documents");
}

export async function deleteKnowledgeDocument(documentId: string): Promise<{
  deleted_document_id: string;
  documents: number;
  chunks: number;
  index_version: number;
}> {
  return requestJson(`/knowledge-base/documents/${encodeURIComponent(documentId)}`, {
    method: "DELETE"
  });
}

// ── G14 temporary session attachments ────────────────────────────────

export type SessionAttachmentStageEntry = {
  stage: string;
  status: string;
  at?: string;
  detail?: string;
  chunks?: number;
  vector_status?: string;
  retrievable?: boolean;
  error?: string;
};

export type SessionAttachmentInfo = {
  id: string;
  thread_id: string;
  filename: string;
  content_hash: string;
  mime_type: string;
  size_bytes: number;
  status: "parsing" | "chunking" | "indexing" | "ready" | "failed";
  stage_error: string;
  stage_history: SessionAttachmentStageEntry[];
  retry_count: number;
  promoted_rag_run_id: string;
  external_calls: Array<Record<string, unknown>>;
  created_at: string;
  updated_at: string;
};

export type SessionAttachmentListResponse = {
  attachments: SessionAttachmentInfo[];
  max_files_per_thread: number;
  total_bytes: number;
};

export async function listSessionAttachments(
  threadId: string
): Promise<SessionAttachmentListResponse> {
  return requestJson<SessionAttachmentListResponse>(
    `/sessions/${encodeURIComponent(threadId)}/attachments`
  );
}

export async function uploadSessionAttachment(
  threadId: string,
  file: File
): Promise<SessionAttachmentInfo> {
  const formData = new FormData();
  formData.append("file", file);
  return uploadForm<SessionAttachmentInfo>(
    `/sessions/${encodeURIComponent(threadId)}/attachments`,
    formData
  );
}

export async function deleteSessionAttachment(attachmentId: string): Promise<void> {
  await requestJson(`/attachments/${encodeURIComponent(attachmentId)}`, {
    method: "DELETE"
  });
}

export async function retrySessionAttachment(
  attachmentId: string
): Promise<SessionAttachmentInfo> {
  return requestJson<SessionAttachmentInfo>(
    `/attachments/${encodeURIComponent(attachmentId)}/retry`,
    { method: "POST" }
  );
}

export async function promoteSessionAttachment(attachmentId: string): Promise<{
  status: string;
  attachment_id: string;
  promoted_rag_run_id?: string;
  long_term_document_id?: string;
}> {
  return requestJson(
    `/attachments/${encodeURIComponent(attachmentId)}/promote`,
    { method: "POST" }
  );
}

export async function sendChat(
  userInput: string,
  history: ChatMessage[],
  options: ChatRequestOptions
): Promise<ChatResponse> {
  const payload = buildChatPayload(userInput, history, options);
  return requestJson<ChatResponse>("/chat", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

// G16 decision 11: revoke the per-session memory grant.
export async function revokeSessionMemoryConsent(sessionId: string): Promise<void> {
  await requestJson(
    `/sessions/${encodeURIComponent(sessionId)}/memory-consent`,
    { method: "DELETE" }
  );
}

export async function cancelChatResearchRuns(turnId: string): Promise<WebLookupRunResponse[]> {  const response = await requestJson<{ runs: WebLookupRunResponse[] }>(
    `/research-runs/owners/turns/${encodeURIComponent(turnId)}/cancel`,
    { method: "POST" }
  );
  return response.runs;
}

/**
 * G18 decision 12: inject mid-run steering into an active deep-research run.
 * Returns the refreshed run; the caller keeps polling separately.
 */
export async function steerResearchRun(
  runId: string,
  content: string,
  requestOptions: { signal?: AbortSignal; requestId?: string; attachmentIds?: string[]; operationId?: string } = {}
): Promise<WebLookupRunResponse> {
  return requestJson<WebLookupRunResponse>(
    `/research-runs/${encodeURIComponent(runId)}/steer`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, operation_id: requestOptions.operationId, request_id: requestOptions.requestId, attachment_ids: requestOptions.attachmentIds ?? [] }),
      signal: requestOptions.signal
    }
  );
}

export async function queueResearchFollowup(runId: string, content: string, requestId: string, attachmentIds: string[] = [], operationId?: string): Promise<WebLookupRunResponse> {
  return requestJson<WebLookupRunResponse>(`/research-runs/${encodeURIComponent(runId)}/queue`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, request_id: requestId, attachment_ids: attachmentIds, operation_id: operationId }),
  });
}

export async function loadResearchQueue(threadId: string): Promise<{ messages: Array<{ run_id: string; id: string; content: string; status: "pending"; attachment_refs?: Array<{ attachment_id: string }> }>; progress?: Array<ChatResearchProgress & { turn_id: string }> }> {
  return requestJson(`/sessions/${encodeURIComponent(threadId)}/research-queue`);
}

export async function completeResearchFollowup(runId: string, requestId: string, turnId: string): Promise<WebLookupRunResponse> {
  const path = `/research-runs/${encodeURIComponent(runId)}`;
  const receipt = `${path}/queue/${encodeURIComponent(requestId)}/complete`;
  let lastFailure: unknown;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      return await requestJson<WebLookupRunResponse>(receipt, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ turn_id: turnId }),
      });
    } catch (error) {
      if (!(error instanceof TypeError || (error instanceof Error && /^5\d\d\b/.test(error.message)))) throw error;
      lastFailure = error;
    }
  }
  // A saved answer can outlive both lost receipts. Check once without another write.
  const run = await requestJson<WebLookupRunResponse>(path, { cache: "no-store" });
  const queue = run.research_context?.conversation_queue;
  if (run.id === runId && Array.isArray(queue) && queue.some(item =>
    item?.id === requestId && item.status === "completed" && item.turn_id === turnId
  )) return run;
  throw lastFailure;
}

export type ChatTurnCancelOutcome =
  | "accepted"
  | "already_completed"
  | "already_terminal"
  | "not_found"
  | "operation_mismatch";

export type ChatTurnCancelResponse = {
  turn_id: string;
  outcome: ChatTurnCancelOutcome;
  status?: string | null;
  cancel_requested_at?: string | null;
};

export type ChatTurnStatusResponse = {
  turn_id: string;
  completed_retry_turn_id?: string | null;
  status: string;
  operation_id?: string | null;
  cancel_requested_at?: string | null;
  cancel_stage?: string | null;
  cancel_reason?: string | null;
  assistant_message?: string;
};

export async function cancelChatTurn(
  turnId: string,
  expectedOperationId: string,
  reason = "user_cancelled"
): Promise<ChatTurnCancelResponse> {
  return requestJson<ChatTurnCancelResponse>(
    `/chat/turns/${encodeURIComponent(turnId)}/cancel`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        expected_operation_id: expectedOperationId,
        reason
      })
    }
  );
}

export async function getChatTurnStatus(turnId: string): Promise<ChatTurnStatusResponse> {
  return requestJson<ChatTurnStatusResponse>(
    `/chat/turns/${encodeURIComponent(turnId)}/status`,
    { method: "GET" }
  );
}

export async function sendChatStream(
  userInput: string,
  history: ChatMessage[],
  options: ChatRequestOptions,
  handlers: ChatStreamHandlers = {},
  requestOptions: { signal?: AbortSignal } = {}
): Promise<ChatResponse> {
  const payload = buildChatPayload(userInput, history, options);
  if (userInput.trimStart().startsWith("请深度研究：") && options.turnId) {
    payload.finish_on_disconnect = true;
  }
  const response = await fetch(`${API_BASE_URL}/chat/stream`, {
    method: "POST",
    signal: requestOptions.signal,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders()
    },
    body: JSON.stringify(payload)
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }
  if (!response.body) {
    return requestJson<ChatResponse>("/chat", {
      method: "POST",
      signal: requestOptions.signal,
      body: JSON.stringify(payload)
    });
  }

  const reader = response.body.getReader();
  let reply = "";
  let sessionId = options.sessionId ?? "";
  let turnId = options.turnId ?? "";
  let route: Record<string, unknown> = {};
  let rag: ChatResponse["rag"] | null = null;
  let terminalReceived = false;

  const handleMessage = (message: SseMessage) => {
    if (message.event === "session") {
      if (typeof message.data.session_id === "string") {
        sessionId = message.data.session_id;
      }
      if (typeof message.data.turn_id === "string") {
        turnId = message.data.turn_id;
      }
      if (sessionId) {
        handlers.onSession?.(sessionId, {
          turnId: turnId || undefined,
          operationId:
            typeof message.data.operation_id === "string"
              ? message.data.operation_id
              : undefined
        });
      }
      return;
    }
    if (message.event === "route") {
      route = message.data.route && typeof message.data.route === "object" ? (message.data.route as Record<string, unknown>) : message.data;
      handlers.onRoute?.(route);
      return;
    }
    if (message.event === "rag") {
      rag = (message.data.rag && typeof message.data.rag === "object" ? message.data.rag : message.data) as ChatResponse["rag"];
      handlers.onRag?.(rag);
      return;
    }
    if (message.event === "research") {
      handlers.onResearch?.(message.data as ChatResearchProgress);
      return;
    }
    if (message.event === "computation") {
      handlers.onComputation?.(message.data as ComputationPayload);
      return;
    }
    if (message.event === "reasoning") {
      const text = typeof message.data.text === "string" ? message.data.text : "";
      if (text) handlers.onReasoning?.(text);
      return;
    }
    if (message.event === "token") {
      const text = typeof message.data.text === "string" ? message.data.text : "";
      reply += text;
      handlers.onToken?.(text);
      return;
    }
    if (message.event === "usage") {
      const usage = message.data.usage && typeof message.data.usage === "object" ? (message.data.usage as Record<string, unknown>) : message.data;
      handlers.onUsage?.(usage);
      return;
    }
    if (message.event === "done") {
      terminalReceived = true;
      // This is the text persisted by the server's publication gate. Streamed
      // tokens may be a draft, or absent entirely for a buffered answer.
      if (typeof message.data.reply === "string") {
        reply = message.data.reply;
      }
      if (message.data.generation && typeof message.data.generation === "object") {
        route = { ...route, generation: message.data.generation };
      }
      if (typeof message.data.session_id === "string") {
        sessionId = message.data.session_id;
      }
      if (typeof message.data.turn_id === "string") {
        turnId = message.data.turn_id;
      }
      handlers.onDone?.(message.data);
      return;
    }
    if (message.event === "cancelled") {
      terminalReceived = true;
      // Cancellation's partial is the durable server truth, even if the client
      // never received the final token chunk before the stop was accepted.
      if (typeof message.data.partial === "string") {
        reply = message.data.partial;
      }
      route = { ...route, generation: { status: "cancelled", finish_reason: "unknown" } };
      handlers.onCancelled?.(message.data);
      return;
    }
    if (message.event === "error") {
      handlers.onError?.(message.data);
      const detail = typeof message.data.message === "string" ? message.data.message : "聊天流式请求失败";
      throw new Error(detail);
    }
  };

  await consumeSse(() => reader.read().catch(error => {
      if (requestOptions.signal?.aborted) throw error;
      const message = "连接在回答完成前中断，已保留收到的内容。";
      handlers.onError?.({ message, generation: { status: "connection_error", finish_reason: "unknown" } });
      throw new Error(message);
    }), handleMessage);

  if (!terminalReceived) {
    const message = "连接在回答完成前中断，已保留收到的内容。";
    handlers.onError?.({ message, generation: { status: "connection_error", finish_reason: "unknown" } });
    throw new Error(message);
  }

  return {
    reply,
    session_id: sessionId,
    turn_id: turnId || null,
    route,
    rag: rag ?? {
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
      rewritten_query: ""
    }
  };
}

export type LocalKnowledgeInvocation = {
  query: string;
  retrievalMode: RagSettings["retrievalMode"];
  topK: number;
  minScore: number;
};

export async function createToolRun(
  invocation: LocalKnowledgeInvocation,
  requestOptions: { signal?: AbortSignal } = {}
): Promise<ToolRunResponse> {
  return requestJson<ToolRunResponse>("/tool-runs", {
    method: "POST",
    signal: requestOptions.signal,
    body: JSON.stringify({
      tool_name: "retrieve_local_knowledge",
      args: {
        query: invocation.query,
        retrieval_mode: invocation.retrievalMode,
        top_k: invocation.topK,
        min_score: invocation.minScore
      }
    })
  });
}

export async function callToolRun(
  runId: string,
  requestOptions: { signal?: AbortSignal } = {}
): Promise<ToolRunResponse> {
  return requestJson<ToolRunResponse>(`/tool-runs/${encodeURIComponent(runId)}/call`, {
    method: "POST",
    signal: requestOptions.signal
  });
}

export async function getToolRun(runId: string): Promise<ToolRunResponse> {
  return requestJson<ToolRunResponse>(`/tool-runs/${encodeURIComponent(runId)}`);
}

export async function loadWorkflowRun(runId: string): Promise<WorkflowRunDetail> {
  const response = await requestJson<{ run: WorkflowRunDetail }>(`/workflows/runs/${encodeURIComponent(runId)}`);
  return response.run;
}

export async function commitTurn(sessionId: string, payload: {
  userInput: string;
  agentReply: string;
  role?: string;
  mode?: string;
  model?: string;
  memoryEnabled?: boolean;
  routeInfo?: Record<string, unknown>;
  ragInfo?: Record<string, unknown>;
  conversationInstruction?: string;
  turnId?: string;
  operationId: string;
}): Promise<{ session_id: string; committed: boolean; message: string }> {
  return requestJson<{ session_id: string; committed: boolean; message: string }>(`/sessions/${sessionId}/commit-turn`, {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      user_input: payload.userInput,
      agent_reply: payload.agentReply,
      role: payload.role ?? "auto",
      mode: payload.mode ?? "auto",
      model: payload.model ?? "auto",
      memory_enabled: payload.memoryEnabled ?? false,
      route_info: payload.routeInfo ?? {},
      rag_info: payload.ragInfo ?? {},
      conversation_instruction: payload.conversationInstruction ?? "",
      turn_id: payload.turnId ?? null,
      operation_id: payload.operationId
    })
  });
}

export type PersonalNote = { topic: string; text: string };
export type PersonalNotes = { association_enabled: boolean; preview_only: boolean; writable: boolean; revision: string; notes: PersonalNote[] };

export function personalNotes(change?: {
  revision: string; original: string | null; replacement: PersonalNote | null;
}) {
  return requestJson<PersonalNotes>("/memory/personal", {
    cache: "no-store",
    ...(change && {method: "PATCH", body: JSON.stringify(change)}),
  });
}

export async function hasMemoryInScope(scope: string) {
  const result = await requestJson<{available: boolean}>(
    "/memory/availability?context_mode=" + encodeURIComponent(scope), {cache:"no-store"});
  return result.available === true;
}

export function completeDraft(session: string, turn: string, draft: string, slot: number, signal: AbortSignal) {
  return requestJson<{suffix: string; available: boolean; candidates?: string[]}>(
    `/chat/turns/${encodeURIComponent(turn)}/draft-completions`,
    {method: "POST", signal, cache: "no-store",
      body: JSON.stringify({session_id: session, draft, request_id: slot, consent: true,
        ...(draft === "" ? {zero_prefix:true} : {})})},
  );
}
