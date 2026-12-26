// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
// jsdom does not implement Element.scrollIntoView; ChatPanel calls it on a ref.
if (typeof Element !== "undefined" && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView() {};
}
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChatMessage, ChatResponse, ChatResearchProgress, ChatResearchReply } from "../../types";
import { clearRepairTarget, consumePendingRepairTarget, setPendingRepairTarget } from "../answer-ui/repairTarget";
import { WorkspaceActions } from "./WorkspaceActions";
import { ChatPanel, searchMessage } from "./ChatPanel";

afterEach(() => {
  cleanup();
  clearRepairTarget();
});

type RenderOptions = {
  input?: string;
  sessionId?: string;
  selectedRole?: string;
  allowOpenerContext?: boolean;
  attachmentSelection?: string[];
  onSelectRole?: ReturnType<typeof vi.fn>;
  isSending?: boolean;
  canSteer?: boolean;
  canQueue?: boolean;
  onQueue?: ReturnType<typeof vi.fn>;
  messages?: ChatMessage[];
  researchProgress?: ChatResearchProgress;
  taskIntent?: string;
  closureEligibility?: string;
  onOpenDrawer?: ReturnType<typeof vi.fn>;
  onSubmit?: ReturnType<typeof vi.fn>;
  onRetry?: ReturnType<typeof vi.fn>;
  showModelReasoning?: boolean;
  onAbandonInterruptedReply?: ReturnType<typeof vi.fn>;
  streamRecovery?: {
    question: string;
    reply: string;
    reason: string;
    sessionId?: string;
    turnId?: string | null;
  } | null;
  researchReplies?: ChatResearchReply[];
  answerTurnId?: string | null;
  setInput?: ReturnType<typeof vi.fn>;
};

function panelElement(options: RenderOptions = {}) {
  return (
    <ChatPanel
      messages={options.messages ?? []}
      sessionId={options.sessionId ?? "session-secret-raw-id"}
      sessionNavigation={null}
      input={options.input ?? ""}
      setInput={options.setInput ?? vi.fn()}
      selectedRole={options.selectedRole}
      allowOpenerContext={options.allowOpenerContext}
      attachmentSelection={options.attachmentSelection}
      onSelectRole={options.onSelectRole}
      isSending={options.isSending ?? false}
      showModelReasoning={options.showModelReasoning}
      canSteer={options.canSteer}
      canQueue={options.canQueue}
      onQueue={options.onQueue}
      researchProgress={options.researchProgress}
      researchReplies={options.researchReplies}
      answerTurnId={options.answerTurnId}
      onSubmit={options.onSubmit ?? vi.fn()}
      onStop={vi.fn()}
      streamRecovery={options.streamRecovery ?? null}
      onContinueInterruptedReply={vi.fn()}
      onRetry={options.onRetry ?? vi.fn()}
      onAbandonInterruptedReply={options.onAbandonInterruptedReply ?? vi.fn()}
      onCopyInterruptedReply={vi.fn()}
      onUploadClick={vi.fn()}
      onQuickPrompt={vi.fn()}
      onStartNewTopic={vi.fn()}
      lastChat={{
        reply: "",
        session_id: "session-secret-raw-id",
        route: {
          task_contract: {
            task_intent: options.taskIntent ?? "research",
            source_policy: "web_only",
            closure_eligibility: options.closureEligibility ?? "research_summary",
            learning_state_enabled: options.taskIntent === "learn",
            explicit_override: true,
          },
        },
        rag: {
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
        },
      } as ChatResponse}
      ragEnabled
      memoryStatus={null}
      onOpenDrawer={options.onOpenDrawer ?? vi.fn()}
      onEndSession={vi.fn()}
      researchRun={null}
      isResearchBusy={false}
      canRetryResearch={false}
      canResumeResearch={false}
      useResearchInChat={false}
      onRetryResearch={vi.fn()}
      onResumeResearch={vi.fn()}
    />
  );
}

function renderPanel(options: RenderOptions = {}) {
  return render(panelElement(options));
}

function findByRoleAndText(container: HTMLElement, role: string, text: string) {
  return Array.from(container.querySelectorAll(`[role="${role}"]`)).find((el) =>
    (el.textContent ?? "").includes(text),
  );
}

it("shows a collapsed OpenCode-style reasoning disclosure only when enabled", () => {
  const messages: ChatMessage[] = [
    {
      role: "assistant",
      content: "最终回答",
      reasoning: "先核对条件，再作答。",
      reasoningMs: 2000,
      turnStatus: "completed",
    },
  ];
  const hidden = renderPanel({ messages });
  expect(hidden.container.querySelector(".model-reasoning")).toBeNull();
  hidden.unmount();

  const shown = renderPanel({ messages, showModelReasoning: true });
  const block = shown.container.querySelector("details.model-reasoning");
  expect(block).toBeInTheDocument();
  expect(block).not.toHaveAttribute("open");
  expect(block?.querySelector("summary")?.textContent).toContain("思考 2 秒");
  expect(block?.querySelector(".reasoning-chevron")).toBeInTheDocument();
  expect(block?.textContent).toContain("先核对条件，再作答。");
  shown.unmount();

  const streaming = renderPanel({
    messages: [{ role: "assistant", content: "", reasoning: "正在想", turnStatus: "streaming" }],
    showModelReasoning: true,
    isSending: true,
  });
  const streamingBlock = streaming.container.querySelector("details.model-reasoning");
  expect(streamingBlock).not.toHaveAttribute("open");
  expect(streamingBlock?.querySelector("summary")?.textContent).toContain("思考中…");
});

