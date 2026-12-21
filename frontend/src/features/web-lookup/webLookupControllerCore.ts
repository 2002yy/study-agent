import { humanizeUiError } from "../../utils/uiLabels";
import { useCallback, useEffect, useRef, useState, type SetStateAction } from "react";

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
  streaming?: boolean;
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

function inFlight(response: ResearchLookupResponse): boolean {
  return response.status === "pending" || response.status === "running";
}

export function useWebLookupController(options: WebLookupControllerOptions) {
  const { activeRunId, activeThreadId, streaming } = options;
  const [snapshot, setSnapshot] = useState<ResearchLookupResponse | null>(null);
  const result = snapshot && snapshot.run_id === activeRunId &&
    (!snapshot.owner_thread_id || snapshot.owner_thread_id === activeThreadId) ? snapshot : null;
  const [selectedId, setSelectedId] = useState<string>();
  const setUseInChat = useCallback((value: SetStateAction<boolean>) => {
    setSelectedId(previous => {
      const enabled = typeof value === "function" ? value(Boolean(previous && previous === activeRunId)) : value;
      return enabled ? activeRunId : undefined;
    });
  }, [activeRunId]);
  const [isBusy, setIsBusy] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const [refresh, setRefresh] = useState<{ runId: string }>();
  const refreshRun = useCallback((runId: string) => setRefresh({ runId }), []);
  const handled = useRef<typeof refresh>(undefined);
  const [reconnect, setReconnect] = useState(0);
  const [reconnecting, setReconnecting] = useState(false);

  useEffect(() => {
    const fromStream = refresh !== handled.current && refresh?.runId === activeRunId;
    // Consume the stream notification even if navigation aborts this read.
    // Revisiting the thread later must not reactivate the one-shot selection.
    handled.current = refresh;
    setReconnecting(false);
    if (!activeRunId || (streaming && !fromStream)) return;
    const controller = new AbortController();
    reader.current = controller;
    const { signal } = controller;
    let timer: number | undefined;
    let failures = 0;
    let lastRead: ResearchLookupResponse | undefined;
    let delay = 1500;
    let reading = false;
    // Reconnecting observes the existing owner. It never posts a new operation.
    const read = async () => {
      if (reading || signal.aborted) return;
      reading = true;
      window.clearTimeout(timer);
      try {
        const response = await loadResearchRun(activeRunId, { signal, previous: lastRead });
        if (signal.aborted) return;
        if (response.run_id !== activeRunId || (response.owner_thread_id && response.owner_thread_id !== activeThreadId)) {
          window.removeEventListener("online", read);
          return;
        }
        setReconnecting(false);
        failures = 0;
        if (lastRead?.version !== response.version || response.can_resume || !inFlight(response)) {
          setSnapshot(previous => previous?.run_id === activeRunId && previous.version > response.version
            ? previous : response);
        }
        if (inFlight(response) && !response.can_resume) {
          delay = lastRead?.version === response.version ? Math.min(6000, delay * 2) : 1500;
          lastRead = response;
          timer = window.setTimeout(read, delay);
          return;
        }
        // A passive restore must never attach evidence to the next question.
        window.removeEventListener("online", read);
        setSelectedId(fromStream && isUsable(response) ? activeRunId : undefined);
      } catch (error) {
        if (signal.aborted) return;
        if (!(error instanceof Error && /^(401|403|404)\b/.test(error.message))) {
          failures++;
          if (failures >= 2) setReconnecting(true);
          timer = window.setTimeout(read, Math.min(30000, 1000 * 2 ** (failures - 1)));
          return;
        }
        window.removeEventListener("online", read);
        setReconnecting(false);
        setSnapshot(null);
        options.setOperationError(humanizeUiError(error, "联网结果恢复失败，请稍后刷新。"));
      } finally {
        reading = false;
      }
    };
    window.addEventListener("online", read);
    void read();
    return () => {
      controller.abort();
      reader.current = null;
      window.removeEventListener("online", read);
      window.clearTimeout(timer);
    };
  }, [activeRunId, activeThreadId, refresh, streaming, reconnect]);

  useEffect(() => {
    setSelectedId(undefined);
    setIsBusy(false);
    return () => operationRegistry.invalidate("web_lookup");
  }, [activeRunId, activeThreadId]);

  const runOperation = async (
    task: (signal: AbortSignal) => Promise<ResearchLookupResponse>,
    errorPrefix: string,
  ) => {
    const operation = operationRegistry.start("web_lookup");
    reader.current?.abort();
    setIsBusy(true);
    options.setOperationError("");
    try {
      const response = await task(operation.controller.signal);
      if (!operationRegistry.isCurrent(operation.operationId, operation.generationId)) return;
      setSnapshot(response);
      if (inFlight(response)) refreshRun(response.run_id);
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
    const runId = result?.run_id;
    if (!runId || isBusy || !isRetryable(result)) return;
    await runOperation(
      (signal) => retryResearchRun(runId, { signal }),
      "联网研究重试失败",
    );
  };

  const resume = async () => {
    const runId = result?.run_id;
    if (!runId || isBusy || !result.can_resume) return;
    await runOperation(
      (signal) => resumeResearchRun(runId, { signal }),
      "联网研究恢复失败",
    );
  };

  const cancel = () => {
    const runId = result?.run_id;
    if (!runId || isBusy || result.cancel_requested_at || reader.current?.signal.aborted) return;

    options.setOperationError("");
    setUseInChat(false);
    setIsBusy(true);
    const scope = reader.current;
    scope?.abort();
    const cancellation = cancelResearchRun(runId, result.active_operation_id
      ? { operationId: result.active_operation_id } : undefined);
    operationRegistry.abort("web_lookup");

    void cancellation
      .then((response) => {
        if (reader.current !== scope) return;
        setSnapshot(response);
        if (inFlight(response)) setReconnect(n => n + 1);
      })
      .catch((error) => {
        if (reader.current !== scope) return;
        setReconnect(n => n + 1);
        options.setOperationError(
          humanizeUiError(error, "停止联网研究失败，请稍后重试。"),
        );
      })
      .finally(() => {
        if (reader.current === scope) setIsBusy(false);
      });
  };

  return {
    result,
    reconnecting,
    observing: Boolean(result?.owner_thread_id && result.active_operation_id && !streaming &&
      result.status === "running" && !result.can_resume),
    useInChat: Boolean(result && isUsable(result) && selectedId === activeRunId),
    canUse: Boolean(result && isUsable(result)),
    setUseInChat,
    isBusy,
    canRetry: isRetryable(result),
    canResume: Boolean(result && inFlight(result) && result.can_resume),
    retry,
    resume,
    cancel,
    refreshRun,
  };
}
