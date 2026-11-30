import { humanizeUiError } from "../../utils/uiLabels";
import { useEffect, useState } from "react";

import { operationRegistry } from "../../app/operationRegistry";
import {
  cancelResearchRun,
  loadResearchRun,
  resumeResearchRun,
  retryResearchRun,
  type ResearchLookupResponse,
} from "./researchApi";

type WebLookupControllerOptions = {
  query: string;
  setOperationError: (message: string) => void;
  activeRunId?: string;
  setActiveRunId: (runId?: string) => void;
  activeThreadId?: string;
};

function isUsable(response: ResearchLookupResponse): boolean {
  return (
    response.status === "completed" &&
    response.provider_status === "found" &&
    response.news_items.length > 0 &&
    response.selected_sources.length > 0 &&
    Boolean(response.source_block.trim())
  );
}

function isRetryable(response: ResearchLookupResponse | null): boolean {
  if (!response) return false;
  if (["failed", "cancelled", "partial"].includes(response.status)) return true;
  return response.status === "completed" && ["empty", "partial", "insufficient"].includes(response.provider_status);
}

function isResumable(response: ResearchLookupResponse | null): boolean {
  return Boolean(response && ["pending", "running"].includes(response.status));
}

export function useWebLookupController(options: WebLookupControllerOptions) {
  const [result, setResult] = useState<ResearchLookupResponse | null>(null);
  const [useInChat, setUseInChat] = useState(false);
  const [isBusy, setIsBusy] = useState(false);

  const runOperation = async (
    task: (signal: AbortSignal) => Promise<ResearchLookupResponse>,
    errorPrefix: string,
  ) => {
    const operation = operationRegistry.start("web_lookup");
    setIsBusy(true);
    options.setOperationError("");
    try {
      const response = await task(operation.controller.signal);
      if (!operationRegistry.isCurrent(operation.operationId, operation.generationId)) return;
      setResult(response);
      options.setActiveRunId(response.run_id);
      setUseInChat(isUsable(response));
      if (response.status === "failed") {
        options.setOperationError(
          humanizeUiError(response.error, "本次研究未能完成，请稍后重试。"),
        );
      }
    } catch (error) {
      if (
        !operationRegistry.isCurrent(operation.operationId, operation.generationId) ||
        (error instanceof DOMException && error.name === "AbortError")
      ) return;
      options.setOperationError(
        humanizeUiError(error, `${errorPrefix}，请稍后重试。`),
      );
    } finally {
      if (operationRegistry.isCurrent(operation.operationId, operation.generationId)) {
        setIsBusy(false);
      }
      operationRegistry.complete(operation.operationId);
    }
  };

  const retry = async () => {
    const runId = result?.run_id ?? options.activeRunId;
    if (!runId || isBusy) return;
    await runOperation(
      (signal) => retryResearchRun(runId, { signal }),
      "联网研究重试失败",
    );
  };

  const resume = async () => {
    const runId = result?.run_id ?? options.activeRunId;
    if (!runId || isBusy) return;
    await runOperation(
      (signal) => resumeResearchRun(runId, { signal }),
      "联网研究恢复失败",
    );
  };

  useEffect(() => {
    if (!options.activeRunId || options.activeRunId === result?.run_id) return;
    let active = true;
    void loadResearchRun(options.activeRunId)
      .then((response) => {
        if (active) {
          setResult(response);
          // A restored durable run remains visible, but using it in chat is a
          // one-shot user choice and must not be inherited across reloads or sessions.
          setUseInChat(false);
        }
      })
      .catch((error) => {
        if (active) {
          options.setOperationError(
            humanizeUiError(error, "联网结果恢复失败，请稍后重试。"),
          );
          options.setActiveRunId(undefined);
        }
      });
    return () => {
      active = false;
    };
  }, [options.activeRunId, result?.run_id]);

  const cancel = () => {
    const runId = result?.run_id ?? options.activeRunId;
    if (!runId) return;

    options.setOperationError("");
    setUseInChat(false);
    setIsBusy(true);
    const cancellation = cancelResearchRun(runId);
    operationRegistry.abort("web_lookup");

    void cancellation
      .then((response) => {
        setResult(response);
        setUseInChat(false);
        options.setActiveRunId(response.run_id);
      })
      .catch((error) => {
        options.setOperationError(
          humanizeUiError(error, "停止联网研究失败，请稍后重试。"),
        );
      })
      .finally(() => {
        setIsBusy(false);
      });
  };

  const refreshRun = async (runId: string) => {
    try {
      const response = await loadResearchRun(runId);
      setResult(response);
      setUseInChat(isUsable(response));
      options.setActiveRunId(response.run_id);
    } catch (error) {
      options.setOperationError(
        humanizeUiError(error, "联网研究状态刷新失败，请稍后重试。"),
      );
    }
  };

  return {
    result,
    useInChat,
    setUseInChat,
    isBusy,
    canRetry: isRetryable(result),
    canResume: isResumable(result),
    retry,
    resume,
    cancel,
    refreshRun,
  };
}
