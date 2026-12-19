import { describe, expect, it } from "vitest";
import type { DocumentReading } from "../reading/readingApi";
import { fishPassages, openers, repliesToOpener } from "./fishTopics";

function documentWindow(text: string, note = true): DocumentReading {
  return {
    scope: "knowledge", representation: "indexed_text", schema_version: "document-reading-v1",
    title: note ? "讨论摘记 · 小测试 · 0123456789abcdef" : "新闻报道",
    document_id: "file", revision_id: "revision", source_path: "file.md", file_type: "md",
    parser_version: "test", content_hash: "hash", evidence_status: "active",
    start_line: 31, end_line: 50, total_lines: 60, text,
  };
}

describe("fish local conversation starters", () => {
  it.each(["哈哈哈我就是", "哈哈，确实。", "然后呢？", "那你呢", "为什么？", "嗯", "真的假的", "我也是啊"])(
    "can answer the visible topic with %s", reply => {
      openers.forEach((_, i) => expect(repliesToOpener(reply, i)).toBe(true));
    });
  it("only uses the current topic and never duplicates a ready-made question", () => {
    ["肯定是慢性子", "恐怖片我全程捂耳朵", "三百天太久了", "万一后面还有隐藏 Boss 呢？"].forEach((reply, index) => {
      openers.forEach((opener, i) => {
        expect(repliesToOpener(reply, i)).toBe(i === index);
        expect(repliesToOpener(opener.draft, i)).toBe(false);
      });
    });
  });
  it.each(["", "哈哈，帮我写个脚本", "今天好累", "说正事，代码三秒就报错", "三秒内怎么退出 vim", "十分钟怎么做顿饭", "为什么天空是蓝的？",
    "查一下恐怖片", "我要去工作了", "换个话题", "哈哈\n三秒后报错", "把药水翻译成英文"])(
    "starts fresh for %s", text => {
      openers.forEach((_, i) => expect(repliesToOpener(text, i)).toBe(false));
    });
  it("keeps only the note and original question with exact line numbers", () => {
    const doc = documentWindow([
      "## 我的提问", "> 500 米能走多久？", "## 我的批注", "> 晚上那条路还开着吗？",
      "## 本轮回答引用的网页", "https://example.com/", "## 助手回答（待核实）",
      "> 已经在晚上 8 点关闭。", "> ## 我的批注", "> 无法冒充个人记录。",
    ].join("\r\n"));
    expect(fishPassages(doc).map(({line, text}) => [line, text])).toEqual([
      [34, "晚上那条路还开着吗？"], [32, "500 米能走多久？"],
    ]);
  });

  it("does not claim that a fragment without a note heading belongs to the user", () => {
    expect(fishPassages(documentWindow("> 一条没有上下文的旧回复。"))).toEqual([]);
  });

  it("extracts a whole line within the current window without inventing a conclusion", () => {
    const line = "图书馆延长到22点，末班车却是20点10分。";
    const doc = documentWindow("调整后的部分服务时间。\n" + line + "\nhttps://example.org", false);
    expect(fishPassages(doc)[0]).toMatchObject({line: 32, text: line, label: "正文摘录"});
    expect(fishPassages({...doc, end_line: 31})).toHaveLength(1);
  });
});
