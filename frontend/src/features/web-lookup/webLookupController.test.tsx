// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useWebLookupController } from "./webLookupController";

const apiMocks = vi.hoisted(() => ({
  retryResearchRun: vi.fn(),
  resumeResearchRun: vi.fn(),
  cancelResearchRun: vi.fn(),
  loadResearchRun: vi.fn(),
  steerResearchRun: vi.fn(),
}));

vi.mock("./researchApi", () => apiMocks);

function runPayload(overrides: Record<string, unknown> = {}) {
  return {
    run_id: "web_lookup_1",
    query_text: "Python docs",
    news_items: [{ title: "Python" }],
    source_block: "source",
    warnings: [],
    status: "completed",
    stage: "completed",
    research_context: {},
    query_attempts: [{ status: "found" }],
    selected_sources: [
      {
        item: { title: "Python", url: "https://python.org/doc" },
        assessment: { url: "https://python.org/doc", worth_reading: true },
      },
    ],
    rejected_sources: [],
    provider_status: "found",
    stop_reason: "sources_read",
    answer_confidence: "medium",
    error: "",
    max_items: 8,
    version: 1,
    created_at: "2026-07-13T00:00:00+00:00",
    updated_at: "2026-07-13T00:00:01+00:00",
    completed_at: "2026-07-13T00:00:01+00:00",
    ...overrides,
  };
}

describe("useWebLookupController", () => {
  beforeEach(() => { vi.resetAllMocks(); });
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

  const options = {
    query: "", setOperationError: vi.fn(), activeRunId: "web_lookup_1",
    activeThreadId: "thread-a", setActiveRunId: vi.fn(),
  };

  it("observes the live owner through a transient network error without auto-selecting or writing", async () => {
    vi.useFakeTimers();
    apiMocks.loadResearchRun
      .mockResolvedValueOnce(runPayload({ status: "running", can_resume: false }))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(runPayload({ version: 2, owner_thread_id: "thread-a" }));
    const { result, rerender, unmount } = renderHook(
      (activeThreadId: string) => useWebLookupController({ ...options, activeThreadId }),
      { initialProps: "thread-a" },
    );
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(result.current.canResume).toBe(false);
    await act(async () => { await result.current.resume(); await vi.advanceTimersByTimeAsync(10000); });
    expect(result.current.result?.status).toBe("completed");
    expect(apiMocks.loadResearchRun).toHaveBeenCalledTimes(3);
    expect(apiMocks.resumeResearchRun).not.toHaveBeenCalled();
    expect(apiMocks.retryResearchRun).not.toHaveBeenCalled();
    expect(options.setOperationError).not.toHaveBeenCalled();
    expect(result.current.useInChat).toBe(false);
    act(() => result.current.setUseInChat(true));
    expect(result.current.useInChat).toBe(true);
    apiMocks.loadResearchRun.mockResolvedValue(runPayload({ owner_thread_id: "thread-a" }));
    await act(async () => rerender("thread-b"));
    expect(result.current.result).toBeNull();
    expect(result.current.useInChat).toBe(false);
    unmount();
  });

  it("reconnects after an extended outage without replaying any write or polling a terminal run", async () => {
    vi.useFakeTimers();
    apiMocks.loadResearchRun.mockRejectedValue(new Error("offline"));
    const { result, unmount } = renderHook(() => useWebLookupController(options));
    await act(async () => { await vi.advanceTimersByTimeAsync(12000); });
    expect(result.current.reconnecting).toBe(true);
    apiMocks.loadResearchRun.mockResolvedValue(runPayload());
    await act(async () => { window.dispatchEvent(new Event("online")); });
    expect(result.current.reconnecting).toBe(false);
    expect(result.current.result?.status).toBe("completed");
    const reads = apiMocks.loadResearchRun.mock.calls.length;
    await act(async () => {
      window.dispatchEvent(new Event("online"));
      await vi.advanceTimersByTimeAsync(60000);
    });
    expect(apiMocks.loadResearchRun).toHaveBeenCalledTimes(reads);
    expect(apiMocks.resumeResearchRun).not.toHaveBeenCalled();
    expect(result.current.useInChat).toBe(false);
    unmount();
  });

  it("does not poll alongside the chat stream or apply an old read after switching tasks", async () => {
    let resolveOld!: (value: unknown) => void;
    apiMocks.loadResearchRun
      .mockReturnValueOnce(new Promise(resolve => { resolveOld = resolve; }))
      .mockResolvedValueOnce(runPayload({ run_id: "second", status: "running", can_resume: true }));
    const { result, rerender, unmount } = renderHook(
      (props: { streaming: boolean; activeRunId: string }) => useWebLookupController({ ...options, ...props }),
      { initialProps: { streaming: true, activeRunId: "web_lookup_1" } },
    );
    expect(apiMocks.loadResearchRun).not.toHaveBeenCalled();
    act(() => result.current.refreshRun("web_lookup_1"));
    const signal = apiMocks.loadResearchRun.mock.calls[0][1].signal;
    await act(async () => rerender({ streaming: false, activeRunId: "second" }));
    expect(signal.aborted).toBe(true);
    await act(async () => resolveOld(runPayload()));
    expect(result.current.result?.run_id).toBe("second");
    expect(result.current.canResume).toBe(true);
    expect(result.current.useInChat).toBe(false);
    expect(options.setActiveRunId).not.toHaveBeenCalled();
    unmount();
  });

  it("keeps the initial snapshot, pauses hidden retries and wakes only the current run", async () => {
    vi.useFakeTimers();
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    apiMocks.loadResearchRun
      .mockResolvedValueOnce(runPayload({ status: "running" }))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(runPayload({ run_id: "second", version: 2 }));
    const { result, rerender, unmount } = renderHook(
      (activeRunId: string) => useWebLookupController({ ...options, activeRunId }),
      { initialProps: "web_lookup_1" },
    );
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(result.current.result?.status).toBe("running");
    expect(apiMocks.loadResearchRun).toHaveBeenCalledOnce();
    await act(async () => rerender("second"));
    await act(async () => {
      window.dispatchEvent(new Event("online"));
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(apiMocks.loadResearchRun).toHaveBeenCalledTimes(2);
    visibility.mockReturnValue("visible");
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(result.current.result?.run_id).toBe("second");
    expect(result.current.useInChat).toBe(false);
    unmount();
    document.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(apiMocks.loadResearchRun.mock.calls.map(([id]) => id)).toEqual(["web_lookup_1", "second", "second"]);
  });

  it("sends server cancellation before invalidating the browser request", async () => {
    apiMocks.loadResearchRun.mockResolvedValue(
      runPayload({ status: "running", stage: "reading", active_operation_id: "op_1" }),
    );
    apiMocks.cancelResearchRun.mockResolvedValue(
      runPayload({ status: "cancelled", stage: "cancelled", provider_status: "partial" }),
    );

    const { result } = renderHook(() =>
      useWebLookupController({
        query: "Python docs",
        setOperationError: vi.fn(),
        activeRunId: "web_lookup_1",
        setActiveRunId: vi.fn(),
      }),
    );

    await act(async () => {
      await Promise.resolve();
    });
    await act(async () => {
      result.current.cancel();
      await Promise.resolve();
    });

    expect(apiMocks.cancelResearchRun).toHaveBeenCalledWith("web_lookup_1", { operationId: "op_1" });
    expect(result.current.result?.status).toBe("cancelled");
    expect(result.current.useInChat).toBe(false);
  });
});
