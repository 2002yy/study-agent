import { expect, it } from "vitest";
import { biliStep, biliTopic } from "./bilibili";

it.each([
  ["大肥鱼，你打开b站刷二分查找", "二分查找"],
  ["请打开 B 站看看 Go 入门！", "Go 入门"],
  ["帮我去哔哩哔哩刷点猫猫", "猫猫"],
  ["@大肥鱼 打开bilibili 搜 C++", "C++"],
])("extracts only the requested topic in %s", (text, topic) => expect(biliTopic(text)).toBe(topic));

it.each([
  "我想实现：大肥鱼，你打开b站刷猫猫", "大肥鱼，打开 B 站刷一刷", "下一条", "打开B站看电影好吗",
  "B站看视频", "在B站看视频有什么好处", "请打开B站看这个？", "打开B站刷猫然后给我总结",
  "打开B站搜https://example.org", "打开B站搜猫\n附带的文字", "打开B站搜" + "a".repeat(101),
])("does not turn %s into a browser search", text => expect(biliTopic(text)).toBeNull());

it("requires a standalone step command", () => {
  expect(biliStep("下一条")).toBe(1);
  expect(biliStep("大肥鱼，上一条视频")).toBe(-1);
  expect(biliStep("下一条结论是什么")).toBeNull();
});
