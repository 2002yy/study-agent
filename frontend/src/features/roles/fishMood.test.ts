import { describe, expect, it } from "vitest";
import type { ChatMessage, ChatResearchProgress } from "../../types";
import { fishExpressions, fishMoodFor } from "./fishMood";

const answer: ChatMessage = { role: "assistant", avatarRole: "dafeiyu", content: "搞定了！" };
const reading: ChatResearchProgress = {
  run_id: "r", status: "running", stage: "reading", provider_status: "ok", error: "", stop_reason: "",
  query_attempt_count: 1, selected_source_count: 2, version: 2,
};

describe("fish expressions", () => {
  it.each(fishExpressions)("uses $label with its example", ({ line, id }) => {
    expect(fishMoodFor({ ...answer, content: line }, id === "studying", id === "studying" ? reading : null)).toBe(id);
  });
  it.each([
    ["太好了，终于跑通了！", "proud"], ["**过关了**。", "proud"],
    ["我刚才说反了，应该先更新左边界。", "sheepish"], ["我把两列看反了。", "sheepish"],
    ["我发现了一个有趣的细节。", "discovery"],
    ["哦，那是我看岔了——镜子里是他自己的手。", "sheepish"],
    ["行，是我看反了，8 排 6 座。", "sheepish"],
    ["我把预约键当成下载键了。", "sheepish"],
    ["是我把“预约”看成了“下载”。", "sheepish"],
    ["灯是你关的。行，这波算我猜中，删灯的手是你动的。", "proud"],
    ["路径那一下猜中了，得意一下。不过重开三次是你自己验的。", "proud"],
    ["这回我猜中在落盘那一点上。", "proud"],
  ])("responds to %s", (content, expected) => {
    expect(fishMoodFor({ ...answer, content }, false)).toBe(expected);
  });
  it.each(["我没看错。", "你算错了。", "搞定了吗？", "终于跑通了？", "你说我看错了。", "我说错了这几个字吗？", "我看错了才怪。", "没想到，失败了。",
    "我把你当成朋友了。", "咦，文件怎么没了。", "我把它当成书签用了。", "你猜中了，真厉害。", "你猜中了，得意一下。", "咦，你确定？", "我猜中了吗？",
    "他在说“好。行，这波算我猜中。”", "“不可能。行，这波算我猜中。”", "先等等。再看看。这回我猜中了。", "我看岔了，误删的文件无法恢复。",
    "> 搞定了！", "“我算错了”", "我算错了吗？", "示例：\n搞定了！", "这个工具执行成功。", "可以的。"])(
    "keeps a neutral face for %s", content => {
      expect(fishMoodFor({ ...answer, content }, false)).toBeUndefined();
    });
  it.each(["请原样输出", "帮我写一句回复", "别拿这件事开玩笑", "根本没做备份。"])(
    "does not act out the text when the user says %s", question => {
      expect(fishMoodFor({ ...answer, content: "是我看岔了。" }, false, null, question)).toBeUndefined();
    });
  it.each([
    ["图里所有人都在给冠军拍照，唯独冠军举起相机拍观众。说说你发现的有趣细节，一句话。",
      "冠军拍下的不是领奖台，而是那些正把他框进镜头的人——镜头对调，主角和观众的身份瞬间互换。"],
    ["全班都交卷了，只剩老师还在答题。你觉得这个梗好笑在哪里？一句话。",
      "卷子本来就是老师出的，现在却要跟学生一起“答题”，交卷顺序一颠倒，老师成了最后那个被考试的人。"],
    ["这张合照有什么好玩的？", "看右下角。原来负责拍照的人也在水壶的倒影里。"],
    ["快看窗台上的花。", "咦，昨天还合着的花苞竟然开了。"],
    ["仔细看，发现什么没有？", "最妙的是，钟摆停了，影子还在走。"],
  ])("notices a detail without requiring a catchphrase in %s", (question, content) => {
    expect(fishMoodFor({ ...answer, content }, false, null, question)).toBe("discovery");
  });
  it.each([
    ["有什么有趣的细节？", "我没看清。"],
    ["这个梗怎么理解？", "有人说“两个角色互换了”。"],
    ["我要怎么改？", "把两个参数的位置互换。"],
    ["你觉得这张图好玩吗？", "看不清，也许是两个人的身份互换了。"],
    ["照片里有什么有趣的细节？", "应该是两个孩子的位置对调了吧。"],
    ["有什么有趣的细节？", "重试还是失败了。原来文件已经损坏。"],
    ["别开玩笑，今天家里出事了。", "咦，原来你在这里。"],
    ["我家猫走丢了。", "咦，原来它跑出门了。"],
    ["怎么回事？", "咦，我还以为已经修好了。"],
    ["在吗", "咦，你也在。"],
    ["哦", "咦，原来如此。"],
    ["这是个有趣的细节。", "原来是这样。"],
    ["你看到了什么？", "咦，原来是这样。你确定吗？"],
    ["新闻里说了什么？", "我发现一个有趣的细节，但还没核实。"],
    ["这段话有点意思。", "有个细节很有意思。可惜后来出了事故。"],
    ["随便聊聊", "咦，可能只是我记错了。"],
  ])("stays neutral for %s / %s", (question, content) => {
    expect(fishMoodFor({ ...answer, content }, false, null, question)).toBeUndefined();
  });
  it("only studies while actively researching, never guesses from a streaming sentence", () => {
    expect(fishMoodFor(answer, true)).toBeUndefined();
    expect(fishMoodFor(answer, true, reading)).toBe("studying");
    expect(fishMoodFor({ ...answer, turnStatus: "streaming" }, false, reading)).toBeUndefined();
    expect(fishMoodFor({ ...answer, turnStatus: "completed" }, true, { ...reading, status: "completed" })).toBe("proud");
    for (const status of ["partial", "failed", "cancelled"] as const) {
      expect(fishMoodFor(answer, false, { ...reading, status })).toBeUndefined();
    }
    for (const patch of [{ role: "user" }, { role: "system" }, { turnStatus: "interrupted" }, { transient: true },
      { turnStatus: "failed" }, { turnStatus: "cancelled" }, { cancelNotice: "正在停止" }] as const) {
      expect(fishMoodFor({ ...answer, ...patch }, false)).toBeUndefined();
      expect(fishMoodFor({ ...answer, ...patch }, true, reading)).toBeUndefined();
    }
  });
});
