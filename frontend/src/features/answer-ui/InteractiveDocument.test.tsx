// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MarkdownMessage } from "../../components/MarkdownMessage";
import { answerCopyText, packAnswerUiContext, parseAnswerCard, splitAnswerContent } from "./answerUiProtocol";
import { interactiveFollowup, makeInteractiveDocument, stateText } from "./interactiveRuntime";

afterEach(cleanup);
vi.mock("../../api", () => ({
  loadInteractiveState: vi.fn(),
  saveInteractiveState: vi.fn(),
}));
import { loadInteractiveState, saveInteractiveState } from "../../api";
const card = { type: "interactive", id: "orders", revision: 1, title: "库存探索", summary: "演示库存与锁定数量的关系。", html: "<label>库存<input id='stock' value='37'></label><script>window.studyUI.setState({stock:37})</script>" };
const block = (value: unknown) => "```study-ui\n" + JSON.stringify(value) + "\n```";

it("quotes short observations as an editable question without dropping other parameters or repair details", () => {
  const target = { ...card, type: "interactive" as const, revision: 2 };
  const simple = stateText({ 观察: "库存只剩 2 件" });
  expect(interactiveFollowup(target, simple)).toBe("「库存探索」第 2 版里显示“库存只剩 2 件”。为什么会这样？");
  const reading = { 观察: "相位 60°", controls: { 相位: "60" } };
  expect(interactiveFollowup(target, stateText(reading))).toContain("显示“相位 60°”");
  for (const snapshot of [{ ...reading, controls: { 相位: "6" } }, { ...reading, controls: { 角度: "60" } }, { 观察: "A", stock: { left: 2 } }, { 观察: "A\nB" }, { 观察: "”" }, { 观察: "A".repeat(161) }]) {
    const raw = stateText(snapshot)!;
    expect(interactiveFollowup(target, raw)).toContain(raw);
  }
  expect(interactiveFollowup(target, "旧版状态")).toContain("旧版状态");
  expect(interactiveFollowup(target, simple, "脚本异常")).toContain(simple);
  expect(interactiveFollowup(target, simple, "脚本异常")).toContain("脚本异常");
});

function channelOf(container: HTMLElement): string {
  const srcdoc = container.querySelector("iframe")?.getAttribute("srcdoc") ?? "";
  const match = /const channel = ("[^"]*");/.exec(srcdoc);
  return JSON.parse(match![1]);
}

function publish(container: HTMLElement, channel: string, value: unknown) {
  const frame = container.querySelector("iframe")!;
  act(() => {
    window.dispatchEvent(new MessageEvent("message", {
      data: { channel, type: "state", value },
      origin: "null",
      source: frame.contentWindow,
    }));
  });
}

