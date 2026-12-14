// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarkdownMessage } from "../../components/MarkdownMessage";
import { AnswerProgress } from "./AnswerProgress";

afterEach(cleanup);
const block = (card: unknown) => "```study-ui\n" + JSON.stringify(card) + "\n```";
describe("inline learning interactions", () => {
  it("carries a selected observation or starting point into a draft without sending it", () => {
    const onDraft = vi.fn();
    const content = block({ type:"chart", title:"月费", unit:"元", view:"line",
      points:[{label:"0%",value:144},{label:"90%",value:122.4}] });
    const view = render(<MarkdownMessage interactive onDraft={onDraft} content={content}/>);
    fireEvent.change(screen.getByLabelText("选择数据点"), {target:{value:"1"}});
    expect(screen.getByText("90% · 122.4元")).toBeVisible();
    expect(onDraft).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("追问这个点"));
    expect(onDraft).toHaveBeenCalledWith(expect.stringMatching(/月费.*90%.*122\.4元/));
    view.rerender(<MarkdownMessage interactive onDraft={onDraft} content={block({
      type:"map",title:"步行",points:[{label:"甲",lat:30,lon:120},{label:"乙",lat:31,lon:121}]
    })}/>);
    fireEvent.click(screen.getByText("乙"));
    fireEvent.click(screen.getByText("从这里出发"));
    expect(onDraft).toHaveBeenLastCalledWith(expect.stringMatching(/乙.*起点.*甲/));
    expect(view.container.querySelector("iframe")).toBeNull();
  });
  it("changes the curve and its numeric samples, resets it, and keeps controls across streamed text", () => {
    const content = block({ type: "plot", title: "二次函数", fn: "quadratic", a: 1, b: 0 });
    const view = render(<MarkdownMessage content={content} interactive streaming />);
    const slider = screen.getByRole("slider", { name: "二次函数 系数 a" });
    const initial = view.container.querySelector("polyline")!.getAttribute("points");
    fireEvent.change(slider, { target: { value: "2" } });
    expect(view.container.querySelector("polyline")!.getAttribute("points")).not.toBe(initial);
    view.rerender(<MarkdownMessage content={content + "\n\n补充解释"} interactive streaming />);
    expect(screen.getByRole("slider", { name: "二次函数 系数 a" })).toHaveValue("2");
    fireEvent.click(screen.getByRole("button", { name: "恢复初始" }));
    expect(screen.getByRole("slider", { name: "二次函数 系数 a" })).toHaveValue("1");
  });
  it("switches chart presentation without changing source data, including negative and zero values", () => {
    const { container } = render(<MarkdownMessage interactive content={block({ type: "chart", title: "样例", unit: "秒", points: [{ label: "甲", value: -3 }, { label: "乙", value: 0 }, { label: "丙", value: 3 }] })} />);
    expect(screen.getByRole("list", { name: "样例，条形图" })).toHaveTextContent("甲-3乙0丙3");
    const bars = container.querySelectorAll<HTMLElement>(".answer-bar-fill");
    expect(Array.from(bars, bar => [bar.style.left, bar.style.width])).toEqual([["0%", "50%"], ["50%", "0%"], ["50%", "50%"]]);
    expect(screen.getByText("单位：秒")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "折线图" }));
    expect(screen.getByRole("img")).toHaveAccessibleName(/折线图/);
    expect(screen.getByRole("table")).toHaveTextContent("-3");
  });
  it("starts ordered data in the requested line view and keeps the units when switching", () => {
    render(<MarkdownMessage interactive content={block({ type: "chart", title: "月度样例", view: "line", unit: "次", points: [{ label: "一月", value: 0 }, { label: "二月", value: 0 }] })} />);
    expect(screen.getByRole("button", { name: "折线图" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("img")).toHaveAccessibleName(/折线图/);
    fireEvent.click(screen.getByRole("button", { name: "条形图" }));
    expect(screen.getByRole("list")).toHaveTextContent("一月0二月0");
    expect(screen.getByRole("columnheader", { hidden: true, name: "数值（次）" })).toBeInTheDocument();
  });
  it("offers explicit draft actions only for assistant-rendered components", () => {
    const onDraft = vi.fn();
    const content = block({ type: "actions", title: "继续探索", items: [{ label: "练习", prompt: "请给一道练习题" }] });
    const view = render(<MarkdownMessage content={content} onDraft={onDraft} />);
    expect(screen.queryByRole("button", { name: "练习" })).not.toBeInTheDocument();
    view.rerender(<MarkdownMessage content={content} interactive onDraft={onDraft} />);
    fireEvent.click(screen.getByRole("button", { name: "练习" }));
    expect(onDraft).toHaveBeenCalledWith("请给一道练习题");
  });
  it("does not execute HTML and keeps malformed components readable", () => {
    const { container } = render(<MarkdownMessage interactive content={'<script>window.bad=true</script>\n\n```study-ui\n{"type":"html"}\n```'} />);
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText('{"type":"html"}')).toBeVisible();
  });
  it("handles unavailable images and opens a map only after an explicit click", () => {
    const view = render(<MarkdownMessage interactive content={block({ type: "image", title: "图", src: "/assets/avatars/nahida.png", alt: "学习头像" })} />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByText(/图片暂时无法显示/)).toBeInTheDocument();
    view.rerender(<MarkdownMessage interactive content={block({ type: "map", title: "地点", points: [{ label: "甲", lat: 30, lon: 120 }, { label: "乙", lat: 40, lon: 116 }] })} />);
    expect(view.container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "乙" }));
    fireEvent.click(screen.getByRole("button", { name: "显示地图" }));
    expect(screen.getByTitle("乙 地图")).toHaveAttribute("src", expect.stringContaining("marker=40%2C116"));
  });
  it("requires a click before loading model-supplied remote images in study-ui", () => {
    const remote = "https://images.example.test/diagram.png?topic=java";
    const second = "https://images.example.test/other.png?topic=java";
    const view = render(<MarkdownMessage interactive content={block({ type: "image", title: "示意图", src: remote, alt: "外部示意图" })} />);
    expect(view.container.querySelector("img")).toBeNull();
    expect(screen.getByText(/images.example.test/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "加载外部图片" }));
    expect(view.container.querySelector("img")).toHaveAttribute("src", remote);
    view.rerender(<MarkdownMessage interactive content={block({ type: "image", title: "示意图", src: second, alt: "另一图片" })} />);
    expect(view.container.querySelector("img")).toBeNull();
  });
  it("gates remote Markdown images too, even across URL changes", () => {
    const first = "https://cdn.example.test/first.png?ref=one";
    const second = "https://cdn.example.test/second.png?ref=two";
    const view = render(<MarkdownMessage content={`![研究图](${first})`} />);
    expect(view.container.querySelector("img")).toBeNull();
    expect(screen.getByText(/cdn.example.test/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "加载外部图片" }));
    expect(view.container.querySelector("img")).toHaveAttribute("src", first);
    view.rerender(<MarkdownMessage content={`![新图](${second})`} />);
    expect(view.container.querySelector("img")).toBeNull();
    expect(screen.getByRole("button", { name: "加载外部图片" })).toBeInTheDocument();
  });
  it("loads packaged assets without an extra consent step", () => {
    const view = render(<MarkdownMessage content="![头像](/assets/avatars/nahida.png)" />);
    expect(view.container.querySelector("img")).toHaveAttribute("src", "/assets/avatars/nahida.png");
    expect(screen.queryByRole("button", { name: "加载外部图片" })).toBeNull();
  });
  it("labels useful partial text separately from a pre-answer wait", () => {
    const view = render(<AnswerProgress hasContent={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("正在组织回答");
    view.rerender(<AnswerProgress hasContent />);
    expect(screen.getByRole("status")).toHaveTextContent("回答正在补充，可以先阅读");
  });
});
