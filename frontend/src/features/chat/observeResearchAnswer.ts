import { getChatTurnStatus, loadSessionDetail, type ChatTurnStatusResponse } from "../../api";
import type { SessionDetailResponse } from "../../types";

export type AnswerOwner = { sessionId: string; turnId: string; operationId: string };

class TurnMismatch extends Error {}

export async function readTurnStatus(turnId: string, operationId?: string) {
  const turn = await getChatTurnStatus(turnId);
  if (turn.turn_id !== turnId || (operationId && turn.operation_id !== operationId)) {
    throw new TurnMismatch("回答已切换到其他任务");
  }
  return turn;
}

// One outstanding read per observer. Stop and reconnect only differ in cadence
// and how they consume the committed result.
export function observeTurnStatus(
  owner: Pick<AnswerOwner, "turnId" | "operationId">,
  signal: AbortSignal,
  settle: (turn?: ChatTurnStatusResponse) => void,
  onSlowStop?: () => void,
) {
  let timer: number | undefined;
  let reading = false;
  let closed = false;
  let delay = 750;
  let ticks = 0;
  const clear = () => {
    closed = true;
    window.clearTimeout(timer);
    window.removeEventListener("online", read);
    signal.removeEventListener("abort", clear);
  };
  const read = async () => {
    if (closed || reading) return;
    window.clearTimeout(timer);
    reading = true;
    try {
      const turn = await readTurnStatus(owner.turnId, owner.operationId);
      if (closed) return;
      if (!["pending", "streaming"].includes(turn.status)) {
        // A transcript fetch can fail even though the status read succeeded.
        // Keep the same backoff and online listener until both have finished.
        await settle(turn);
        clear();
        return;
      }
      if (turn.cancel_requested_at && ++ticks === 8) onSlowStop?.();
      delay = onSlowStop ? 500 : Math.min(delay * 1.5, 3000);
    } catch (error) {
      if (closed) return;
      if (error instanceof TurnMismatch || (error instanceof Error && /^(401|403|404)\b/.test(error.message))) {
        clear();
        settle(undefined);
        return;
      }
      delay = Math.min(delay * 2, 15000);
    } finally {
      reading = false;
    }
    if (!closed) timer = window.setTimeout(read, delay);
  };
  if (!signal.aborted) {
    signal.addEventListener("abort", clear, { once: true });
    window.addEventListener("online", read);
    if (onSlowStop) timer = window.setTimeout(read, 500);
    else void read();
  }
  return clear;
}

// Never display a provider draft as a recovered answer. Load the committed
// transcript once the matching turn has settled.
export function observeResearchAnswer(
  owner: AnswerOwner,
  signal: AbortSignal,
  settle: (detail?: SessionDetailResponse) => void,
) {
  observeTurnStatus(owner, signal, async turn => {
    if (!turn) return settle(undefined);
    const detail = await loadSessionDetail(owner.sessionId);
    if (signal.aborted) return;
    const tail = detail.turns?.[detail.turns.length - 1];
    if (detail.session_id !== owner.sessionId || tail?.turn_id !== owner.turnId ||
        tail.status !== turn.status || tail.operation_id !== owner.operationId) return settle(undefined);
    settle(detail);
  });
}
