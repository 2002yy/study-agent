// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WechatPanel } from "./WechatPanel";

describe("WechatPanel product boundary", () => {
  it("keeps group discussion but does not embed the legacy news workspace", () => {
    render(
      <WechatPanel
        wechat={null}
        webLookup={null}
        useWebLookup={false}
        setUseWebLookup={vi.fn()}
        wechatInput=""
        setWechatInput={vi.fn()}
        sessionId="group-1"
        onOpening={vi.fn()}
        onReset={vi.fn()}
        onMarkRead={vi.fn()}
        onSendWechat={vi.fn()}
        onStopWechat={vi.fn()}
        isWechatBusy={false}
        error=""
      />,
    );

    expect(screen.getByRole("heading", { name: "群聊与联网" })).toBeInTheDocument();
    expect(screen.getByPlaceholderText("加入群聊说一句...")).toBeInTheDocument();
    expect(screen.queryByText("联网检索")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "读取正文" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "生成摘要" })).not.toBeInTheDocument();
  });

  it("shows persisted group reasoning as a collapsed disclosure only when enabled", () => {
    const props = {
      wechat: {
        group_thread_id: "group-1",
        state: { mode: "interactive_group" },
        content: "【用户】\n问题\n\n【纳西妲】\n答案",
        messages: [
          { id: "u1", speaker: "用户", content: "问题", status: "committed" },
          {
            id: "a1",
            speaker: "纳西妲",
            content: "答案",
            status: "committed",
            reasoning: "群聊里的思考",
            reasoning_ms: 2500,
          },
        ],
        unread: "",
        has_unread: false,
        started: true,
        message_count: 2,
        unread_count: 0,
        summary: "答案",
      },
      webLookup: null,
      useWebLookup: false,
      setUseWebLookup: vi.fn(),
      wechatInput: "",
      setWechatInput: vi.fn(),
      sessionId: "group-1",
      onOpening: vi.fn(),
      onReset: vi.fn(),
      onMarkRead: vi.fn(),
      onSendWechat: vi.fn(),
      onStopWechat: vi.fn(),
      isWechatBusy: false,
      error: "",
    };

    const hidden = render(<WechatPanel {...props} />);
    expect(hidden.container.querySelector(".model-reasoning")).toBeNull();
    hidden.unmount();

    const shown = render(<WechatPanel {...props} showModelReasoning />);
    const block = shown.container.querySelector("details.model-reasoning");
    expect(block).toBeInTheDocument();
    expect(block).not.toHaveAttribute("open");
    expect(block?.querySelector("summary")?.textContent).toContain("思考 3 秒");
    expect(block?.textContent).toContain("群聊里的思考");
  });
});
