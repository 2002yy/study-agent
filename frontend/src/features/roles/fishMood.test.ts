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
