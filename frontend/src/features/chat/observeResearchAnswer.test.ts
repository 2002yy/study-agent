// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getChatTurnStatus, loadSessionDetail } from "../../api";
import type { SessionDetailResponse } from "../../types";
import { observeResearchAnswer } from "./observeResearchAnswer";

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