it("keeps the fish research expression on the pending reply across supplements and restores the final face", () => {
  const messages: ChatMessage[] = [
    { role: "assistant", avatarRole: "dafeiyu", content: "终于跑通了！", turnStatus: "completed" },
    { role: "assistant", avatarRole: "nahida", content: "搞定了！" },
    { role: "assistant", avatarRole: "auto", content: "", turnStatus: "streaming" },
    { role: "user", content: "也看看旧版本" },
  ];
  const { container, rerender } = renderPanel({
    selectedRole: "dafeiyu", messages, isSending: true,
    researchProgress: { run_id: "r", status: "running", stage: "reading", provider_status: "ok", error: "",
      stop_reason: "", query_attempt_count: 1, selected_source_count: 2, version: 2 },
  });
  const faces = () => Array.from(container.querySelectorAll(".message .fish-face"), el => el.getAttribute("data-mood"));
  expect(faces()).toEqual(["proud", "studying"]);
  rerender(panelElement({ selectedRole: "nahida", messages: [...messages.slice(0, 2),
    { role: "assistant", avatarRole: "dafeiyu", turnStatus: "completed", content: "有个细节很有意思，旧版也有这个按钮。" }] }));
  expect(faces()).toEqual(["proud", "discovery"]);
  rerender(panelElement({ messages: [
    { role: "user", content: "帮我写一句回复", turnId: "one" },
    { role: "assistant", avatarRole: "dafeiyu", content: "我看岔了。", turnId: "one" },
    { role: "user", content: "说中了，真是旧地图的灯。", turnId: "two" },
    { role: "assistant", avatarRole: "dafeiyu", content: "灯是你关的。嘿，这回算我猜中了。", turnId: "two" },
  ] }));
  expect(faces()).toEqual(["proud"]);
});

describe("direct replies to a welcome line", () => {
  const replying = { selectedRole: "dafeiyu", allowOpenerContext: true, input: "哈哈哈我就是" };
  it("lets the user opt out for the draft without altering their words", () => {
    const submit = vi.fn();
    const { container } = renderPanel({ ...replying, onSubmit: submit });
    fireEvent.click(screen.getByRole("button", { name: "移除开场白" }));
    expect(screen.getByLabelText("输入学习问题")).toHaveFocus();
    fireEvent.submit(container.querySelector("form")!);
    expect(submit).toHaveBeenCalledWith(expect.anything(), replying.input);
  });
  it("never retargets a draft when the visible topic changes", () => {
    const {rerender} = renderPanel(replying);
    expect(screen.getByText("回复大肥鱼 · 速通玩家")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "换个话题" }));
    expect(screen.queryByText(/回复大肥鱼/)).toBeNull();
    rerender(panelElement({ ...replying, input: "" }));
    rerender(panelElement(replying));
    expect(screen.getByText("回复大肥鱼 · 恐怖片里的静音")).toBeVisible();
  });
  it.each([{allowOpenerContext:false}, {attachmentSelection:["one"]}, {selectedRole:"nahida"},
    {input:"帮我写一行 Java"}, {messages:[{role:"user" as const,content:"旧消息"}]}])(
    "does not send the opener in an unrelated context %o", overrides => {
      const submit = vi.fn();
      const options = {...replying, ...overrides, onSubmit:submit};
      const {container} = renderPanel(options);
      expect(screen.queryByText(/回复大肥鱼/)).toBeNull();
      fireEvent.submit(container.querySelector("form")!);
      expect(submit).toHaveBeenCalledWith(expect.anything(), options.input);
    });
});

