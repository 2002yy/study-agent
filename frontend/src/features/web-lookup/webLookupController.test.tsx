// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { operationRegistry } from "../../app/operationRegistry";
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

    expect(apiMocks.cancelResearchRun).toHaveBeenCalledWith("web_lookup_1");
    expect(result.current.result?.status).toBe("cancelled");
    expect(result.current.useInChat).toBe(false);
  });
});
