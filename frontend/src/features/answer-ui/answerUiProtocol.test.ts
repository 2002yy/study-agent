import { describe, expect, it } from "vitest";
import { answerCopyText, packAnswerUiContext, parseAnswerCard, safeImageUrl, splitAnswerContent } from "./answerUiProtocol";
import { CHAT_VISUAL_DESIGN } from "./chatVisualDesign";

const plot = JSON.stringify({ type: "plot", title: "函数", fn: "quadratic", a: 1, b: 0 });
const block = (raw: string) => `\`\`\`study-ui\n${raw}\n\`\`\``;
describe("answer UI wire format", () => {
  it("identifies standalone HTML as unexecuted source and preserves copying and surrounding text", () => {
    const source = '```html\n<!DOCTYPE html>\n<html><body><script>alert(1)</script></body></html>\n```';
    const content = `说明\n${source}\n后文`;
    expect(splitAnswerContent(content).map(p => p.kind)).toEqual(["markdown", "html-source", "markdown"]);
    expect(answerCopyText(source)).toBe(source);
    expect(splitAnswerContent(source, true).every(p => p.kind === "markdown")).toBe(true);
    expect(splitAnswerContent(source.slice(0, -3))[0].kind).toBe("html-source");
    for (const snippet of ['```html\n<button>例子</button>\n```', `~~~~markdown\n${source}\n~~~~`]) {
      expect(splitAnswerContent(snippet).every(p => p.kind === "markdown")).toBe(true);
    }
  });
  it("recognizes CRLF fences without executing nested examples", () => {
    expect(splitAnswerContent(block(plot).replace(/\n/g, "\r\n"))[0].kind).toBe("card");
    expect(splitAnswerContent(("````markdown\n" + block(plot) + "\n````").replace(/\n/g, "\r\n")).every(p => p.kind === "markdown")).toBe(true);
  });
  it("copies readable descriptions and original values while preserving ordinary code examples", () => {
    expect(answerCopyText("结论\n\n" + block(plot))).toContain("y = 1x²");
    expect(answerCopyText(block(plot))).not.toContain('"type"');
    expect(answerCopyText("```ts\nconst x = 1;\n```")).toBe("```ts\nconst x = 1;\n```");
  });
  it("shows text immediately and waits for a complete, closed component", () => {
    expect(splitAnswerContent(`先看结论\n\n\`\`\`study-ui\n${plot}`, true).map(p => p.kind)).toEqual(["markdown", "pending"]);
    expect(splitAnswerContent(`先看结论\n\n${block(plot)}\n\n继续解释`, true).map(p => p.kind)).toEqual(["markdown", "card", "markdown"]);
    expect(splitAnswerContent(`\`\`\`study-ui\n${plot}`, false)[0].kind).toBe("markdown");
  });
  it("does not interpret nested code examples as executable UI", () => {
    expect(splitAnswerContent(`\`\`\`\`markdown\n${block(plot)}\n\`\`\`\``).every(p => p.kind === "markdown")).toBe(true);
    expect(splitAnswerContent(block("broken"))[0].kind).toBe("markdown");
    expect(splitAnswerContent(Array.from({ length: 6 }, () => block(plot)).join("\n")).filter(p => p.kind === "card")).toHaveLength(4);
  });
  it("rejects scripts, unsupported formulas, out-of-bounds coordinates and oversized data", () => {
    for (const c of [
      { type: "html", title: "bad", html: "<script>bad()</script>" },
      { type: "plot", title: "bad", fn: "eval", a: 1, b: 0 },
      { type: "plot", title: "bad", fn: "linear", a: 500, b: 0 },
      { type: "map", title: "bad", points: [{ label: "bad", lat: 91, lon: 0 }] },
      { type: "chart", title: "bad", points: Array.from({ length: 41 }, () => ({ label: "x", value: 1 })) },
    ]) expect(parseAnswerCard(JSON.stringify(c))).toBeNull();
    expect(parseAnswerCard(" ".repeat(24001))).toBeNull();
  });
  it("accepts only safe image URLs", () => {
    for (const url of ["javascript:alert(1)", "data:image/svg+xml,bad", "file:///tmp/p.png", "//example.com/a.png", "/assets/../settings", "https://user:secret@example.com/a", "https://example.com/\\bad"]) expect(safeImageUrl(url)).toBe(false);
    expect(safeImageUrl("/assets/avatars/nahida.png")).toBe(true);
    expect(safeImageUrl("https://example.com/a.png")).toBe(true);
  });
  it("keeps legacy charts readable and validates optional presentation without accepting styles", () => {
    const chart = { type: "chart", title: "两个月的耗时", points: [{ label: "一月", value: 2 }, { label: "二月", value: 3 }] };
    expect(parseAnswerCard(JSON.stringify(chart))).toMatchObject(chart);
    const formatted = { ...chart, view: "line", unit: "秒", style: { color: "red" } };
    expect(parseAnswerCard(JSON.stringify(formatted))).toMatchObject({ view: "line", unit: "秒" });
    expect(parseAnswerCard(JSON.stringify(formatted))).not.toHaveProperty("style");
    expect(answerCopyText(block(JSON.stringify(formatted)))).toContain("一月：2 秒");
    expect(parseAnswerCard(JSON.stringify({ ...chart, view: "pie" }))).toBeNull();
    expect(parseAnswerCard(JSON.stringify({ ...chart, unit: "字".repeat(21) }))).toBeNull();
  });
  it("strips unknown fields and frames UI instructions separately from durable preferences", () => {
    expect(parseAnswerCard(JSON.stringify({ type: "plot", title: "函数", fn: "quadratic", a: 1, b: 0, onClick: "bad()" }))).not.toHaveProperty("onClick");
    const encoded = packAnswerUiContext(" 用户手写要求 ", "原有示例状态");
    const payload = JSON.parse(encoded.replace("__STUDY_AGENT_TURN_CONTEXT_V1__", ""));
    expect(payload.conversation_instruction).toBe(" 用户手写要求 ");
    expect(payload.turn_context).toContain("study-ui");
    expect(payload.turn_context).toContain(CHAT_VISUAL_DESIGN);
    expect(payload.turn_context).toContain("原有示例状态");
    expect(payload.turn_context.length).toBeLessThan(12000);
  });
});