describe("generated interactive documents", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(saveInteractiveState).mockResolvedValue({
      component_id: "orders", revision: 2, state: {}, updated_at: "t",
    });
    vi.mocked(loadInteractiveState).mockRejectedValue(new Error("no snapshot"));
  });
  it("accepts a bounded complete document, strips unknown fields and keeps old types restricted", () => {
    expect(parseAnswerCard(JSON.stringify({ ...card, onSend: "secret()" }))).toEqual(card);
    for (const change of [{ id: "../bad" }, { revision: 0 }, { revision: 1.5 }, { summary: "" }, { html: "x".repeat(60001) }, { type: "html" }]) expect(parseAnswerCard(JSON.stringify({ ...card, ...change }))).toBeNull();
    expect(parseAnswerCard(JSON.stringify({ ...card, html: "x".repeat(30000) }))).not.toBeNull();
    expect(splitAnswerContent(block(card).slice(0, -3), true).slice(-1)[0]?.kind).toBe("pending");
    expect(splitAnswerContent(block(card).slice(0, -3), false).slice(-1)[0]?.kind).toBe("incomplete");
    expect(answerCopyText(block(card))).toContain("演示库存与锁定数量的关系");
    expect(answerCopyText(block(card))).not.toContain("<script>");
  });

  it("flags a canvas with controls but no drawing code without flagging static illustrations", () => {
    const onDraft = vi.fn();
    const show = (html: string) => <MarkdownMessage interactive onDraft={onDraft} content={block({...card, html})} />;
    const view = render(show("<input type=range><canvas></canvas><button>暂停</button>"));
    expect(screen.getByText(/缺少绘图脚本/)).toBeInTheDocument();
    expect(view.container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByText("补全模拟器草稿"));
    expect(onDraft).toHaveBeenCalledWith(expect.stringContaining("初始绘图"), {id:card.id, revision:1});
    view.rerender(show("<svg></svg>"));
    expect(screen.queryByText(/缺少绘图脚本/)).toBeNull();
    view.rerender(show("<button>暂停</button><canvas></canvas><script>draw()</script>"));
    expect(screen.queryByText(/缺少绘图脚本/)).toBeNull();
  });

  it("never activates a document in user or ordinary Markdown content", () => {
    const { container } = render(<MarkdownMessage content={block(card)} />);
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.textContent).toContain("window.studyUI");
  });

  it("exposes an optional restore hook and reports a document that has none", () => {
    const document = makeInteractiveDocument("<p>x</p>", "c:0");
    expect(document).toContain("onRestore");
    expect(document).toContain("restore_unavailable");
  });

  it("renders saved interfaces without requiring the secure-context UUID API", () => {
    const random = vi.spyOn(crypto, "randomUUID").mockImplementation(() => { throw new Error("unavailable outside a secure context"); });
    try {
      const view = render(<MarkdownMessage interactive content={block(card)} />);
      expect(view.container.querySelector("iframe")).not.toBeNull();
      expect(random).not.toHaveBeenCalled();
    } finally { random.mockRestore(); }
  });

  it("offers a readable recovery for a truncated document without running partial code", () => {
    const onDraft = vi.fn();
    const content = "可售库存等于总量减去锁定。\n" + block(card).slice(0, -35);
    const view = render(<MarkdownMessage interactive content={content} onDraft={onDraft} />);
    expect(view.container.querySelector("iframe")).toBeNull();
    expect(screen.getByText("可售库存等于总量减去锁定。")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "生成完整界面" }));
    expect(onDraft).toHaveBeenCalledWith(expect.stringContaining("自包含的完整版本"));
    expect(answerCopyText(content)).not.toContain("<script>");
  });

  it("reports the exact identity when the learner continues from an older version", () => {
    const onRestoreBase = vi.fn();
    render(<MarkdownMessage interactive content={block({ ...card, revision: 2 })} onRestoreBase={onRestoreBase} />);

    fireEvent.click(screen.getByRole("button", { name: "更多交互操作" }));
    fireEvent.click(screen.getByRole("button", { name: "以此版本为基础继续" }));

    expect(onRestoreBase).toHaveBeenCalledWith({ id: "orders", revision: 2, title: "库存探索" });
  });

  it("offers a saved state only for the revision it belongs to", async () => {
    vi.mocked(loadInteractiveState).mockResolvedValue({
      component_id: "orders", revision: 2, state: { step: 7 }, updated_at: "t",
    });
    const view = render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);

    const button = await screen.findByRole("button", { name: /恢复上次状态/ });
    const frame = view.container.querySelector("iframe")!;
    const post = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {});
    fireEvent.click(button);

    expect(post).toHaveBeenCalledWith(expect.objectContaining({ type: "restore", value: { step: 7 } }), "*");
  });

  it("refuses to apply state saved under another revision", async () => {
    vi.mocked(loadInteractiveState).mockResolvedValue({
      component_id: "orders", revision: 1, state: { step: 7 }, updated_at: "t",
    });
    render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);

    expect(await screen.findByText(/上次状态属于版本 1/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /恢复上次状态/ })).toBeNull();
  });

  it("saves the last value even when the learner returns to the initial one", async () => {
    vi.useFakeTimers();
    try {
      const view = render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);
      const channel = channelOf(view.container);
      publish(view.container, channel, { locked: 5 });
      publish(view.container, channel, { locked: 12 });
      publish(view.container, channel, { locked: 5 });
      await act(async () => { await vi.advanceTimersByTimeAsync(900); });

      expect(saveInteractiveState).toHaveBeenCalledTimes(1);
      expect(vi.mocked(saveInteractiveState).mock.calls[0][3]).toEqual({ locked: 5 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("drops a pending save when the document is reset", async () => {
    vi.useFakeTimers();
    try {
      const view = render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);
      const channel = channelOf(view.container);
      publish(view.container, channel, { locked: 5 });
      publish(view.container, channel, { locked: 12 });
      act(() => { fireEvent.click(screen.getByTitle("恢复初始状态")); });
      await act(async () => { await vi.advanceTimersByTimeAsync(1200); });

      expect(saveInteractiveState).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("never lets an older save finish after a newer one", async () => {
    vi.useFakeTimers();
    try {
      let resolveFirst!: (value: { component_id: string; revision: number; state: Record<string, unknown>; updated_at: string }) => void;
      vi.mocked(saveInteractiveState).mockImplementationOnce(
        () => new Promise(resolve => { resolveFirst = resolve; })
      );
      vi.mocked(saveInteractiveState).mockImplementation(async (_session, _id, revision, state) => ({
        component_id: "orders", revision, state, updated_at: "t",
      }));

      const view = render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);
      const channel = channelOf(view.container);
      publish(view.container, channel, { locked: 5 });
      publish(view.container, channel, { locked: 12 });
      await act(async () => { await vi.advanceTimersByTimeAsync(800); });
      expect(saveInteractiveState).toHaveBeenCalledTimes(1);

      publish(view.container, channel, { locked: 7 });
      await act(async () => { await vi.advanceTimersByTimeAsync(800); });
      // The newer value waits instead of overtaking the in-flight request.
      expect(saveInteractiveState).toHaveBeenCalledTimes(1);

      await act(async () => {
        resolveFirst({ component_id: "orders", revision: 2, state: { locked: 12 }, updated_at: "t" });
        await Promise.resolve();
        await Promise.resolve();
      });

      expect(saveInteractiveState).toHaveBeenCalledTimes(2);
      expect(vi.mocked(saveInteractiveState).mock.calls[1][3]).toEqual({ locked: 7 });
      expect(vi.mocked(saveInteractiveState).mock.calls[0][3]).toEqual({ locked: 12 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("confirms a restore only after the document reports state back", async () => {
    vi.mocked(loadInteractiveState).mockResolvedValue({
      component_id: "orders", revision: 2, state: { step: 7 }, updated_at: "t",
    });
    const view = render(<MarkdownMessage interactive sessionId="s1" content={block({ ...card, revision: 2 })} />);
    const channel = channelOf(view.container);
    publish(view.container, channel, { step: 0 });

    fireEvent.click(await screen.findByRole("button", { name: /恢复上次状态/ }));
    expect(screen.queryByText("已恢复上次状态。")).toBeNull();

    publish(view.container, channel, { step: 7 });
    expect(await screen.findByText("已恢复上次状态。")).toBeVisible();
  });

  it("parses inertly and puts policy before model content, removing navigation markup", () => {
    const doc = makeInteractiveDocument('<meta http-equiv="refresh" content="0;url=https://example.com"><base href="https://example.com"><iframe src="/settings"></iframe><button onclick="bad()">go</button><a href="https://example.com">link</a><svg><use href="#shape" /></svg><script>const safe = 1;</script>', "test-channel");
    expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("const safe"));
    for (const value of ['http-equiv="refresh"', "<base", "<iframe", "onclick=", "https://example.com"]) expect(doc).not.toContain(value);
    expect(doc).toContain('href=\\"#shape\\"');
    expect(doc).toContain("connect-src 'none'");
    expect(doc).not.toContain("allow-same-origin");
  });

  it("defers the interactive document while streaming and preserves state across appended prose", () => {
    const onDraft = vi.fn();
    const streamed = block(card);
    const view = render(<MarkdownMessage interactive streaming content={streamed} onDraft={onDraft} />);
    // Executable documents wait for the final server-validated answer.
    expect(view.container.querySelector("iframe")).toBeNull();
    view.rerender(<MarkdownMessage interactive streaming content={streamed + "\n\n接下来试试改变锁定数量。"} onDraft={onDraft} />);
    expect(view.container.querySelector("iframe")).toBeNull();

    view.rerender(<MarkdownMessage interactive content={streamed + "\n\n接下来试试改变锁定数量。"} onDraft={onDraft} />);
    const frame = view.container.querySelector("iframe")!;
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    const channel = /const channel = "([^"]+)"/.exec(frame.srcdoc)![1];
    const send = (source: Window | null, origin: string, value: unknown) => fireEvent(window, new MessageEvent("message", { source, origin, data: { channel, type: "state", value } }));
    send(window, "null", { stolen: true });
    send(frame.contentWindow, "https://example.com", { stolen: true });
    send(frame.contentWindow, "null", { stock: 42 });
    send(frame.contentWindow, "null", { oversized: "x".repeat(4001) });
    fireEvent.click(screen.getByRole("button", { name: "带着当前状态继续问" }));
    expect(onDraft).toHaveBeenLastCalledWith(expect.stringContaining('"stock":42'));
    expect(onDraft.mock.calls.slice(-1)[0][0]).not.toContain("stolen");
    fireEvent.click(screen.getByRole("button", { name: "停止" }));
    expect(view.container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "带着当前状态继续问" }));
    expect(onDraft).toHaveBeenLastCalledWith(expect.stringContaining('"stock":42'));
    fireEvent.click(screen.getByRole("button", { name: "运行" }));
    fireEvent.click(screen.getByRole("button", { name: "带着当前状态继续问" }));
    expect(onDraft).toHaveBeenLastCalledWith(expect.stringContaining("尚未提供状态"));
  });

  it("keeps runtime errors outside the generated canvas and drafts a repair without sending", () => {
    const onDraft = vi.fn();
    const view = render(<MarkdownMessage interactive content={block(card)} onDraft={onDraft} />);
    const frame = view.container.querySelector("iframe")!;
    const channel = /const channel = "([^"]+)"/.exec(frame.srcdoc)![1];
    fireEvent(window, new MessageEvent("message", { source: frame.contentWindow, origin: "null", data: { channel, type: "error", value: "draw is not defined" } }));
    expect(screen.getByRole("alert")).toHaveTextContent("draw is not defined");
    fireEvent.click(screen.getByRole("button", { name: "请模型修复" }));
    expect(onDraft).toHaveBeenCalledTimes(1);
    expect(onDraft).toHaveBeenCalledWith(expect.stringContaining("请修复这个界面"), { id: card.id, revision: card.revision });
  });

  it("keeps prompt capability and readable fallback within the existing transient envelope", () => {
    const packed = packAnswerUiContext("我的要求", "当前课程");
    const payload = JSON.parse(packed.replace("__STUDY_AGENT_TURN_CONTEXT_V1__", ""));
    expect(payload.conversation_instruction).toBe("我的要求");
    expect(payload.turn_context).toContain('"type":"interactive"');
    expect(payload.turn_context).toContain("window.studyUI.setState");
    expect(payload.turn_context).toContain("当前课程");
    expect(payload.turn_context.length).toBeLessThan(12000);
    expect(stateText(null)).toBeNull();
    expect(stateText([])).toBeNull();
  });
});
