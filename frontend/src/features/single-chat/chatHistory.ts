import type { ChatMessage, WorkspaceState } from "../../types";

type RestoredTurn = {
  status: string;
  assistant_message?: string;
};

const FAILED_RECOVERY_PLACEHOLDER = " ";

export const SESSION_STORAGE_KEY = "study-agent-react-session";

export const seedMessages: ChatMessage[] = [
  {
    role: "assistant",
    avatarRole: "nahida",
    transient: true,
    content:
      "本地学习工作台已就绪。你可以直接提问、上传资料，或继续历史会话；回答下方可展开证据轨迹，当前学习目标和阶段位于对话区顶部。"
  }
];

export const POLLUTED_HISTORY_PREFIXES = ["[群聊]", "[联网检索]", "[联网搜索]", "[继续生成指令]"];

export function sanitizeSingleChatMessages(savedMessages: ChatMessage[] | undefined): ChatMessage[] {
  if (!savedMessages?.length) {
    return seedMessages;
  }
  const cleaned: ChatMessage[] = [];
  let skipNextAssistant = false;
  for (const message of savedMessages) {
    const isPollutedUserMessage =
      message.role === "user" && POLLUTED_HISTORY_PREFIXES.some((prefix) => message.content.trim().startsWith(prefix));
    if (isPollutedUserMessage) {
      skipNextAssistant = true;
      continue;
    }
    if (skipNextAssistant && message.role === "assistant") {
      skipNextAssistant = false;
      continue;
    }
    skipNextAssistant = false;
    cleaned.push(markTransientWelcome(message));
  }
  return cleaned.length ? cleaned : seedMessages;
}

export function toChatHistoryPayload(messages: ChatMessage[]): ChatMessage[] {
  return messages.filter((message) => message.role !== "system" && !message.transient);
}

function markTransientWelcome(message: ChatMessage): ChatMessage {
  if (
    message.role === "assistant" &&
    message.content === seedMessages[0].content &&
    (message.avatarRole === "nahida" || !message.avatarRole)
  ) {
    return { ...message, avatarRole: "nahida", transient: true };
  }
  return message;
}

const WORKSPACE_STATE_DEFAULTS: WorkspaceState = {
  singleChatMessages: seedMessages,
  chatSettings: { selectedRole: "auto", selectedMode: "auto", selectedModel: "flash", relationshipMode: "standard", contextMode: "light" },
  ragSettings: { retrievalMode: "hybrid", topK: 5, minScore: 0.01, chatTopK: 3 },
  ragEnabled: true,
  keepCurrentRole: false,
  conversationInstruction: "",
};

type LegacyWorkspaceState = Partial<WorkspaceState> & {
  sessionId?: string;
  newsRunId?: string;
};

export function buildWorkspaceState(partial: LegacyWorkspaceState): WorkspaceState {
  const { sessionId, newsRunId: _retiredNewsRunId, ...rest } = partial;
  return {
    ...WORKSPACE_STATE_DEFAULTS,
    ...rest,
    singleChatSessionId: partial.singleChatSessionId ?? sessionId,
  };
}

export function serializeWorkspaceState(state: WorkspaceState): string {
  return JSON.stringify(state);
}

export function deserializeWorkspaceState(raw: string | null): WorkspaceState | null {
  if (!raw) return null;
  try {
    return buildWorkspaceState(JSON.parse(raw));
  } catch {
    return null;
  }
}

export function buildContinuationHistory(
  messages: ChatMessage[],
  recovery: { question: string; reply: string }
): ChatMessage[] {
  return messages.map((message, index) => {
    const previousMessage = messages[index - 1];
    const nextMessage = messages[index + 1];
    if (!message.transient) {
      return message;
    }
    if (
      message.role === "assistant" &&
      previousMessage?.role === "user" &&
      previousMessage.content === recovery.question
    ) {
      const { transient: _transient, ...rest } = message;
      return { ...rest, content: recovery.reply };
    }
    if (
      message.role === "user" &&
      message.content === recovery.question &&
      nextMessage?.role === "assistant" &&
      nextMessage.transient
    ) {
      const { transient: _transient, ...rest } = message;
      return rest;
    }
    return message;
  });
}

export function hasPartialRecoveryReply(reply: string | null | undefined): boolean {
  return Boolean(reply?.trim());
}

export function tailInterruptedTurn<T extends RestoredTurn>(turns: T[] | undefined): T | undefined {
  const latest = turns?.length ? turns[turns.length - 1] : undefined;
  if (latest?.status === "interrupted") return latest;
  // G12: a cancelled turn produced no visible output, so recovery is a fresh
  // retry (new operation + full retrieval), never a continuation.
  if (latest?.status === "cancelled") {
    return { ...latest, assistant_message: "" } as T;
  }
  if (latest?.status !== "failed") return undefined;

  const assistantMessage = hasPartialRecoveryReply(latest.assistant_message)
    ? latest.assistant_message
    : FAILED_RECOVERY_PLACEHOLDER;
  return { ...latest, assistant_message: assistantMessage } as T;
}

export function buildRetryHistory(
  messages: ChatMessage[],
  recovery: { question: string; turnId?: string | null }
): ChatMessage[] {
  return messages.filter((message, index, allMessages) => {
    if (recovery.turnId && message.turnId) {
      return message.turnId !== recovery.turnId;
    }
    const nextMessage = allMessages[index + 1];
    const previousMessage = allMessages[index - 1];
    const isInterruptedUser =
      message.role === "user" &&
      message.transient &&
      message.content === recovery.question &&
      nextMessage?.role === "assistant" &&
      nextMessage.transient;
    const isInterruptedAssistant =
      message.role === "assistant" &&
      message.transient &&
      previousMessage?.role === "user" &&
      previousMessage.content === recovery.question;
    return !isInterruptedUser && !isInterruptedAssistant;
  });
}