it("defers even closed executable documents until final publication", () => {
  const raw = JSON.stringify({ type: "interactive", id: "repair", revision: 2, title: "修复", summary: "候选", html: "<p>candidate</p>" });
  expect(splitAnswerContent(block(raw), true)[0].kind).toBe("pending");
  expect(splitAnswerContent(block(raw), false)[0].kind).toBe("card");
  const rejected = "界面未更新\n\n````text\n" + block(raw) + "\n````";
  expect(splitAnswerContent(rejected).every(part => part.kind === "markdown")).toBe(true);
  expect(splitAnswerContent(block(plot), true)[0].kind).toBe("card");
});

it("rejects ambiguous and incomplete comparisons and copies both series", () => {
  const points=[{label:"甲",value:1,baseline:0},{label:"乙",value:0.1,baseline:0.3}];
  const chart={type:"chart",title:"费用",view:"line",comparison:{current:"新",baseline:"旧"},points};
  expect(answerCopyText(block(JSON.stringify(chart)))).toContain("乙：新 0.1，旧 0.3，差额 -0.2");
  for (const invalid of [{view:"bar"},{comparison:undefined},{points:[points[0],points[0]]},
    {points:[points[0],{label:"乙",value:0}]},{comparison:{current:" 新",baseline:"新"}}]) {
    expect(parseAnswerCard(JSON.stringify({...chart,...invalid}))).toBeNull();
  }
});
it("rejects non-media pages, credentials and invalid cue positions",()=>{
  const card={type:"media",kind:"video",title:"演示",src:"https://example.org/a.mp4",cues:[]};
  for (const src of ["https://www.bilibili.com/video/BV123","javascript:alert(1)","http://example.org/a.mp4","https://a:b@example.org/a.mp4","https://example.org/a.mp3"]) {
    expect(parseAnswerCard(JSON.stringify({...card,src}))).toBeNull();
  }
  expect(parseAnswerCard(JSON.stringify({...card,cues:[{label:"回退",seconds:-1}]}))).toBeNull();
});
