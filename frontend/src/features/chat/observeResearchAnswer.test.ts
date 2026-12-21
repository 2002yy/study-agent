// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getChatTurnStatus, loadSessionDetail } from "../../api";
import type { SessionDetailResponse } from "../../types";
import { observeResearchAnswer, observeTurnStatus } from "./observeResearchAnswer";

vi.mock("../../api", () => ({ getChatTurnStatus: vi.fn(), loadSessionDetail: vi.fn() }));
const owner = { sessionId: "chat", turnId: "turn", operationId: "op" };
const done = { turn_id: "turn", operation_id: "op", status: "completed" };
const detail = { session_id: "chat", turns: [done] } as SessionDetailResponse;
const status = vi.mocked(getChatTurnStatus);
const load = vi.mocked(loadSessionDetail);

beforeEach(() => {
  vi.useFakeTimers();
  status.mockResolvedValue(done);
  load.mockResolvedValue(detail);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.resetAllMocks();
  vi.useRealTimers();
});

it("waits for a saved answer across offline and streaming states", async () => {
  status.mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ ...done, status: "streaming", assistant_message: "draft" });
  const settle = vi.fn();
  observeResearchAnswer(owner, new AbortController().signal, settle);
  await vi.advanceTimersByTimeAsync(0);
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(0);
  expect(load).not.toHaveBeenCalled();
  expect(settle).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(4000);
  window.dispatchEvent(new Event("online"));
  expect(status).toHaveBeenCalledTimes(3);
  expect(load).toHaveBeenCalledExactlyOnceWith("chat");
  expect(settle).toHaveBeenCalledExactlyOnceWith(detail);
});

it("ignores a late session response after navigating away", async () => {
  const controller = new AbortController();
  const settle = vi.fn();
  load.mockImplementationOnce(async () => {
    controller.abort();
    return detail;
  });
  observeResearchAnswer(owner, controller.signal, settle);
  await vi.advanceTimersByTimeAsync(5000);
  expect(load).toHaveBeenCalledOnce();
  expect(settle).not.toHaveBeenCalled();
});

it("does not read the transcript for a replacement operation", async () => {
  status.mockResolvedValue({ ...done, operation_id: "replacement" });
  const settle = vi.fn();
  observeResearchAnswer(owner, new AbortController().signal, settle);
  await vi.advanceTimersByTimeAsync(0);
  expect(load).not.toHaveBeenCalled();
  expect(settle).toHaveBeenCalledExactlyOnceWith(undefined);
});

it("rejects an answer from a different thread or a newer turn", async () => {
  for (const response of [
    { ...detail, session_id: "foreign" },
    { ...detail, turns: [{ ...done, turn_id: "next" }] },
  ]) {
    load.mockResolvedValueOnce(response as SessionDetailResponse);
    const settle = vi.fn();
    observeResearchAnswer(owner, new AbortController().signal, settle);
    await vi.advanceTimersByTimeAsync(0);
    expect(settle).toHaveBeenCalledExactlyOnceWith(undefined);
  }
});

it("retries a lost transcript read and refuses a replacement on the second read", async () => {
  load.mockRejectedValueOnce(new Error("connection lost")).mockResolvedValueOnce({
    ...detail, turns: [{ ...done, operation_id: "replacement" }],
  } as SessionDetailResponse);
  const settle = vi.fn();
  observeResearchAnswer(owner, new AbortController().signal, settle);
  await vi.advanceTimersByTimeAsync(0);
  expect(settle).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(10000);
  expect(load).toHaveBeenCalledTimes(2);
  expect(settle).toHaveBeenCalledExactlyOnceWith(undefined);
});

it("keeps one stop read in flight and discards a late reply after cancellation", async () => {
  let finish!: (value: typeof done) => void;
  status.mockImplementationOnce(() => new Promise<typeof done>(resolve => { finish = resolve; }));
  const controller = new AbortController();
  const settle = vi.fn();
  observeTurnStatus(owner, controller.signal, settle, vi.fn());
  await vi.advanceTimersByTimeAsync(6000);
  window.dispatchEvent(new Event("online"));
  expect(status).toHaveBeenCalledOnce();
  controller.abort();
  finish(done);
  await vi.advanceTimersByTimeAsync(5000);
  expect(settle).not.toHaveBeenCalled();
  expect(vi.getTimerCount()).toBe(0);
});

it("pauses passive reads in the background and restores the committed answer on return", async () => {
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const settle = vi.fn();
  status.mockResolvedValueOnce({ ...done, status: "streaming" });
  observeResearchAnswer(owner, new AbortController().signal, settle);
  await vi.advanceTimersByTimeAsync(0);
  visibility.mockReturnValue("hidden");
  document.dispatchEvent(new Event("visibilitychange"));
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(60_000);
  expect(status).toHaveBeenCalledOnce();
  expect(load).not.toHaveBeenCalled();
  visibility.mockReturnValue("visible");
  document.dispatchEvent(new Event("visibilitychange"));
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(0);
  expect(settle).toHaveBeenCalledExactlyOnceWith(detail);
  document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(60_000);
  expect(status).toHaveBeenCalledTimes(2);
  expect(vi.getTimerCount()).toBe(0);
});

it("does not rearm a background timer when an outstanding read fails after hiding", async () => {
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const controller = new AbortController();
  let rejectRead!: (reason: Error) => void;
  status.mockReturnValueOnce(new Promise((_, reject) => { rejectRead = reject; }));
  observeResearchAnswer(owner, controller.signal, vi.fn());
  visibility.mockReturnValue("hidden");
  document.dispatchEvent(new Event("visibilitychange"));
  rejectRead(new Error("offline"));
  await vi.advanceTimersByTimeAsync(0);
  expect(vi.getTimerCount()).toBe(0);
  controller.abort();
  visibility.mockReturnValue("visible");
  document.dispatchEvent(new Event("visibilitychange"));
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(30_000);
  expect(status).toHaveBeenCalledOnce();
});

it("shows slow cancellation once and waits for the saved text even in the background", async () => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  const slow = vi.fn();
  const settle = vi.fn();
  status.mockResolvedValue({ ...done, status: "streaming", cancel_requested_at: "now" });
  observeTurnStatus(owner, new AbortController().signal, settle, slow);
  await vi.advanceTimersByTimeAsync(5000);
  expect(slow).toHaveBeenCalledOnce();
  expect(settle).not.toHaveBeenCalled();
  status.mockResolvedValue({ ...done, status: "interrupted", assistant_message: "saved" });
  await vi.advanceTimersByTimeAsync(500);
  expect(settle).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ assistant_message: "saved" }));
  expect(vi.getTimerCount()).toBe(0);
});
