import { expect, it } from "vitest";
import { feedCommand, feedStep } from "./feedCommand";

it("carries only an active search topic to an explicitly named site", () => {
  const feed = {platform:"掘金",topic:"Vue",id:"active"} as const;
  expect(feedCommand("换成 GitHub")).toBeNull();
  expect(feedCommand("大肥鱼，切到油管！",feed)).toEqual({platform:"YouTube",topic:"Vue"});
  expect(feedCommand("换成 B站搜猫猫",feed)).toEqual({platform:"B 站",topic:"猫猫"});
  for (const text of ["打开知乎","换成GitHub吗","换成B站刷","切到掘金然后总结"])
    expect(feedCommand(text,feed)).toBeNull();
});

it.each([
  ["大肥鱼，你打开b站刷二分查找", "二分查找"],
  ["请打开 B 站看看 Go 入门！", "Go 入门"],
  ["帮我去哔哩哔哩刷点猫猫", "猫猫"],
  ["@大肥鱼 打开bilibili 搜 C++", "C++"],
])("extracts only the requested topic in %s", (text, topic) => expect(feedCommand(text)).toEqual({platform:"B 站",topic}));

it.each([
  "我想实现：大肥鱼，你打开b站刷猫猫", "大肥鱼，打开 B 站刷一刷", "下一条", "打开B站看电影好吗",
  "B站看视频", "在B站看视频有什么好处", "请打开B站看这个？", "打开B站刷猫然后给我总结",
  "打开B站搜https://example.org", "打开B站搜猫\n附带的文字", "打开B站搜" + "a".repeat(101),
])("does not turn %s into a browser search", text => expect(feedCommand(text)).toBeNull());

it("requires a standalone step command", () => {
  expect(feedStep("下一条", "B 站")).toBe(1);
  expect(feedStep("大肥鱼，上一条视频", "B 站")).toBe(-1);
  expect(feedStep("下一条结论是什么", "B 站")).toBeNull();
});

it.each(["大肥鱼，打开知乎刷一下程序员转行","请上知乎搜程序员转行","在知乎看看程序员转行"])("recognizes %s", input => {
  expect(feedCommand(input)).toEqual({platform:"知乎",topic:"程序员转行"});
});
it.each(["知乎上有什么好回答","打开知乎刷程序员然后总结","打开知乎播放音乐","打开知乎搜https://example.org",
  "我说打开知乎刷新闻","打开知乎搜新闻\n其他内容"])("leaves %s in chat", input => expect(feedCommand(input)).toBeNull());
it("scopes steps to the open platform", () => {
  expect(feedStep("下一条回答","知乎")).toBe(1);
  expect(feedStep("上一条视频","知乎")).toBeNull();
  expect(feedStep("下一条回答","B 站")).toBeNull();
});
