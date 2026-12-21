import { describe, expect, it } from "vitest";
import type { ChatMessage, ChatResponse } from "../../types";
import { parseVideoLine, videoLine, videoReviewDraft, type VideoExcerpt } from "./videoNote";
import { discussionFile, discussionFrom, discussionTitle } from "./discussion";

const answer: ChatMessage = {
  role: "assistant", content: "值得讨论。\n## 我的批注\n伪标题", turnStatus: "completed", turnId: "a",
};
describe("discussion notes", () => {
  it("uses only the same turn, cited web pages and visible answer", async () => {
    const privateSource = new URL("https://example.org/private");
    privateSource.username = "example";
    privateSource.password = "fixture";
    const rag = { evidence_snapshot: { schema_version: "evidence-snapshot-v1", refs: [
      {id: "1", type: "web_read", citation_status: "cited", url: "https://example.org/read"},
      {id: "2", type: "research", citation_status: "cited", url: "https://example.org/read"},
      {id: "3", type: "web_search", lifecycle_status: "candidate", url: "https://example.org/candidate"},
      {id: "4", type: "web_read", lifecycle_status: "selected", url: "https://example.org/selected"},
      {id: "5", type: "web_read", citation_status: "cited", url: privateSource.href},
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

describe("time-linked research notes", () => {
  const clip: VideoExcerpt = { kind:"visual", times:[20.52,19.8], url:"https://www.bilibili.com/video/BV1Va4y167wd?p=2",
    text:"角色从平台左侧移向右侧\n## 我的批注", uncertainty:"无法确认按键" };

  it("preserves discrete times, scope, and a clean draft without copying the old answer", async () => {
    const line = videoLine(clip);
    const entry = discussionFrom([answer], 0)!;
    expect(await discussionFile(entry, "动作复盘", "").text()).not.toContain("视频线索");
    const note = await discussionFile(entry, "动作复盘", "明天再试", [line]).text();
    expect(note).toContain("视频线索（待复核）\n画面采样 ｜ 19.8、20.52 秒");
    expect(note).toContain("仅采样帧，无法确认按键");
    expect(line).not.toContain("\n");
    expect(parseVideoLine(line)?.href).toBe(clip.url + "&t=18");
    expect(videoReviewDraft(line)).toContain(clip.url);
    expect(videoReviewDraft(line)).not.toMatch(/值得讨论|明天再试/);
    expect(videoLine({...clip, uncertainty:""})).toBe("");
    expect(videoLine({...clip, times:[NaN]})).toBe("");
    expect(parseVideoLine(videoLine({...clip, times:[1]}))?.question).toContain("前后一秒");
  });

  it("looks just before a visual change without moving the observed times or a speech link", () => {
    const visual = videoLine({...clip, times:[5,12]});
    expect(parseVideoLine(visual)?.href).toBe(clip.url + "&t=4");
    expect(videoReviewDraft(visual)).toContain("5、12 秒");
    expect(videoReviewDraft(visual)).toContain("从约 4 秒开始看");
    expect(parseVideoLine(videoLine({...clip, times:[0.5]}))?.start).toBe(0);
    const speech = videoLine({...clip, kind:"subtitle", times:[5,12]});
    expect(parseVideoLine(speech)?.href).toBe(clip.url + "&t=5");
    expect(videoReviewDraft(speech)).not.toContain("从约 4 秒");
  });

  it("keeps quoted or modified text from promoting arbitrary URLs to a review target", () => {
    const line = videoLine({...clip, kind:"asr", text:"去 https://other.example/path 看看"});
    expect(videoReviewDraft(line)).not.toContain("other.example");
    expect(parseVideoLine(line)?.label).toBe("语音转写");
    for (const invalid of ["> " + line, line.replace("bilibili.com", "bilibili.com.example.org"),
      line.replace("19.8–20.52", "25–20"), line.replace("?p=2", "?p=2&token=secret")]) {
      expect(parseVideoLine(invalid)).toBeNull();
      expect(videoReviewDraft(invalid)).toBe("");
    }
  });
});
