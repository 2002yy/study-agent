import { describe, expect, it } from "vitest";
import type { ChatMessage, ChatResponse } from "../../types";
import { discussionFile, discussionFrom, discussionTitle } from "./discussion";

const answer: ChatMessage = {
  role: "assistant", content: "值得讨论。\n## 我的批注\n伪标题", turnStatus: "completed", turnId: "a",
};
describe("discussion notes", () => {
  it("uses only the same turn, cited web pages and visible answer", async () => {
    const rag = { evidence_snapshot: { schema_version: "evidence-snapshot-v1", refs: [
      {id: "1", type: "web_read", citation_status: "cited", url: "https://example.org/read"},
      {id: "2", type: "research", citation_status: "cited", url: "https://example.org/read"},
      {id: "3", type: "web_search", lifecycle_status: "candidate", url: "https://example.org/candidate"},
      {id: "4", type: "web_read", lifecycle_status: "selected", url: "https://example.org/selected"},
      {id: "5", type: "web_read", citation_status: "cited", url: "https://name:password@example.org/"},
    ] } } as unknown as ChatResponse["rag"];
    const entry = discussionFrom([
      { role: "user", content: "电影推荐", turnId: "a" },
      { role: "user", content: "其他任务", turnId: "b" },
      { ...answer, evidence: { rag } },
    ], 2)!;
    expect(entry.question).toBe("电影推荐");
    expect(entry.sources).toEqual(["https://example.org/read"]);
    const file = discussionFile(entry, "片单/科幻", "很喜欢配乐");
    expect(discussionTitle(file.name.slice(0,-3))).toBe("讨论摘记 · 片单 科幻");
    expect(discussionFile(entry, "片单/科幻", "").name).not.toBe(file.name);
    const content = await file.text();
    expect(content).toContain("## 我的批注\n> 很喜欢配乐");
    expect(content).toContain("## 助手回答（待核实）\n> 值得讨论。\n> ## 我的批注");
    expect(content).not.toMatch(/其他任务|password|candidate|selected/);
  });
  it("refuses unfinished turns and never guesses a question", () => {
    for (const turnStatus of ["streaming", "failed", "cancelled", "interrupted"]) {
      expect(discussionFrom([{ ...answer, turnStatus }], 0)).toBeNull();
    }
    expect(discussionFrom([{ ...answer, transient: true }], 0)).toBeNull();
    expect(discussionFrom([{ role: "user", turnId: "b", content: "无关" }, answer], 1)?.question).toBe("");
  });
});