describe("continuous conversation input", () => {
  it("accepts an in-flight supplement while keeping stop independently available", () => {
    const submit = vi.fn();
    renderPanel({ isSending: true, canSteer: true, input: "add another comparison", onSubmit: submit });
    fireEvent.click(screen.getByRole("button", { name: "追加要求", exact: true }));
    expect(submit).toHaveBeenCalledWith(expect.anything(), "add another comparison");
    expect(screen.getByRole("button", { name: "停止", exact: true })).toBeEnabled();
  });

  it("defaults to queueing when the run does not consume steering", () => {
    const queue = vi.fn();
    renderPanel({
      isSending: true,
      canSteer: false,
      canQueue: true,
      input: "next question",
      onSubmit: vi.fn(),
      onQueue: queue,
    });
    // No disabled steer mode is shown: the only available action is the queue.
    expect(
      (screen.getByRole("combobox", { name: "追加方式" }) as HTMLSelectElement).value,
    ).toBe("queue");
    fireEvent.click(screen.getByRole("button", { name: "加入下一轮", exact: true }));
    expect(queue).toHaveBeenCalledWith("next question");
  });

  it("queues without steering or stopping the current research", () => {
    const submit = vi.fn();
    const queue = vi.fn();
    renderPanel({ isSending: true, canSteer: true, canQueue: true, input: "next question", onSubmit: submit, onQueue: queue });
    fireEvent.change(screen.getByRole("combobox", { name: "追加方式" }), { target: { value: "queue" } });
    fireEvent.click(screen.getByRole("button", { name: "加入下一轮", exact: true }));
    expect(queue).toHaveBeenCalledWith("next question");
    expect(submit).not.toHaveBeenCalled();
  });

  it("keeps the composer editable and blocks IME candidate confirmation", () => {
    const submit = vi.fn();
    renderPanel({ isSending: true, canSteer: true, input: "中文候选", onSubmit: submit });
    const input = screen.getByRole("textbox", { name: "输入学习问题" });
    expect(input).toBeEnabled();
    fireEvent.keyDown(input, { key: "Enter", keyCode: 229 });
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(submit).not.toHaveBeenCalled();
  });

  it("keeps streaming progress on the assistant after a user supplement is appended", () => {
    renderPanel({ isSending: true, canSteer: true, messages: [
      { role: "assistant", content: "partial answer" },
      { role: "user", content: "supplement", transient: true, researchSteering: { runId: "r", id: "s", status: "pending" } },
    ] });
    expect(screen.getByText("回答正在补充，可以先阅读")).toBeVisible();
    expect(screen.getByText("已纳入研究计划 · 等待相关搜索")).toBeVisible();
  });

  it("offers a multimodal attachment input in the composer", () => {
    renderPanel({ sessionId: "session-1" });
    expect(screen.getByRole("button", { name: "添加附件" })).toBeInTheDocument();
  });

  it("labels a queued task as saved-pending-send, never as auto-executing", () => {
    const { container } = renderPanel({ messages: [
      { role: "user", content: "回答完再解释得简单一点", researchQueued: { runId: "r", id: "q1", status: "pending" } },
    ] });
    expect(screen.getByText("下一轮任务")).toBeVisible();
    expect(screen.getByText("已保存，待发送")).toBeVisible();
    expect(container.textContent).not.toContain("条待执行");
  });

  it("renders a bound computation result inside the conversation", () => {
    renderPanel({ messages: [{
      role: "assistant", content: "结果如下",
      computation: {
        schema_version: "1", run_id: "r", tool_run_id: "t", status: "succeeded", input_revision: 1,
        source_refs: ["s1"], engine: "deterministic", result: { columns: ["方案", "耗时"], rows: [["A", 1]], unit: "s" },
      },
    }] });
    expect(screen.getByRole("figure", { name: "计算结果" })).toBeVisible();
  });

  it("shows what a supplement actually changed instead of leaving it blank", () => {
    renderPanel({ isSending: true, messages: [
      { role: "assistant", content: "partial answer" },
      { role: "user", content: "再考虑 Agent 自动编辑", transient: true, researchSteering: {
        runId: "r", id: "s", status: "executing",
        effects: {
          questions: [{ text: "再考虑 Agent 自动编辑", created: true }],
          sources: [{ title: "自动化接口文档", url: "https://example.org/automation" }],
        },
      } },
    ] });
    expect(screen.getByText("正在按补充要求执行研究")).toBeVisible();
    expect(screen.getByText("新增核查：再考虑 Agent 自动编辑")).toBeVisible();
    expect(screen.getByText("关联已读材料（尚非结论）：")).toBeVisible();
    expect(screen.getByRole("link", { name: "自动化接口文档" })).toHaveAttribute("href", "https://example.org/automation");
  });

  it("never calls a pre-existing check new, and never links an unvalidated url", () => {
    const { container } = renderPanel({ isSending: true, messages: [
      { role: "user", content: "再考虑 Agent 自动编辑", transient: true, researchSteering: {
        runId: "r", id: "s", status: "applied",
        effects: {
          questions: [{ text: "compare；新增研究目标：再考虑 Agent 自动编辑", created: false }],
          sources: [{ title: "可疑来源", url: "javascript:alert(1)" }],
        },
      } },
    ] });
    expect(screen.getByText("本次补充涉及的核查：compare；新增研究目标：再考虑 Agent 自动编辑")).toBeVisible();
    expect(screen.queryByText("新增核查：compare；新增研究目标：再考虑 Agent 自动编辑")).toBeNull();
    // A url that is not a real http(s) address stays readable text, not a link.
    expect(screen.queryByRole("link", { name: "可疑来源" })).toBeNull();
    expect(container.textContent).toContain("可疑来源");
  });

  it("keeps a supplement that changed nothing to one receipt line", () => {
    const { container } = renderPanel({ isSending: true, messages: [
      { role: "user", content: "再考虑 Agent 自动编辑", transient: true,
        researchSteering: { runId: "r", id: "s", status: "pending" } },
    ] });
    expect(screen.getByText("已纳入研究计划 · 等待相关搜索")).toBeVisible();
    expect(container.querySelectorAll(".research-steering-effect")).toHaveLength(0);
  });

  it("renders a supplement reply as its own provisional block, never as the answer", () => {
    const { container } = renderPanel({
      isSending: true,
      messages: [
        { role: "assistant", content: "partial answer" },
        { role: "user", content: "再考虑 Agent 自动编辑", transient: true,
          researchSteering: { runId: "run1", id: "s1", status: "executing" } },
      ],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:steer:s1", scope: "steering",
        steering_id: "s1", turn_id: "t1", lifecycle: "open", stage: "analysis",
        content_version: 2, stale: false, analysis_state: "ready",
        focus: "比较标准扩展到脚本控制", reason: "需要重新核对接口",
        questions: ["支持哪些批量操作"],
        text: "评估重点变化：比较标准扩展到脚本控制\\n需要重新核查的原因：需要重新核对接口",
        citations: [], updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    expect(screen.getByRole("region", { name: "阶段性回复" })).toBeVisible();
    expect(screen.getByText("初步分析")).toBeVisible();
    expect(container.textContent).toContain("比较标准扩展到脚本控制");
    // The turn answer is untouched by a provisional reply.
    expect(container.querySelector(".message-bubble")?.textContent).toContain("partial answer");
    expect(screen.queryByText("有来源，尚非结论")).toBeNull();
  });

  it("marks a sourced provisional judgment and links only validated sources", () => {
    renderPanel({
      isSending: true,
      messages: [{ role: "assistant", content: "partial answer" }],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:research", scope: "research",
        steering_id: "", turn_id: "t1", lifecycle: "open", stage: "evidence_update",
        content_version: 3, stale: false, analysis_state: "ready",
        focus: "", reason: "", questions: [],
        text: "根据已读材料，初步看两种方案都能接脚本。",
        citations: [
          { url: "https://example.org/open-tool", title: "开源工具文档", quote: "支持批量导出" },
          { url: "javascript:alert(1)", title: "可疑来源", quote: "未经验证" },
        ],
        updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    expect(screen.getByText("阶段性判断")).toBeVisible();
    expect(screen.getByText("有来源，尚非结论")).toBeVisible();
    expect(screen.getByRole("link", { name: "开源工具文档" })).toHaveAttribute("href", "https://example.org/open-tool");
    expect(screen.queryByRole("link", { name: "可疑来源" })).toBeNull();
  });

  it("shows why a judgment no longer covers the current task", () => {
    renderPanel({
      isSending: false,
      messages: [
        { role: "assistant", content: "answer" },
        { role: "user", content: "再考虑 Agent 自动编辑", transient: true,
          researchSteering: { runId: "run1", id: "s1", status: "applied" } },
      ],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:steer:s1", scope: "steering",
        steering_id: "s1", turn_id: "t1", lifecycle: "open", stage: "analysis",
        content_version: 4, stale: true, analysis_state: "ready",
        focus: "", reason: "", questions: [], text: "评估重点变化：图层控制",
        citations: [], updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    expect(screen.getByText("尚未覆盖后续新增的条件")).toBeVisible();
  });

  it("tells the reader when an accepted requirement is not in the result", () => {
    const { container } = renderPanel({
      isSending: false,
      answerTurnId: "turn1",
      messages: [{ role: "assistant", content: "final answer", turnId: "turn1", turnStatus: "completed" }],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:research", scope: "research",
        steering_id: "", turn_id: "turn1", lifecycle: "closed",
        lifecycle_closed_by: "run_terminal", closed_run_status: "partial",
        stage: "acknowledgement", content_version: 2, stale: false,
        analysis_state: "not_generated", result_state: "not_included",
        focus: "", reason: "", questions: [],
        text: "已收到补充：再补充一下导出格式的限制",
        citations: [], updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    const block = container.querySelector("[data-reply-id='run1:research']");
    expect(block?.textContent).toContain("未包含此要求");
    expect(block?.textContent).toContain("排队下一轮");
  });

  it("binds a research-level reply to its own turn, not to the last message", () => {
    const { container } = renderPanel({
      isSending: false,
      messages: [
        { role: "assistant", content: "first answer", turnId: "turn1", turnStatus: "completed" },
        { role: "assistant", content: "second answer", turnId: "turn2", turnStatus: "completed" },
      ],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:research", scope: "research",
        steering_id: "", turn_id: "turn1", lifecycle: "open", stage: "evidence_update",
        content_version: 3, stale: false, analysis_state: "pending",
        focus: "", reason: "", questions: [],
        text: "根据已读材料，初步看可行。",
        citations: [], updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    const block = container.querySelector("[data-reply-id='run1:research']");
    expect(block).not.toBeNull();
    // .message is the turn container; the reply block is itself an <article>.
    const owner = block?.closest(".message")?.textContent ?? "";
    expect(owner).toContain("first answer");
    expect(owner).not.toContain("second answer");
  });

  it("still shows a research-level reply when its turn has no message yet", () => {
    const { container } = renderPanel({
      isSending: true,
      messages: [{ role: "assistant", content: "", turnId: "turn2" }],
      researchReplies: [{
        schema: "steering-reply-v1", reply_id: "run1:research", scope: "research",
        steering_id: "", turn_id: "turn9", lifecycle: "open", stage: "evidence_update",
        content_version: 3, stale: false, analysis_state: "pending",
        focus: "", reason: "", questions: [],
        text: "根据已读材料，初步看可行。",
        citations: [], updated_at: "2026-10-18T00:00:00+00:00",
      }],
    });
    const orphan = container.querySelector("[data-reply-id='run1:research']");
    expect(orphan).not.toBeNull();
    // No message owns this turn, so it must not be attributed to turn2.
    expect(orphan?.closest(".message")).toBeNull();
    expect(screen.getByRole("region", { name: "阶段性回复" })).toBeVisible();
  });

  it("mounts the answer-visibility probe only for the observed turn", () => {
    const { container, rerender } = render(panelElement({
      isSending: true,
      answerTurnId: "turn1",
      messages: [{ role: "assistant", content: "streaming", turnId: "turn1" }],
    }));
    // Still streaming: not an answer yet.
    expect(container.querySelector(".answer-visibility-probe")).toBeNull();
    // A previous turn's completed answer must not report into this window.
    rerender(panelElement({
      isSending: true,
      answerTurnId: "turn2",
      messages: [{ role: "assistant", content: "earlier answer", turnId: "turn1", turnStatus: "completed" }],
    }));
    expect(container.querySelector(".answer-visibility-probe")).toBeNull();
    rerender(panelElement({
      isSending: false,
      answerTurnId: "turn1",
      messages: [{ role: "assistant", content: "final answer", turnId: "turn1", turnStatus: "completed" }],
    }));
    expect(container.querySelector(".answer-visibility-probe")).not.toBeNull();
  });

  it("distinguishes a plan-applied supplement from one that is really executing", () => {
    renderPanel({ isSending: true, messages: [
      { role: "user", content: "已进入计划", transient: true, researchSteering: { runId: "r", id: "a", status: "applied" } },
      { role: "user", content: "正在执行", transient: true, researchSteering: { runId: "r", id: "b", status: "executing" } },
      { role: "user", content: "迟到", transient: true, researchSteering: { runId: "r", id: "c", status: "late" } },
    ] });
    expect(screen.getByText("已应用到后续研究")).toBeVisible();
    expect(screen.getByText("正在按补充要求执行研究")).toBeVisible();
    expect(screen.getByText("本轮未应用这条补充，请在下一轮继续")).toBeVisible();
  });
});

describe("ChatPanel learning product boundary", () => {
  it("renders a single contextual level-one heading in normal chat", () => {
    const { container } = renderPanel();
    const headings = Array.from(container.querySelectorAll("h1"));
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("对话");
  });

  it("keeps task metadata out of the header without leaking the raw session id", () => {
    const { container } = renderPanel();
    const header = container.querySelector("header.topbar");

    expect(header).not.toBeNull();
    expect(header?.textContent).not.toContain("任务");
    expect(header?.textContent).not.toContain("会话");
    expect(container.innerHTML).not.toContain("session-secret-raw-id");
  });

  it("keeps only chat and search modes and moves utilities out of the conversation", () => {
    const {container}=renderPanel();
    const toggle=container.querySelector('.composer-modes button')!;
    expect(toggle).toHaveAccessibleName("搜索");
    expect(toggle).toHaveAttribute("aria-pressed","false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed","true");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed","false");
    expect(container.querySelector("textarea")).toHaveFocus();
    expect(container.querySelector('.workspace-menu')).toBeNull();
    expect(container.textContent).not.toContain("系统学习");
    expect(container.textContent).toContain("今天想了解什么？");
  });
  it("keeps existing utility destinations in navigation",()=>{
    const open=vi.fn();
    const {container}=render(<WorkspaceActions onUploadClick={vi.fn()} onOpenDrawer={open} onEndSession={vi.fn()} isSending={false} canClose closureLabel="整理学习"/>);
    expect(container.textContent).toContain("资料与来源");
    expect(container.textContent).toContain("学习成果");
    expect(container.textContent).toContain("设置");
    expect(container.textContent).toContain("实验室");
    const lab=findByRoleAndText(container,"menuitem","实验室") as HTMLElement;
    fireEvent.click(lab);expect(open).toHaveBeenCalledWith("lab");
  });
  it("submits search through the same chat callback with an explicit natural-language request",async()=>{
    const submit=vi.fn();const {container}=renderPanel({input:"  注意力机制  ",onSubmit:submit});
    fireEvent.click(container.querySelector('.composer-modes button')!);
    await act(async()=>fireEvent.submit(container.querySelector('.composer')!));
    expect(submit).toHaveBeenCalledWith(expect.anything(),"帮我搜索：注意力机制");
    expect(searchMessage("帮我搜索：注意力机制")).toBe("帮我搜索：注意力机制");
  });
  it("passes the same literal request unchanged in chat mode",async()=>{
    const submit=vi.fn();const {container}=renderPanel({input:"帮我搜索：注意力机制",onSubmit:submit});
    await act(async()=>fireEvent.submit(container.querySelector('.composer')!));
    expect(submit).toHaveBeenCalledWith(expect.anything(),"帮我搜索：注意力机制");
  });
  it("keeps interrupted-turn retry independent of the input mode",()=>{
    const retry=vi.fn();
    const {container}=renderPanel({onRetry:retry,streamRecovery:{question:"原问题",reply:"部分回答",reason:"网络中断",turnId:"turn-1"}});
    fireEvent.click(container.querySelector('.composer-modes button')!);
    fireEvent.click(Array.from(container.querySelectorAll('button')).find(button=>button.textContent?.includes("重新生成"))!);
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("keeps five role choices inside a collapsed conversation setting",()=>{
    const select=vi.fn();const {container}=renderPanel({selectedRole:"nahida",onSelectRole:select});
    const toggle=container.querySelector('[aria-label="对话设置"]')!;
    expect(toggle).toHaveAttribute("aria-expanded","false");
    expect(toggle).toHaveTextContent("纳西妲");
    expect(container.querySelector('.chat-role-settings')).toBeNull();
    fireEvent.click(toggle);
    const choices=Array.from(container.querySelectorAll('.chat-role-options button'));
    expect(choices.map(button=>button.getAttribute("aria-label"))).toEqual(["三月七","刻晴","纳西妲","流萤","大肥鱼"]);
    expect(choices[2]).toHaveAttribute("aria-pressed","true");
    fireEvent.click(choices[3]);expect(select).toHaveBeenCalledWith("firefly");
    expect(container.querySelector('.chat-role-settings')).toBeNull();
    expect(container.querySelector('textarea')).toHaveFocus();
  });
  it("can return to automatic selection and dismiss settings with Escape",()=>{
    const select=vi.fn();const {container}=renderPanel({selectedRole:"keqing",onSelectRole:select});
    const toggle=container.querySelector('[aria-label="对话设置"]')!;
    fireEvent.click(toggle);
    fireEvent.keyDown(container.querySelector('.chat-role-settings')!,{key:"Escape"});
    expect(toggle).toHaveFocus();expect(toggle).toHaveAttribute("aria-expanded","false");
    fireEvent.click(toggle);
    fireEvent.click(container.querySelector('.chat-role-settings-heading button')!);
    expect(select).toHaveBeenCalledWith("auto");
  });
  it("keeps the active turn immutable: no role switching, only adjust/after semantics",()=>{
    const select=vi.fn();const {container}=renderPanel({selectedRole:"march7",onSelectRole:select,isSending:true,canSteer:true,canQueue:true});
    // The role is fixed while a turn is running.
    expect(container.querySelector('[aria-label="对话设置"]')).toBeNull();
    expect(container.querySelector('.chat-role-settings')).toBeNull();
    // The composer only offers the two continuous-conversation semantics.
    expect(Array.from(container.querySelectorAll('.composer-research-mode option')).map(option=>option.textContent))
      .toEqual(["调整当前研究","暂存到下一轮"]);
    expect(select).not.toHaveBeenCalled();
  });
  it("opens an attributed source only after consent and resets on another URL",()=>{
    const {container}=renderPanel({messages:[{role:"assistant", content:"[甲](https://example.org/a) [乙](https://example.org/b)"}]});
    fireEvent.click(screen.getByText("甲"));
    expect(container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByText("在此加载网页"));
    expect(screen.getByTitle("来源网页")).toHaveAttribute("sandbox","");
    expect(screen.getByTitle("来源网页")).toHaveAttribute("src","https://example.org/a");
    fireEvent.click(screen.getByText("乙"));
    expect(container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByLabelText("关闭来源预览"));
    expect(screen.queryByLabelText("来源预览")).toBeNull();
  });
  it("renders a static SVG as an image and leaves active markup as code",()=>{
    const diagram=(body:string) => '```svg\n<svg viewBox="0 0 40 40"><title>对照图</title>'+body+'</svg>\n```';
    const {container}=renderPanel({messages:[{role:"assistant",content:[diagram('<circle r="2"/>'),diagram('<script>bad()</script>'),diagram('<image href="https://example.org/a"/>')].join("\n\n")}]});
    expect(screen.getAllByAltText("对照图")).toHaveLength(1);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelectorAll("pre")).toHaveLength(3);
  });
  it("remembers the answer size across mounts and restores responsive defaults",()=>{
    const first=renderPanel({});
    expect(screen.queryByLabelText("回答字号")).toBeNull();
    fireEvent.click(screen.getByLabelText("更多对话操作"));
    fireEvent.change(screen.getByLabelText("回答字号"),{target:{value:"22"}});
    expect(first.container.querySelector(".conversation-shell")).toHaveStyle("--answer-size: 22px");
    cleanup();
    const next=renderPanel({});
    const menu=screen.getByLabelText("更多对话操作");
    fireEvent.click(menu);
    expect(screen.getByLabelText("回答字号")).toHaveValue("22");
    fireEvent.change(screen.getByLabelText("回答字号"),{target:{value:""}});
    fireEvent.keyDown(screen.getByLabelText("回答字号"),{key:"Escape"});
    expect(menu).toHaveFocus();
    expect(next.container.querySelector(".conversation-shell")?.getAttribute("style") ?? "").not.toContain("--answer-size");
  });
  it("shows the manual send requirement before queueing an autonomous follow-up",()=>{
    const {container}=renderPanel({isSending:true,canSteer:false,canQueue:true});
    expect(container.querySelector('option[value="steer"]')).toBeDisabled();
    const hint=container.querySelector("#research-composer-hint");
    expect(hint).toHaveTextContent("不改变当前研究，结束后需手动发送");
    expect(hint).not.toHaveClass("visually-hidden");
  });
  it("hides role settings when switching to search mode",()=>{
    const select=vi.fn();const {container}=renderPanel({selectedRole:"march7",onSelectRole:select});
    fireEvent.click(container.querySelector('[aria-label="对话设置"]')!);
    fireEvent.click(container.querySelector('.composer-modes button')!);
    expect(container.querySelector('.chat-role-settings')).toBeNull();
    expect(container.querySelector('[aria-label="对话设置"]')).toBeNull();expect(select).not.toHaveBeenCalled();
  });

  it("gives every remaining icon button an accessible label", () => {
    const { container } = renderPanel();
    const iconButtons = Array.from(
      container.querySelectorAll("button.icon-button"),
    ) as HTMLButtonElement[];

    expect(iconButtons.length).toBeGreaterThan(0);
    for (const button of iconButtons) {
      expect(button.getAttribute("aria-label")).toBeTruthy();
    }
  });
});


describe("ChatPanel conversation interaction safety", () => {
  it("does not send the message when Enter confirms Chinese IME composition", async () => {
    const onSubmit = vi.fn();
    const { container } = renderPanel({ input: "待输入的中文", onSubmit });
    const textarea = container.querySelector("textarea")!;
    const form = container.querySelector("form.composer")! as HTMLFormElement;
    const requestSubmit = vi.spyOn(form, "requestSubmit")
      .mockImplementation(() => fireEvent.submit(form));

    fireEvent.compositionStart(textarea);
    fireEvent.keyDown(textarea, { key: "Enter", keyCode: 13 });
    expect(requestSubmit).not.toHaveBeenCalled();

    fireEvent.compositionEnd(textarea);
    fireEvent.keyDown(textarea, { key: "Enter", keyCode: 229 });
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(requestSubmit).not.toHaveBeenCalled();

    await act(async () => {
      fireEvent.keyDown(textarea, { key: "Enter", keyCode: 13 });
    });
    expect(requestSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith(expect.anything(), "待输入的中文");
  });

  it("respects manual reading scroll, but resets the lock on session switch", () => {
    const oldMessage: ChatMessage = { role: "assistant", content: "旧会话" };
    const { container, rerender } = renderPanel({
      sessionId: "old", messages: [oldMessage],
    });
    const viewport = container.querySelector(".conversation")! as HTMLElement;
    Object.defineProperty(viewport, "scrollHeight", { configurable: true, value: 900 });
    Object.defineProperty(viewport, "clientHeight", { configurable: true, value: 200 });
    viewport.scrollTop = 50;
    fireEvent.scroll(viewport);
    expect(container.querySelector(".back-to-latest")).not.toBeNull();

    rerender(panelElement({
      sessionId: "old",
      messages: [oldMessage, { role: "user", content: "下一条消息" }],
    }));
    expect(viewport.scrollTop).toBe(50); // streaming/history must not yank the reader

    rerender(panelElement({
      sessionId: "new",
      messages: [{ role: "assistant", content: "新会话内容" }],
    }));
    expect(viewport.scrollTop).toBe(900);
    expect(container.querySelector(".back-to-latest")).toBeNull();
  });

  it("follows late content growth but never overrides a manual reading position", () => {
    const observers: Array<{ callback: () => void; targets: Element[] }> = [];
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal("ResizeObserver", class {
      targets: Element[] = [];
      constructor(callback: () => void) { observers.push({ callback, targets: this.targets }); }
      observe(target: Element) { this.targets.push(target); }
      disconnect() {}
    });
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation(callback => {
      frames.push(callback);
      return frames.length;
    });
    try {
      const { container } = renderPanel({ messages: [{ role: "assistant", content: "回答中的图片稍后加载" }] });
      const viewport = container.querySelector(".conversation")! as HTMLElement;
      let height = 900;
      Object.defineProperty(viewport, "scrollHeight", { configurable: true, get: () => height });
      Object.defineProperty(viewport, "clientHeight", { configurable: true, value: 200 });
      const observer = observers.find(item => item.targets.includes(viewport));
      const grow = () => act(() => {
        observer?.callback();
        while (frames.length) frames.shift()!(0);
      });
      grow();
      expect(viewport.scrollTop).toBe(900);
      height = 1200;
      grow();
      expect(viewport.scrollTop).toBe(1200);
      viewport.scrollTop = 50;
      fireEvent.scroll(viewport);
      height = 1600;
      grow();
      expect(viewport.scrollTop).toBe(50);
    } finally {
      raf.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("labels live updates when the user scrolls away during generation", () => {
    const { container } = renderPanel({
      isSending: true,
      messages: [{ role: "assistant", content: "正在补全的内容" }],
    });
    const viewport = container.querySelector(".conversation")! as HTMLElement;
    Object.defineProperty(viewport, "scrollHeight", { configurable: true, value: 1000 });
    Object.defineProperty(viewport, "clientHeight", { configurable: true, value: 200 });
    viewport.scrollTop = 10;
    fireEvent.scroll(viewport);
    expect(container.querySelector(".back-to-latest")).toHaveTextContent("正在生成 · 回到最新");
  });
});

describe("repair identity across session navigation", () => {
  it("forgets a transport retry when navigating away and back", () => {
    const { rerender } = render(panelElement({ sessionId: "a" }));
    setPendingRepairTarget({ id: "scene", revision: 1 }, "a");
    expect(consumePendingRepairTarget("repair", "a")).not.toBeNull();
    rerender(panelElement({ sessionId: "b" }));
    rerender(panelElement({ sessionId: "a" }));
    expect(consumePendingRepairTarget("repair", "a")).toBeNull();
  });
});

describe("continuing from an older generated version", () => {
  const card = {
    type: "interactive",
    id: "orders",
    revision: 2,
    title: "库存探索",
    summary: "演示库存与锁定数量的关系。",
    html: "<p>37</p><script>window.studyUI.setState({stock:37})</script>",
  };
  const content = "```study-ui\n" + JSON.stringify(card) + "\n```";

  it("names the chosen version in the composer and can be cancelled", () => {
    const setInput = vi.fn();
    const { container } = render(
      panelElement({ setInput, messages: [{ role: "assistant", content }] })
    );

    fireEvent.click(screen.getByRole("button", { name: "更多交互操作" }));
    fireEvent.click(screen.getByRole("button", { name: "以此版本为基础继续" }));

    expect(setInput).toHaveBeenCalledWith(expect.stringContaining("版本 2"));
    expect(container.querySelector(".restore-target")?.textContent).toContain("版本 2");
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(container.querySelector(".restore-target")).toBeNull();
  });

  it("keeps source-bound drafts out of text-only queues and steering", () => {
    const queue = vi.fn();
    const submit = vi.fn();
    const { container } = renderPanel({ isSending: true, canSteer: true, canQueue: true,
      input: "repair draft", onQueue: queue, onSubmit: submit,
      messages: [{ role: "assistant", content }, { role: "assistant", content: "Working" }] });
    fireEvent.click(screen.getByRole("button", { name: "更多交互操作" }));
    fireEvent.click(screen.getByRole("button", { name: "以此版本为基础继续" }));
    expect(screen.getByRole("button", { name: "追加要求" })).toBeDisabled();
    fireEvent.change(screen.getByRole("combobox", { name: "追加方式" }), { target: { value: "queue" } });
    expect(screen.getByRole("button", { name: "加入下一轮" })).toBeDisabled();
    fireEvent.submit(container.querySelector("form.composer")!);
    expect(queue).not.toHaveBeenCalled();
    expect(submit).not.toHaveBeenCalled();
    expect(container.querySelector(".restore-target")).toHaveTextContent("当前回答结束后可发送");
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(screen.getByRole("button", { name: "加入下一轮" })).toBeEnabled();
  });

  it("reports a failed restore instead of pretending the source was found", () => {
    render(
      panelElement({
        messages: [
          {
            role: "assistant",
            content: "这个版本暂时无法恢复。",
            evidence: {
              route: {
                interactive_restore: {
                  status: "not_found",
                  detail: "当前会话记录里没有这个版本的完整源码",
                },
              },
            },
          },
        ],
      })
    );

    expect(screen.getByRole("alert")).toHaveTextContent("未能从所选版本恢复");
  });
});


describe("unpublished interactive drafts", () => {
  it.each(["interrupted", "cancelled"])("does not execute a %s draft after sending stops", status => {
    const content = "```study-ui\n" + JSON.stringify({type:"interactive", id:"draft", revision:1, title:"Unpublished", summary:"draft", html:"<p>candidate</p>"}) + "\n```";
    const {container} = render(panelElement({messages:[{role:"assistant", content, turnStatus:status}]}));
    expect(container.querySelector("iframe")).toBeNull();
    expect(screen.queryByRole("region", {name:"Unpublished", exact:true})).not.toBeInTheDocument();
  });
});

it("labels the budget as reservations and never substitutes a balance for missing data",()=>{
  const props={onUploadClick:vi.fn(),onOpenDrawer:vi.fn(),onEndSession:vi.fn(),isSending:false,canClose:false,closureLabel:null};
  const view=render(<WorkspaceActions {...props} budget={{scope:"experiment",cap_micros:10000000,reserved_micros:6032161,remaining_micros:3967839,calls:28}} serviceOnline/>);
  fireEvent.click(screen.getByText("个人工作区",{selector:"summary span"}));
  expect(screen.getByLabelText("用量与预算")).toHaveTextContent("剩余 ¥3.97");
  expect(screen.getByLabelText("用量与预算")).toHaveTextContent("28 次调用预留");
  view.rerender(<WorkspaceActions {...props} budget={{scope:"experiment",cap_micros:2000000,
    gross_reserved_micros:1950554,reserved_micros:122921,remaining_micros:1877079,calls:13}}/>);
  const budget = screen.getByLabelText("用量与预算");
  expect(budget).toHaveTextContent("已占用 ¥0.12");
  expect(budget).toHaveTextContent("预算剩余 ¥1.88");
  expect(budget).toHaveTextContent("累计释放 ¥1.83");
  expect(budget).not.toHaveTextContent("未按实际用量扣减");
  view.rerender(<WorkspaceActions {...props}/>);
  expect(screen.getByLabelText("用量与预算")).toHaveTextContent("预算数据暂不可用");
  expect(view.container.textContent).not.toContain("¥");
});

it("shows process estimates separately from a hidden reservation limit and flags partial coverage", () => {
  const props={onUploadClick:vi.fn(),onOpenDrawer:vi.fn(),onEndSession:vi.fn(),isSending:false,canClose:false,closureLabel:null};
  const usage = {calls:28, usage_calls:28, priced_calls:28, estimated_cost_cny:0.22069916,
    prompt_tokens:408107, completion_tokens:17781, cached_tokens:263808};
  const view = render(<WorkspaceActions {...props} usage={usage}
    budget={{scope:"experiment",cap_micros:10000000,reserved_micros:6032161,remaining_micros:3967839}} />);
  fireEvent.click(screen.getByText("个人工作区",{selector:"summary span"}));
  expect(screen.getByText("¥0.22")).toBeVisible();
  expect(screen.getByText("缓存命中 263,808")).toBeVisible();
  expect(screen.getByText("已预留 ¥6.03")).not.toBeVisible();
  fireEvent.click(screen.getByText("实验限额"));
  expect(screen.getByText("已预留 ¥6.03")).toBeVisible();
  view.rerender(<WorkspaceActions {...props} usage={{...usage,priced_calls:27}}/>);
  expect(screen.getByText(/1 次缺少用量/)).toBeVisible();
  view.rerender(<WorkspaceActions {...props} usage={{...usage,priced_calls:0,estimated_cost_cny:null}}/>);
  expect(screen.getByText("暂不可估")).toBeVisible();
  expect(view.container.textContent).not.toContain("¥");
});

it("Enter submits only the typed draft while a completion is visible", async () => {
  const onSubmit = vi.fn();
  const props: RenderOptions = {messages:[{role:"assistant", content:"试试二分查找"}], onSubmit};
  const view = render(panelElement(props));
  const field = screen.getByLabelText("输入学习问题");
  fireEvent.change(field, {target:{value:"能不能举"}});
  view.rerender(panelElement({...props, input:"能不能举"}));
  expect(screen.getByRole("button", {name:/接受补全/})).toBeVisible();
  await act(async () => { fireEvent.keyDown(field, {key:"Enter"}); });
  expect(onSubmit).toHaveBeenCalledTimes(1);
  expect(onSubmit.mock.calls[0][1]).toBe("能不能举");
});
