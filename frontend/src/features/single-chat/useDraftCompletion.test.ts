// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { completeDraft } from "../../api";
import { localSuffix, useDraftCompletion } from "./useDraftCompletion";
import type { ChatMessage } from "../../types";

vi.mock("../../api", () => ({completeDraft: vi.fn()}));
afterEach(() => { cleanup(); vi.useRealTimers(); vi.resetAllMocks(); });
const messages: ChatMessage[] = [
  {role:"user", content:"麻烦你看看这里的私密材料"},
  {role:"assistant", content:"方案设计", turnId:"t", turnStatus:"completed"},
];

it("uses the user's phrasing with the latest topic without replaying the original message", () => {
  expect(localSuffix("麻烦你", messages)).toBe("继续设计");
  expect(localSuffix("麻烦你看看", messages)).toBe("");
  expect(localSuffix("麻烦你", messages.slice(1))).toBe("");
});

it.each([
  ["学习边界条件", "每轮缩小搜索区间。", "区间变化"],
  ["数值求根", "不断收缩区间直到达到精度要求。", "区间变化"],
  ["我的程序报错", "修改下面的代码。", "验证"],
  ["比较一下", "这两种方案成本不同。", "需求"],
  ["这项研究呢", "有实验数据。", "原始数据"],
])("uses both the last question and answer for %s", (question, answer, expected) => {
  const pair: ChatMessage[] = [{role:"user",content:question},{role:"assistant",content:answer}];
  const full = localSuffix("", pair);
  expect(full).toContain(expected);
  expect(localSuffix(full.slice(0, 3), pair)).toBe(full.slice(3));
});

it("waits for completion, ranks without typing, and ignores late results after Escape", async () => {
  vi.useFakeTimers();
  const api = vi.mocked(completeDraft);
  let release!: (response: {available:boolean; suffix:string; candidates:string[]}) => void;
  api.mockImplementationOnce(() => new Promise(resolve => {release = resolve;}))
    .mockResolvedValue({available:true, suffix:"", candidates:["可以画图吗？","为什么要这样设计？"]});
  const {result, rerender} = renderHook(({status, turn}) =>
    useDraftCompletion("", [messages[0], {...messages[1], turnStatus:status, turnId:turn}], "s", true),
    {initialProps:{status:"streaming", turn:"t"}});
  act(() => result.current.toggle(true));
  const wait = () => act(async () => {await vi.advanceTimersByTimeAsync(700);});
  await wait();
  expect(result.current.suffix).toBe("");
  expect(api).not.toHaveBeenCalled();
  rerender({status:"completed", turn:"t"});
  expect(result.current.suffix).toBe("麻烦你继续设计");
  await wait();
  expect(api.mock.calls[0].slice(0,4)).toEqual(["s","t","",1]);
  act(() => result.current.escape());
  await act(async () => release({available:true, suffix:"", candidates:["过期的预测"]}));
  expect(result.current.suffix).toBe("");
  rerender({status:"interrupted", turn:"next"});
  await wait();
  expect(result.current.suffix).toBe("");
  rerender({status:"completed", turn:"next"});
  await wait();
  expect(result.current.suffix).toBe("可以画图吗？");
  expect(api).toHaveBeenCalledTimes(2);
});

it("never posts before consent, cancels obsolete drafts and caps sends across edits", async () => {
  vi.useFakeTimers();
  const api = vi.mocked(completeDraft);
  let release!: (response: {available:boolean; suffix:string}) => void;
  api.mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockResolvedValue({available:true, suffix:"怎么处理？"});
  const {result, rerender} = renderHook(({value, session}) =>
    useDraftCompletion(value, messages, session, true), {initialProps:{value:"", session:"s"}});
  const edit = (value:string) => {
    rerender({value, session:"s"});
    const field = document.createElement("textarea");
    field.value = value;
    act(() => result.current.edit(field));
  };
  const wait = (ms:number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
  edit("这里的限制");
  await wait(700);
  act(() => result.current.toggle(true));
  edit("能不能举");
  await wait(700);
  edit("我的密码是");
  await wait(700);
  edit("这里的约束");
  await wait(599);
  expect(api).not.toHaveBeenCalled();
  await wait(1);
  edit("这个问题");
  expect(api.mock.calls[0][4].aborted).toBe(true);
  await act(async () => release({available:true, suffix:"过期"}));
  expect(result.current.suffix).toBe("");
  await wait(600);
  expect(result.current.suffix).toBe("怎么处理？");
  edit("这个问题怎么");
  expect(result.current.suffix).toBe("处理？");
  edit("换一个方向");
  await wait(800);
  expect(api).toHaveBeenCalledTimes(2);
  rerender({value:"这个问题", session:"other"});
  expect(result.current.remote).toBe(false);
  expect(result.current.suffix).toBe("");
});
