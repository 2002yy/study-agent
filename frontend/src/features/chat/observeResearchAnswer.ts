import { getChatTurnStatus, loadSessionDetail } from "../../api";
import type { SessionDetailResponse } from "../../types";

export type AnswerOwner = { sessionId: string; turnId: string; operationId: string };

// A completed lookup can still have a writer or a citation check in flight.
// Read the small turn status until settlement, then load the committed session
// once. Never treat a provider draft or a research summary as an answer.
export function observeResearchAnswer(
  owner: AnswerOwner,
  signal: AbortSignal,
  settle: (detail?: SessionDetailResponse) => void,
) {
  let timer: number | undefined;
  let reading = false;
  let delay = 750;
  const clear = () => {
    window.clearTimeout(timer);
    window.removeEventListener("online", read);
    signal.removeEventListener("abort", clear);
  };
  const finish = (detail?: SessionDetailResponse) => {
    clear();
    if (!signal.aborted) settle(detail);
  };
  const read = async () => {
    if (signal.aborted || reading) return;
    window.clearTimeout(timer);
    reading = true;
    try {
      const turn = await getChatTurnStatus(owner.turnId);
      if (signal.aborted) return;
      if (turn.turn_id !== owner.turnId || (turn.operation_id && turn.operation_id !== owner.operationId)) {
        return finish();
      }
      if (!["pending", "streaming"].includes(turn.status)) {
        const detail = await loadSessionDetail(owner.sessionId);
        const tail = detail.turns?.[detail.turns.length - 1];
        if (detail.session_id !== owner.sessionId || tail?.turn_id !== owner.turnId ||
            tail.status !== turn.status || (tail.operation_id && tail.operation_id !== owner.operationId)) {
          return finish();
        }
        return finish(detail);
      }
      delay = Math.min(delay * 1.5, 3000);
    } catch (error) {
      if (error instanceof Error && /^(401|403|404)\b/.test(error.message)) return finish();
      delay = Math.min(delay * 2, 15000);
    } finally {
      reading = false;
    }
    if (!signal.aborted) timer = window.setTimeout(read, delay);
  };
  signal.addEventListener("abort", clear, { once: true });
  window.addEventListener("online", read);
  void read();
}
