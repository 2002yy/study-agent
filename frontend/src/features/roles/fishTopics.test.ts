import { describe, expect, it } from "vitest";
import type { DocumentReading } from "../reading/readingApi";
import { discussionChoices, discussionHook, fishPassages, openers, repliesToOpener, suggestPremise } from "./fishTopics";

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
  it("offers missing premises for short follow-ups without suggesting unrelated or redundant context", () => {
    const history = ["哈哈哈我就是", "那十分钟现在还在替你还债呢。"];
    expect(suggestPremise(2, history, "其实我花了两个小时。")).toBe(true);
    expect(suggestPremise(2, [...history, "其实我花了两个小时。", "两小时，是连本带利。"], "多久能回本？")).toBe(true);
    expect(suggestPremise(2, [...history, "说正事，教我 Java", "学集合吧"], "为什么？")).toBe(false);
    expect(suggestPremise(2, history, "帮我查一下北京市两小时天气")).toBe(false);
    expect(suggestPremise(2, ["哈哈", "每天省两秒。"], "多久回本")).toBe(false);
    expect(suggestPremise(2, history, "每天省两秒？")).toBe(false);
    expect(suggestPremise(1, ["我也是", "那个‘什么都没有’就让人坐不住了。"], "为什么？")).toBe(true);
    expect(suggestPremise(3, ["哈哈", "你把它留给了片尾字幕。"], "我没用过")).toBe(true);
    expect(suggestPremise(0, ["哈哈", "动作快，心态慢。"], "练了一天呢")).toBe(true);
  });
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

describe("returning to a discussion", () => {
  const note = (name: string) => ({
    title: "讨论摘记 · " + name + " · 0123456789abcdef", source_path: name + ".md",
    document_id: name, revision_id: "rev", chunks: 1, file_type: "md", metadata: {},
    content_hash: "hash", evidence_status: "active" as const,
  });
  it("matches the selected topic against active titles, requiring a usable revision", () => {
    const notes = [note("配乐"), note("电影"), note("恐怖片"), note("速通"), note("攻略")];
    const choices = discussionChoices([...notes,
      {...note("恐怖片旧版"), evidence_status:"superseded"}, {...note("评论"), evidence_status:"excluded"},
      {...note("未确认"), evidence_status:undefined}, {...note("缺版本"), revision_id:""},
      {...note("空白"), chunks:0}, {...note("伪装"), title:"恐怖片.md"},
    ], 1);
    expect(choices.map(item => item.title)).toEqual(["恐怖片", "配乐", "电影", "速通", "攻略"]);
    expect(discussionChoices(notes, 0).map(item => item.title)).toEqual(["速通", "攻略", "配乐", "电影", "恐怖片"]);
  });
  it.each([
    ["下次试试从十亿个数里猜数字。", "十亿个数翻了一倍"],
    ["从128个数里用二分查找猜数字。", "128个数翻了一倍"],
    ["二分查找为什么是对数复杂度？", "从一百放大到一百万"],
    ["恐怖片里突然没有音乐就很吓人。", "门轴"],
    ["药水一直舍不得用。", "过了这关"],
    ["速通要怎么练跳跃？", "计时器"],
    ["脚本每天省了两秒。", "修一次脚本"],
  ])("grounds the new question in the selected excerpt %s", (text, detail) => {
    const [pick] = fishPassages(documentWindow("## 我的批注\n> " + text));
    const hook = discussionHook(pick);
    expect((hook?.aside ?? "") + hook?.question).toContain(detail);
    expect(discussionHook({...pick, label:"正文摘录"})).toBeUndefined();
  });
  it("does not fill in missing context from the old answer", () => {
    const [pick] = fishPassages(documentWindow("## 我的批注\n> 下次我也想试试看。\n## 助手回答（待核实）\n> 速通要多练跳跃。"));
    expect(discussionHook(pick)).toBeUndefined();
  });
});
