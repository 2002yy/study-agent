// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useUploadController } from "./uploadController";

const apiMocks = vi.hoisted(() => ({
  createRagWriteRun: vi.fn(),
  deleteKnowledgeDocument: vi.fn(),
  loadKnowledgeDocuments: vi.fn(),
  loadRagRun: vi.fn(),
}));
vi.mock("../../api", () => apiMocks);

const writeRun = {
  id: "rag_upload_1",
  kind: "upload" as const,
  status: "completed" as const,
  request: {},
  result: { documents: 1, chunks: 2, index_version: 3, stages: [] },
  error: "",
  index_version: 3,
  version: 2,
  created_at: "now",
  updated_at: "now",
};
const documents = {
  index_path: "rag.json",
  index_exists: true,
  index_version: 3,
  documents: [
    {
      document_id: "hash",
      title: "Doc",
      source_path: "doc.md",
      file_type: "md",
      content_hash: "hash",
      chunks: 2,
      metadata: {},
    },
  ],
  chunks: 2,
};

describe("useUploadController", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.loadKnowledgeDocuments.mockResolvedValue(documents);
  });

  it("always appends discussions and verifies the library even after rebuild was selected", async () => {
    apiMocks.createRagWriteRun.mockResolvedValue(writeRun);
    const { result } = renderHook(() =>
      useUploadController({ setActiveRunId: vi.fn(), setOperationError: vi.fn(), onChanged: vi.fn() }),
    );
    act(() => result.current.setMode("rebuild"));
    const file = new File(["draft"], "Doc.md");
    await act(async () => { await result.current.saveDiscussion(file); });
    expect(apiMocks.createRagWriteRun).toHaveBeenCalledWith([file], "upload");
    apiMocks.loadKnowledgeDocuments.mockResolvedValueOnce({ ...documents, documents: [] });
    await act(async () => { await expect(result.current.saveDiscussion(file)).rejects.toThrow("未能确认"); });
    expect(result.current.isUploading).toBe(false);
  });

  it("owns upload state, durable run id, and learner-facing readiness", async () => {
    apiMocks.createRagWriteRun.mockResolvedValue(writeRun);
    const setActiveRunId = vi.fn();
    const { result } = renderHook(() =>
      useUploadController({ setActiveRunId, setOperationError: vi.fn(), onChanged: vi.fn() }),
    );
    await act(async () => {
      await result.current.upload([new File(["doc"], "doc.md")]);
    });

    expect(setActiveRunId).toHaveBeenCalledWith("rag_upload_1");
    expect(result.current.flowPhase).toBe("ready");
    expect(result.current.status).toBe("1 份资料已准备好");
    expect(result.current.detail).toContain("索引版本 v3");
    expect(result.current.documents?.documents[0].document_id).toBe("hash");
  });

  it("deletes a document and refreshes the server list", async () => {
    apiMocks.deleteKnowledgeDocument.mockResolvedValue({ deleted_document_id: "hash" });
    const { result } = renderHook(() =>
      useUploadController({ setActiveRunId: vi.fn(), setOperationError: vi.fn(), onChanged: vi.fn() }),
    );
    await act(async () => {
      await result.current.removeDocument("hash");
    });
    expect(apiMocks.deleteKnowledgeDocument).toHaveBeenCalledWith("hash");
    expect(apiMocks.loadKnowledgeDocuments).toHaveBeenCalled();
  });

  it("keeps local readiness explicit when external embedding is blocked", async () => {
    apiMocks.createRagWriteRun.mockResolvedValue({
      ...writeRun,
      result: {
        ...writeRun.result,
        stages: [
          { name: "local", status: "completed" },
          {
            name: "vector",
            status: "blocked_by_policy",
            provider: "openai:text-embedding-3-small",
          },
          { name: "activation", status: "completed" },
        ],
      },
    });
    const { result } = renderHook(() =>
      useUploadController({
        setActiveRunId: vi.fn(),
        setOperationError: vi.fn(),
        onChanged: vi.fn(),
      }),
    );

    await act(async () => {
      await result.current.upload([new File(["doc"], "doc.md")]);
    });

    expect(result.current.flowPhase).toBe("ready");
    expect(result.current.status).toContain("外部增强已按策略阻止");
    expect(result.current.detail).toContain(
      "未向外部 provider openai:text-embedding-3-small 发送资料",
    );
  });
});
