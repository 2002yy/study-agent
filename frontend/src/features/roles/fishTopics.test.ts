import { describe, expect, it } from "vitest";
import type { DocumentReading } from "../reading/readingApi";
import { fishPassages } from "./fishTopics";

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
