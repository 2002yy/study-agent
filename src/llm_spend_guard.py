"""Pre-request, conservative spend accounting for paid runs.

A verified hard cap must exist *before* the request, not in the bill afterwards.
When a cap is configured, every paid model/vision call reserves its **worst
case** cost (bounded retries included) and is refused when the reservation would
exceed the remaining budget.

Two ledgers can be in force at the same time, and both must pass:

* the **process** budget (``LLM_SPEND_CAP_CNY``) - a process-global counter, fine
  for a single long-lived server but forgotten on restart;
* the **experiment** budget (``LLM_SPEND_EXPERIMENT_ID`` +
  ``LLM_SPEND_EXPERIMENT_CAP_CNY``) - a durable reservation ledger in the
  runtime SQLite database, shared by every process that opens the same absolute
  path and unchanged by a restart.  It is the one an acceptance run is judged
  against, so it is authoritative; the process counter is a mirror used for
  reporting.

Fail-closed rules:

* a configured cap without explicit pricing refuses every call;
* waiting/uncertain costs are never assumed to be zero (prompt size is charged
  as an upper bound, output as ``max_tokens``, attempts as ``retries + 1``);
* with an experiment budget enabled, a call that cannot name the experiment
  invocation it belongs to, or whose ledger cannot be written, is refused -
  never charged to the process counter instead;
* verified direct responses replace the hold with a peak-price upper bound.
  Incomplete, retried and unrecognized sends retain their original hold.

Money is compared as integer micro-CNY (1 CNY = 1_000_000 micro-CNY).

Configuration (no defaults are invented):

* ``LLM_SPEND_CAP_CNY``               - budget for this process, e.g. ``10``
* ``LLM_SPEND_EXPERIMENT_ID``         - durable experiment identity, e.g. ``ia1a-samples``
* ``LLM_SPEND_EXPERIMENT_CAP_CNY``    - durable cap for that experiment (falls back
                                        to ``LLM_SPEND_CAP_CNY``)
* ``LLM_SPEND_LEDGER_DB``             - absolute ledger path override; default is the
                                        runtime database (``STUDY_AGENT_RUNTIME_DB``)
* ``LLM_SPEND_INPUT_CNY_PER_MTOK``    - CNY per 1M input tokens
* ``LLM_SPEND_OUTPUT_CNY_PER_MTOK``   - CNY per 1M output tokens
* ``LLM_SPEND_DEFAULT_MAX_TOKENS``    - used when a request omits max_tokens
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import threading
from typing import Any, Callable, Iterable, Iterator
import weakref

from src.infrastructure.sqlite.spend_ledger import (
    MICROS_PER_CNY,
    AdmissionGuard,
    SpendAdmissionRefused,
    SpendCapExceeded,
    SpendLedger,
    SpendLedgerConflict,
    SpendLedgerError,
    SpendLedgerUnavailable,
    cny_to_micros,
)
from src.application.send_budget import (
    SendBudget,
    SendBudgetConflict,
    SendBudgetError,
    SendBudgetExceeded,
)

__all__ = [
    "DEFAULT_OUTPUT_TOKENS",
    "SpendCapExceeded",
    "SpendConfigurationError",
    "SpendIdentity",
    "SpendAdmissionRefused",
    "SpendAuthorizationError",
    "SendAuthorization",
    "SpendLedgerConflict",
    "SpendLedgerError",
    "SpendLedgerUnavailable",
    "SendBudget",
    "SendLimitExceeded",
    "SpendLimitExceeded",
    "SpendScope",
    "allowed_models",
    "charge_send",
    "current_send_budget",
    "send_budget_scope",
    "compose_request_key",
    "new_scope",
    "pop_scope",
    "pre_reserved_send",
    "push_scope",
    "authorize_send",
    "serialized_request_chars",
    "spend_ledger_path",
    "current_identity",
    "current_scope",
    "experiment_spend",
    "remaining_cny",
    "remaining_budget_cny",
    "reservation_cny",
    "require_allowed_model",
    "reserve_call",
    "reset_spend",
    "spend_cap_cny",
    "spend_identity",
    "spend_scope",
    "spent_cny",
    "usage_cost_cny",
]

DEFAULT_OUTPUT_TOKENS = 4_096


class SpendLimitExceeded(RuntimeError):
    """Raised instead of sending a request that could exceed the paid cap."""


class SendLimitExceeded(RuntimeError):
    """Raised instead of sending when the approved number of sends is gone.

    Deliberately *not* a subclass of :class:`SpendLimitExceeded`. The money
    guard's refusals are per-call and callers already translate them into a soft
    ``cost_ledger_refused`` result; a preview that did the same with an exhausted
    send budget would keep running and record empty answers as model behaviour.
    This exception means "stop the run", so it must not be swallowed by the
    generic spend handlers.
    """

    def __init__(self, message: str, *, reason: str = "exhausted") -> None:
        super().__init__(message)
        self.reason = reason


class SpendConfigurationError(RuntimeError):
    """A cap is configured but the pricing needed to enforce it is missing."""


_lock = threading.Lock()
_reserved_cny = 0.0


@dataclass(frozen=True)
class SpendIdentity:
    """What a paid call belongs to: the experiment invocation, not just a task.

    ``task_name`` alone is not enough - two research runs can both call
    ``autonomous_research``. The identity is composed with the run/operation so the same
    task in different work is never mistaken for the same paid request.
    """

    run_id: str = ""
    operation_id: str = ""
    invocation: str = ""
    #: The experiment this work is authorized to spend from. Empty means "not
    #: authorized", which the guard refuses while an experiment budget is on.
    experiment: str = ""

    def describe(self) -> str:
        return (
            f"experiment={self.experiment or '-'} run={self.run_id or '-'} "
            f"op={self.operation_id or '-'} inv={self.invocation or '-'}"
        )


_identity: ContextVar[SpendIdentity | None] = ContextVar("llm_spend_identity", default=None)


@contextmanager
def spend_identity(
    *,
    run_id: str = "",
    operation_id: str = "",
    invocation: str = "",
    experiment: str = "",
) -> Iterator[SpendIdentity]:
    """Bind the current paid calls to one experiment invocation.

    A caller that retries the *same* logical call must reuse the same
    ``invocation``; a genuinely new call must use a new one. Re-using an
    invocation for a different request is refused by the ledger, so a retry can
    never borrow a reservation that belongs to another request.
    """

    identity = SpendIdentity(
        run_id=str(run_id or ""),
        operation_id=str(operation_id or ""),
        invocation=str(invocation or ""),
        experiment=str(experiment or ""),
    )
    token = _identity.set(identity)
    try:
        yield identity
    finally:
        _identity.reset(token)


def current_identity() -> SpendIdentity | None:
    return _identity.get()


class SpendScope:
    """Names every paid call made inside one unit of work.

    A single ``request_key`` cannot cover a unit of work that makes many calls:
    the planner calls the model once per round, and each of those is a separate
    paid send. The scope numbers them, so every call gets a globally distinct
    key (experiment / run / operation / purpose / invocation / call) without the
    caller threading a key through every layer.

    Numbering is per scope entry, not per call identity: re-entering the scope
    (for example retrying the whole step) numbers from the start again, and the
    ledger refuses the repeated key instead of treating it as free.
    """

    def __init__(
        self, *, run_id: str, operation_id: str, purpose: str, experiment: str = ""
    ) -> None:
        self.run_id = str(run_id or "")
        self.operation_id = str(operation_id or "")
        self.purpose = str(purpose or "")
        self.experiment = str(experiment or "")
        self._calls = 0

    def next_key(self, purpose: str) -> str:
        self._calls += 1
        identity = SpendIdentity(
            run_id=self.run_id,
            operation_id=self.operation_id,
            invocation=str(self._calls),
            experiment=self.experiment,
        )
        return compose_request_key(
            purpose=purpose or self.purpose or "llm", identity=identity
        )

    def describe(self) -> str:
        return (
            f"experiment={self.experiment or '-'} run={self.run_id or '-'} "
            f"op={self.operation_id or '-'} purpose={self.purpose or '-'}"
        )


_scope: ContextVar[SpendScope | None] = ContextVar("llm_spend_scope", default=None)

# The admission layer that owns the reservation for a send holds an authorization
# here for the duration of the actual call. The transport is then allowed to send,
# but not to reserve again: two reservations for one send is two charges for one
# answer. The authorization is a signed, single-use record of the *bounds* that
# were reserved, not a bare key - a key proves nothing about whether a
# reservation exists or how large the real request may be.
_active_authorization: ContextVar[object] = ContextVar(
    "llm_spend_send_authorization", default=None
)
# One reservation is one send, in this process. Issuing and consuming are tracked
# by reservation identity rather than by token: a second signature over different
# bounds for the same reservation would otherwise be a second executable
# credential for money that was reserved once.
_issued_reservations: set[tuple[str, str]] = set()
_consumed_reservations: set[tuple[str, str]] = set()
# Reservations written by *this* process and not yet authorized. Issuance is a
# capability of the reservation operation that just happened, not of a query for
# a historical row: after a restart this set is empty, so an old reservation
# cannot be turned into a fresh credential.
_fresh_reservations: set[tuple[str, str]] = set()
_AUTHORIZATION_SECRET = secrets.token_bytes(32)

# Set while the settlement adapter performs *its own* first reservation. In
# experiment mode nothing else may reserve: an un-admitted transport call is
# refused before the provider is touched, which is how a path that has not been
# wired yet fails closed instead of spending without an owner.
#
# The permission is an object capability, not a boolean anyone can set: only an
# adapter registers itself, and `reserve_call` accepts the owner object. A stray
# context flag would let un-wired code reserve and send outside the settlement
# audit while still looking "authorized" to the guard.
_settling_owners: weakref.WeakSet[object] = weakref.WeakSet()

SETTLEMENT_ASSEMBLY_FLAG = "STUDY_AGENT_SETTLEMENT_ADMISSION"
_AFFIRMATIVE = frozenset({"1", "true", "on", "yes"})


def settlement_admission_enabled() -> bool:
    """Whether the settlement chain is switched on for this process."""

    return os.getenv(SETTLEMENT_ASSEMBLY_FLAG, "").strip().lower() in _AFFIRMATIVE


def register_settling_owner(owner: object) -> None:
    """Register the adapter that may make its own first reservation.

    Called by ``SettlementLedgerAdapter``'s constructor. There is no unregister:
    a live adapter keeps the capability for its lifetime, and the weak set drops
    it with the object.
    """

    _settling_owners.add(owner)


def is_settling_owner(owner: object) -> bool:
    return owner is not None and owner in _settling_owners


class SpendAuthorizationError(SpendConfigurationError):
    """A send that is not covered by the reservation it claims.

    The reason is a first-class attribute: "missing", "forged", "already used"
    and "beyond the reserved bound" are four different production incidents, and
    a caller that cannot tell them apart will fix the wrong one.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SendAuthorization:
    """Proof that one send was reserved, and within which bounds.

    Issued only after reading the committed reservation row: the fields describe
    what the ledger stored, not what the caller claimed. The token is an HMAC
    over them, so a hand-built instance cannot pass :func:`pre_reserved_send`;
    the guard consumes it exactly once, and the send slot inside it admits
    exactly one transport check.
    """

    experiment_id: str
    request_key: str
    model: str
    prompt_chars: int
    max_tokens: int
    attempts: int
    reserved_cny: float
    token: str = ""


@dataclass
class _SendSlot:
    """The mutable half of an authorization: one transport check, no more."""

    authorization: SendAuthorization
    used: bool = False


def _authorization_payload(
    *,
    experiment_id: str,
    request_key: str,
    model: str,
    prompt_chars: int,
    max_tokens: int,
    attempts: int,
    reserved_cny: float,
) -> str:
    return json.dumps(
        {
            "experiment_id": experiment_id,
            "request_key": request_key,
            "model": model,
            "prompt_chars": int(prompt_chars),
            "max_tokens": int(max_tokens),
            "attempts": int(attempts),
            "reserved_cny": round(float(reserved_cny), 12),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def authorize_send(
    *,
    experiment_id: str,
    request_key: str,
    model: str,
    prompt_chars: int,
    max_tokens: int,
    attempts: int,
) -> SendAuthorization:
    """Issue the authorization for a send **only if its reservation exists**.

    The amount and the model come from the committed row, not from this call's
    arguments. A signature over unchecked numbers would prove that the signer
    can compute an HMAC, which is not the question.
    """

    reservation = _ledger().reserved_send(experiment_id, request_key)
    if reservation is None:
        raise SpendAuthorizationError("reservation_not_found")
    if reservation.amount_micros <= 0 or reservation.model != str(model or ""):
        # Either the row pays nothing, or it was reserved for a different model
        # than the one about to be sent. Both mean the authorization cannot
        # describe this send.
        raise SpendAuthorizationError("reservation_mismatch")
    budget = _ledger().experiment_budget(reservation.experiment_id)
    if budget is None or budget.pricing_fingerprint != _pricing_fingerprint():
        # The reservation was priced under different prices than this process is
        # configured with. Signing now would authorize a send whose cost cannot be
        # compared with what was reserved.
        raise SpendAuthorizationError("pricing_mismatch")
    # The bounds being authorized must be payable by the amount that was actually
    # reserved, priced with the ledger's own function. A signature over bounds the
    # row cannot cover would be a permission larger than the money behind it.
    required_micros = cny_to_micros(
        reservation_cny(
            prompt_chars=prompt_chars, max_tokens=max_tokens, attempts=attempts
        )
    )
    if required_micros > reservation.amount_micros:
        raise SpendAuthorizationError("authorization_exceeds_reservation")
    identity = (reservation.experiment_id, reservation.request_key)
    with _lock:
        if identity in _issued_reservations:
            # One reservation, one authorization, one send. A second signature
            # for the same row - even with different bounds - would be a second
            # credential for the same money.
            raise SpendAuthorizationError("send_already_authorized")
        if identity not in _fresh_reservations:
            # The row exists, but this process did not just write it. Re-issuing
            # from a historical reservation is how a restart turns an abandoned
            # send into a fresh credential; the rule is that a retry is a new
            # send with a new key.
            raise SpendAuthorizationError("reservation_not_issued_here")
        _fresh_reservations.discard(identity)
        _issued_reservations.add(identity)
    payload = _authorization_payload(
        experiment_id=reservation.experiment_id,
        request_key=reservation.request_key,
        model=reservation.model,
        prompt_chars=prompt_chars,
        max_tokens=max_tokens,
        attempts=attempts,
        reserved_cny=reservation.amount_micros / MICROS_PER_CNY,
    )
    return SendAuthorization(
        experiment_id=reservation.experiment_id,
        request_key=reservation.request_key,
        model=reservation.model,
        prompt_chars=int(prompt_chars),
        max_tokens=int(max_tokens),
        attempts=int(attempts),
        reserved_cny=reservation.amount_micros / MICROS_PER_CNY,
        token=hmac.new(
            _AUTHORIZATION_SECRET, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest(),
    )


def _verified_authorization(authorization: object) -> SendAuthorization:
    """Check the signature only. Pure: no consumption, no state."""

    if not isinstance(authorization, SendAuthorization):
        raise SpendAuthorizationError("send_authorization_missing")
    payload = _authorization_payload(
        experiment_id=authorization.experiment_id,
        request_key=authorization.request_key,
        model=authorization.model,
        prompt_chars=authorization.prompt_chars,
        max_tokens=authorization.max_tokens,
        attempts=authorization.attempts,
        reserved_cny=authorization.reserved_cny,
    )
    expected_token = hmac.new(
        _AUTHORIZATION_SECRET, payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected_token, str(authorization.token or "")):
        raise SpendAuthorizationError("send_authorization_forged")
    return authorization


def _consume_authorization(authorization: object) -> SendAuthorization:
    """Verify and consume in one critical section.

    Checking the consumed set outside the lock would let two threads verify the
    same token, both find it unused, and both send.
    """

    verified = _verified_authorization(authorization)
    identity = (verified.experiment_id, verified.request_key)
    with _lock:
        if identity in _consumed_reservations:
            raise SpendAuthorizationError("send_authorization_consumed")
        _consumed_reservations.add(identity)
    return verified


@contextmanager
def pre_reserved_send(authorization: SendAuthorization) -> Iterator[SendAuthorization]:
    """Authorize exactly one send inside the reservation it was issued for.

    Entry consumes the authorization atomically. Inside the scope, exactly one
    :func:`reserve_call` may pass; a second is a second send and is refused
    rather than silently admitted without its own reservation.
    """

    verified = _consume_authorization(authorization)
    token = _active_authorization.set(_SendSlot(verified))
    try:
        yield verified
    finally:
        _active_authorization.reset(token)


def serialized_request_chars(payload: object) -> int:
    """Conservative character count of a request, using the transport's own proxy.

    One accounting function for the admission layer and the transport: if each
    computed its own, the outer reservation would be measured in a unit the inner
    check does not use, and "within the bound" would be a coincidence.
    """

    return len(json.dumps(payload, ensure_ascii=True, sort_keys=True, default=str))


def new_scope(
    *, run_id: str, operation_id: str = "", purpose: str = "", experiment: str = ""
) -> SpendScope:
    """Build a scope without binding it (see :func:`push_scope`)."""

    return SpendScope(
        run_id=run_id, operation_id=operation_id, purpose=purpose, experiment=experiment
    )


def push_scope(scope: SpendScope):
    """Bind a scope and return the token that restores the previous one."""

    return _scope.set(scope)


def pop_scope(token) -> None:
    """Restore the previous scope.

    An async generator can be resumed or closed in a different context than the
    one that set the scope, and ``ContextVar.reset`` refuses a foreign token. In
    that case the scope is cleared instead: an unbound scope fails closed, while
    a stale scope would charge calls to the wrong unit of work.
    """

    try:
        _scope.reset(token)
    except ValueError:
        _scope.set(None)


@contextmanager
def spend_scope(
    *, run_id: str, operation_id: str = "", purpose: str = "", experiment: str = ""
) -> Iterator[SpendScope]:
    """Bind one unit of work so every paid call inside it is named."""

    scope = new_scope(
        run_id=run_id, operation_id=operation_id, purpose=purpose, experiment=experiment
    )
    token = push_scope(scope)
    try:
        yield scope
    finally:
        pop_scope(token)


def current_scope() -> SpendScope | None:
    return _scope.get()


@dataclass(frozen=True)
class SendBudgetBinding:
    """The send scopes a paid call must fit, bound for the current context."""

    budget: SendBudget
    scopes: tuple[str, ...]


_send_budget: ContextVar[SendBudgetBinding | None] = ContextVar(
    "llm_send_budget", default=None
)


@contextmanager
def send_budget_scope(
    budget: SendBudget, scopes: Iterable[str]
) -> Iterator[SendBudgetBinding]:
    """Bind a durable send budget to every paid call in this context.

    Scopes **accumulate**: an inner scope narrows the outer one and both are
    charged in a single reservation, so

    ``experiment -> arm -> round``

    charges all three levels of one send. Replacing the outer binding instead
    would make the per-round cap the only one in force and leave the 45-send and
    per-arm ceilings unenforced - the wider budget would silently stop existing
    exactly when a runner nests scopes.

    Nesting a *different* budget file is refused rather than merged: one send
    cannot be atomic across two ledgers, so pretending it can would produce
    counts that no single transaction vouches for.

    There is no default budget - without this binding nothing is counted, which
    is the pre-existing behaviour.
    """

    requested = tuple(dict.fromkeys(scopes))
    if not requested:
        raise ValueError("send_budget_scope needs at least one scope")

    outer = _send_budget.get()
    if outer is not None:
        if outer.budget.path != budget.path:
            raise ValueError(
                "nested send budgets must share one file; one send cannot be "
                f"counted atomically in {outer.budget.path} and {budget.path}"
            )
        # Innermost first: when a scope is exhausted the refusal should name the
        # narrowest one, which is the scope the runner actually violated.
        requested = tuple(dict.fromkeys((*requested, *outer.scopes)))

    binding = SendBudgetBinding(budget=budget, scopes=requested)
    token = _send_budget.set(binding)
    try:
        yield binding
    finally:
        try:
            _send_budget.reset(token)
        except ValueError:
            _send_budget.set(None)


def current_send_budget() -> SendBudgetBinding | None:
    return _send_budget.get()


def _charge_send(*, request_key: str | None, attempts: int) -> None:
    """Count one send against every bound scope, before any money is reserved.

    ``attempts`` is the number of transport attempts this reservation covers
    (``retries + 1``). Counting only the first attempt would let an SDK retry
    spend a send that was never approved, so the conservative number is charged.
    """

    binding = _send_budget.get()
    if binding is None:
        return
    key = request_key or f"send-{secrets.token_hex(16)}"
    try:
        binding.budget.reserve(key, binding.scopes, units=max(1, int(attempts)))
    except SendBudgetExceeded as exc:
        raise SendLimitExceeded(str(exc), reason="exhausted") from exc
    except SendBudgetConflict as exc:
        raise SendLimitExceeded(f"send key refused: {exc}", reason="conflict") from exc
    except SendBudgetError as exc:
        # An unreadable budget is not "no budget": every bound send must be
        # counted or refused, so an outage stops the run instead of going free.
        raise SendLimitExceeded(
            f"send budget unavailable: {exc}", reason="unavailable"
        ) from exc


def charge_send(*, request_key: str | None = None, attempts: int = 1) -> None:
    """Charge one model send against every scope bound to this context.

    This is the public entry point for harnesses that call the transport
    directly instead of going through :func:`reserve_call`. It charges the same
    binding, in the same transaction, so a send counted here and a send counted
    there cannot both happen for one request.

    Call it exactly once per physical attempt, *before* the request leaves the
    process. ``attempts`` is ``retries + 1``; understating it would let an SDK
    retry spend a send that was never approved. A refusal raises
    :class:`SendLimitExceeded`, deliberately not a money-guard exception, so a
    runner stops rather than recording an unpaid answer.

    Without a binding this does nothing, which is the pre-existing behaviour for
    callers that never opted into a send budget.
    """

    _charge_send(request_key=request_key, attempts=attempts)


def reset_spend() -> None:
    """Clear the *process* counter (tests and process start).

    The durable experiment ledger is deliberately not resettable: reservations
    are the evidence that a budget was never exceeded, so deleting them to
    restore headroom would destroy exactly the guarantee they exist for. A new
    experiment means a new ``LLM_SPEND_EXPERIMENT_ID``.
    """

    global _reserved_cny, _AUTHORIZATION_SECRET
    with _lock:
        _reserved_cny = 0.0
        # A reset must invalidate credentials, not just forget that they were
        # used: clearing the consumed set without rotating the secret would make
        # an already-spent token pass verification again.
        _AUTHORIZATION_SECRET = secrets.token_bytes(32)
        # Authorizations are process-local and single-use; a reset (tests, a new
        # experiment) starts a new generation of them.
        _consumed_reservations.clear()
        _issued_reservations.clear()
        _fresh_reservations.clear()


def _float_env(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise SpendConfigurationError(f"{name} must be a number") from exc
    if not math.isfinite(value) or value < 0:
        raise SpendConfigurationError(f"{name} must be a finite non-negative number")
    return value


def spend_cap_cny() -> float | None:
    return _float_env("LLM_SPEND_CAP_CNY")


def spent_cny() -> float:
    return _reserved_cny


def remaining_cny() -> float | None:
    cap = spend_cap_cny()
    return None if cap is None else max(0.0, cap - _reserved_cny)


def remaining_budget_cny() -> float | None:
    """Advisory headroom under both active caps, including the answer reserve.

    The experiment ledger is durable across processes, so it is the relevant
    number for a paid research run. A read failure returns ``None`` rather than
    guessing; the actual ``reserve_call`` still enforces the cap.
    """

    experiment = experiment_id()
    if experiment:
        try:
            totals = experiment_spend(experiment)
            if totals is not None:
                durable = micros_to_cny(totals["remaining_micros"])
                process = remaining_cny()
                return durable if process is None else min(process, durable)
        except Exception:  # noqa: BLE001 - advisory headroom only
            return None
    return remaining_cny()



def allowed_models() -> frozenset[str] | None:
    """The model ids a paid run may use, or None when unrestricted.

    ``LLM_EXPERIMENT_ALLOWED_MODELS`` pins an experiment to specific model ids.
    It exists because a profile is not a model: the router may pick ``pro`` for a
    hard question while the reservation was computed for a cheaper one. A
    mismatch is refused before the request - never silently re-routed, and never
    "fallen back" to a bigger model.
    """

    raw = os.getenv("LLM_EXPERIMENT_ALLOWED_MODELS", "").strip()
    if not raw:
        return None
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def require_allowed_model(model: str, *, purpose: str = "") -> str:
    """Refuse a paid call whose resolved model is not allowed for this run."""

    allowed = allowed_models()
    if allowed is None:
        return model
    if str(model) not in allowed:
        raise SpendConfigurationError(
            f"model {model!r} is not allowed for this experiment "
            f"(allowed: {', '.join(sorted(allowed))})"
            + (f" for {purpose}" if purpose else "")
            + "; the call is refused instead of falling back to another model"
        )
    return model


def experiment_id() -> str:
    return os.getenv("LLM_SPEND_EXPERIMENT_ID", "").strip()


def experiment_cap_cny() -> float | None:
    """The durable cap for the experiment, falling back to the process cap."""

    raw = os.getenv("LLM_SPEND_EXPERIMENT_CAP_CNY", "").strip()
    if raw:
        return _float_env("LLM_SPEND_EXPERIMENT_CAP_CNY")
    return spend_cap_cny()


def _ledger_path() -> str:
    override = os.getenv("LLM_SPEND_LEDGER_DB", "").strip()
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise SpendConfigurationError("LLM_SPEND_LEDGER_DB must be an absolute path")
        return str(path)
    # The runtime database is the one place every process already agrees on; a
    # ledger in a per-worktree file would give each worktree its own "cap".
    from src.application.runtime_repository import runtime_database_path

    return str(Path(runtime_database_path()).expanduser().resolve())


def spend_ledger_path() -> str:
    """The absolute ledger path, shared by the reservation and settlement stores.

    Exposed so a factory can prove both stores point at the same file instead of
    assuming two environment reads agree.
    """

    return _ledger_path()


_ledger_cache: dict[str, SpendLedger] = {}
# Its own lock: the reservation path already holds `_lock`, so re-entering it
# here would deadlock the caller.
_ledger_lock = threading.Lock()


def _ledger() -> SpendLedger:
    path = _ledger_path()
    with _ledger_lock:
        ledger = _ledger_cache.get(path)
        if ledger is None:
            ledger = SpendLedger(path)
            _ledger_cache[path] = ledger
    return ledger


def _pricing_fingerprint() -> str:
    """Identify the prices a reservation was computed with.

    A different configuration must be detected rather than silently reusing a
    budget that may have been approved under different (possibly cheaper) prices.
    """

    input_price, output_price = _pricing()
    payload = f"{input_price:.10f}|{output_price:.10f}|{_output_upper_bound(None)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def compose_request_key(
    *,
    purpose: str,
    attempt: str = "1",
    identity: SpendIdentity | None = None,
) -> str:
    """Build the ``request_key`` for one actual send.

    The key names experiment / run / operation / task / attempt, so two research
    runs that both call ``autonomous_research`` can never collide, and a retry of a
    request that was already sent must pass a new ``attempt`` (its first send may
    already have been billed). ``identity`` defaults to the bound
    :func:`spend_identity`.
    """

    resolved = identity if identity is not None else _identity.get()
    if resolved is None or not (resolved.run_id or resolved.operation_id):
        raise SpendConfigurationError(
            "an experiment budget is enabled but this call names no run/operation; "
            "bind spend_identity(...) or pass an explicit request_key"
        )
    return "|".join(
        [
            experiment_id() or "-",
            resolved.run_id or "-",
            resolved.operation_id or "-",
            purpose or "-",
            resolved.invocation or "-",
            str(attempt or "1"),
        ]
    )


def usage_cost_cny(
    prompt_tokens: int, completion_tokens: int
) -> float | None:
    """Price observed provider usage at the configured input/output rates.

    Returns ``None`` when pricing is not configured. This is an upper bound for
    prompt tokens: a cached-token discount needs a separate cached price that
    the ledger does not currently carry.
    """

    try:
        input_price, output_price = _pricing()
    except Exception:
        return None
    return (
        max(0, int(prompt_tokens)) / 1_000_000 * input_price
        + max(0, int(completion_tokens)) / 1_000_000 * output_price
    )


def _pricing() -> tuple[float, float]:
    input_price = _float_env("LLM_SPEND_INPUT_CNY_PER_MTOK")
    output_price = _float_env("LLM_SPEND_OUTPUT_CNY_PER_MTOK")
    if input_price is None or output_price is None:
        # Fail closed: without explicit pricing the cap cannot be enforced.
        raise SpendConfigurationError(
            "LLM_SPEND_CAP_CNY requires LLM_SPEND_INPUT_CNY_PER_MTOK and "
            "LLM_SPEND_OUTPUT_CNY_PER_MTOK"
        )
    return input_price, output_price


def _output_upper_bound(max_tokens: int | None) -> int:
    if isinstance(max_tokens, int) and max_tokens > 0:
        return max_tokens
    raw = os.getenv("LLM_SPEND_DEFAULT_MAX_TOKENS", "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError as exc:
            raise SpendConfigurationError(
                "LLM_SPEND_DEFAULT_MAX_TOKENS must be an integer"
            ) from exc
        if value > 0:
            return value
    return DEFAULT_OUTPUT_TOKENS


def enforce_output_limit(max_tokens: int | None) -> int | None:
    """Give capped model requests the actual output limit used by the ledger."""
    if spend_cap_cny() is None and not experiment_id():
        return max_tokens
    if max_tokens is not None and (
        not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens <= 0
    ):
        raise SpendConfigurationError("capped model calls require a positive max_tokens")
    return _output_upper_bound(max_tokens)


def reservation_cny(*, prompt_chars: int, max_tokens: int | None, attempts: int) -> float:
    """Worst-case cost of one call and its bounded retries."""

    input_price, output_price = _pricing()
    prompt_tokens_upper = max(0, int(prompt_chars))
    output_tokens_upper = _output_upper_bound(max_tokens)
    per_attempt = (
        prompt_tokens_upper / 1_000_000 * input_price
        + output_tokens_upper / 1_000_000 * output_price
    )
    return max(1, int(attempts)) * per_attempt


def validate_repair_configuration(model: str | None = None) -> None:
    """Refuse unconfigured repair work before preparation can invoke a model."""
    experiment = experiment_id()
    experiment_cap = experiment_cap_cny() if experiment else None
    if not experiment or experiment_cap is None or experiment_cap <= 0:
        raise SpendConfigurationError(
            "interactive repair requires an existing capped experiment"
        )
    input_price, output_price = _pricing()
    if input_price <= 0 or output_price <= 0:
        raise SpendConfigurationError(
            "interactive repair requires positive verified prices"
        )
    priced_models = allowed_models()
    if not priced_models or (model is not None and model not in priced_models):
        raise SpendConfigurationError(
            "interactive repair requires an explicitly priced model"
        )
    if not Path(_ledger_path()).is_file():
        raise SpendConfigurationError(
            "interactive repair requires the existing shared ledger"
        )
    existing_budget = _ledger().experiment_budget(experiment)
    if (
        existing_budget is None
        or existing_budget.pricing_fingerprint != _pricing_fingerprint()
    ):
        raise SpendConfigurationError(
            "interactive repair requires the original experiment pricing"
        )


class DirectUsage:
    """One SDK invocation. Never infer its reservation from the latest run/key."""

    _finish: Callable[[int, str], None] | None = None
    _model = ""

    def complete(self, client: Any, response: Any) -> None:
        if self._finish is None:
            return
        from src.llm_vision import official_deepseek_endpoint

        if not official_deepseek_endpoint(str(getattr(client, "base_url", ""))):
            return
        if getattr(client, "max_retries", None) != 0:
            return
        usage = getattr(response, "usage", None)
        if usage is None:
            return

        def field(name: str) -> Any:
            return usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)

        prompt, output = field("prompt_tokens"), field("completion_tokens")
        hit, miss = field("prompt_cache_hit_tokens"), field("prompt_cache_miss_tokens")
        total = field("total_tokens")
        if any(type(n) is not int or n < 0 for n in (prompt, output, hit, miss, total)):
            return
        if not prompt or total > 2**31 or hit + miss != prompt or prompt + output != total:
            return
        details = field("prompt_tokens_details")
        cached_detail = (details.get("cached_tokens") if isinstance(details, dict)
                         else getattr(details, "cached_tokens", None))
        if cached_detail is not None and (type(cached_detail) is not int or cached_detail != hit):
            return
        choices = getattr(response, "choices", None)
        if not choices or getattr(choices[0], "finish_reason", None) not in ("stop", "length", "tool_calls"):
            return
        rates = _PEAK_RATES[self._model]
        reported_model = getattr(response, "model", None)
        if not isinstance(reported_model, str) or _PEAK_RATES.get(reported_model) != rates:
            return
        # Integer hundredths of a micro-CNY per token, peak even for a
        # request spanning a tariff change. Round each receipt upwards.
        cached, fresh, generated = rates
        cost = (hit * cached + miss * fresh + output * generated + 99) // 100
        self._finish(cost, f"direct-v1.{hit}.{miss}.{output}")


# https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ (2026-12-18).
# Budget reconciliation is deliberately independent of display-time discounts.
_PEAK_RATES = {
    "deepseek-flash": (4, 200, 800),
    "deepseek-v4-flash": (4, 200, 800),
    "deepseek-v4-flash-vision-exp": (4, 200, 800),
    "deepseek-v4-pro": (30, 900, 2700),
}


def _bind_direct_usage(
    usage: DirectUsage, reservation: float, database: str, experiment: str,
    key: str, nonce: bytes,
) -> None:
    generation = _AUTHORIZATION_SECRET
    done = False

    def finish(cost_micros: int, receipt: str) -> None:
        nonlocal done
        global _reserved_cny
        with _lock:
            if done or generation is not _AUTHORIZATION_SECRET:
                return
            done = True
            if database:
                from src.infrastructure.sqlite.spend_settlement import (
                    SettlementError, SpendSettlementRepository,
                )

                try:
                    SpendSettlementRepository(database, busy_timeout_ms=300).record_direct_usage(
                        experiment, key, nonce=nonce, cost_micros=cost_micros,
                        observed_at=_utc_now(), receipt=receipt,
                    )
                except SettlementError:
                    # Keep both holds. A successful answer must survive a busy ledger.
                    return
            _reserved_cny = max(0.0, _reserved_cny - reservation) + micros_to_cny(cost_micros)

    usage._finish = finish


def reserve_call(
    *,
    prompt_chars: int,
    max_tokens: int | None,
    attempts: int = 1,
    purpose: str = "llm",
    model: str = "",
    request_key: str | None = None,
    identity: SpendIdentity | None = None,
    admission_guard: AdmissionGuard | None = None,
    settling_owner: object | None = None,
    direct_usage: DirectUsage | None = None,
) -> float:
    """Reserve the worst case before a request; raise when it cannot fit.

    Both budgets must accept the call. The durable experiment reservation is
    written *before* the process mirror is advanced. Only a direct single
    attempt can later reconcile its own hold with complete provider usage.

    The process lock is held across the durable write on purpose. Paid calls are
    rare and serialising them here is exactly what the two caps mean; without it
    two threads could each pass the process check and then both write.
    """

    cap = spend_cap_cny()
    experiment = experiment_id()
    experiment_cap = experiment_cap_cny() if experiment else None
    from src.interactive_repair_budget import current_repair_budget

    repair = current_repair_budget()
    if repair is not None:
        validate_repair_configuration(model)

    # The admission layer holds a signed authorization for this exact send. The
    # transport may send, but only within the reserved bounds, and it must not
    # reserve a second time. An explicit *different* key is another send and is
    # refused rather than merged.
    slot = _active_authorization.get()
    if slot is not None:
        if not isinstance(slot, _SendSlot):
            raise SpendAuthorizationError("send_authorization_missing")
        active = slot.authorization
        if repair is not None:
            stored = _ledger().reserved_send(active.experiment_id, active.request_key)
            if stored is None or stored.purpose != repair.purpose:
                raise SpendAuthorizationError("interactive_repair_reservation_missing")
        if request_key is not None and request_key != active.request_key:
            raise SpendAuthorizationError("send_authorization_key_mismatch")
        if str(model or "") != active.model:
            raise SpendAuthorizationError("send_authorization_model_mismatch")
        if max(0, int(prompt_chars)) > active.prompt_chars:
            raise SpendAuthorizationError("send_authorization_bound_exceeded")
        if max_tokens is not None and int(max_tokens) > active.max_tokens:
            raise SpendAuthorizationError("send_authorization_bound_exceeded")
        if max(1, int(attempts)) > active.attempts:
            raise SpendAuthorizationError("send_authorization_bound_exceeded")
        # One authorization admits one transport check. Without this, a caller
        # could loop inside the scope and send repeatedly for one reservation.
        with _lock:
            if slot.used:
                raise SpendAuthorizationError("send_authorization_consumed")
            slot.used = True
        return 0.0

    if settlement_admission_enabled() and not is_settling_owner(settling_owner):
        # Experiment mode: a transport that was not handed an authorization, and
        # is not the registered settlement adapter making the first reservation,
        # must not spend. This is the isolation for entries that are not wired yet.
        raise SpendAuthorizationError("send_not_admitted")

    # A refusal after reservation would have no provider receipt to reconcile.
    _charge_send(request_key=request_key, attempts=attempts)

    if cap is None and experiment_cap is None:
        return 0.0
    if experiment and experiment_cap is None:
        raise SpendConfigurationError(
            "LLM_SPEND_EXPERIMENT_ID is set without LLM_SPEND_EXPERIMENT_CAP_CNY "
            "and without LLM_SPEND_CAP_CNY; the experiment cap cannot be inferred"
        )
    reservation = reservation_cny(
        prompt_chars=prompt_chars, max_tokens=max_tokens, attempts=attempts
    )
    rates = _PEAK_RATES.get(model)
    if (attempts != 1 or repair is not None or settling_owner is not None
            or admission_guard is not None or rates is None
            or _pricing() != (rates[1] / 100, rates[2] / 100)):
        direct_usage = None
    database = ""
    nonce = b""
    global _reserved_cny
    with _lock:
        if direct_usage is not None and direct_usage._finish is not None:
            raise SpendConfigurationError("usage receipt already bound to another request")
        if cap is not None and _reserved_cny + reservation > cap:
            raise SpendLimitExceeded(
                f"spend cap reached for {purpose}: reserved={_reserved_cny:.4f} "
                f"next={reservation:.4f} cap={cap:.4f} CNY"
            )
        if experiment and experiment_cap is not None:
            resolved_identity = identity if identity is not None else _identity.get()
            if resolved_identity is None:
                scope = _scope.get()
                if scope is not None:
                    resolved_identity = SpendIdentity(
                        run_id=scope.run_id,
                        operation_id=scope.operation_id,
                        experiment=scope.experiment,
                    )
            # An explicit key is not authorization: a call may only spend from the
            # experiment if the work it belongs to was declared as part of it.
            if resolved_identity is None or resolved_identity.experiment != experiment:
                raise SpendConfigurationError(
                    "an experiment budget is enabled but this call is not authorized "
                    f"for it (bound experiment: "
                    f"{resolved_identity.experiment if resolved_identity else '-'}); "
                    "bind spend_scope(..., experiment=...) for the authorized work"
                )
            if not request_key:
                scope = _scope.get()
                if scope is None:
                    raise SpendConfigurationError(
                        "an experiment budget is enabled but this call names no "
                        "invocation; bind spend_scope(...) (or pass request_key)"
                    )
                request_key = scope.next_key(purpose)
            amount_micros = cny_to_micros(reservation)
            ledger_purpose = purpose
            ledger_identity = resolved_identity.describe() if resolved_identity else ""
            if direct_usage is not None:
                # A reader of the ledger must not be able to manufacture a
                # receipt from the request key or reservation metadata.
                nonce = secrets.token_bytes(32)
                ledger_identity = f"direct-v1 {hashlib.sha256(nonce).hexdigest()} {ledger_identity}"
            if repair is not None:
                admission_guard = repair.admission_guard(
                    amount_micros, max(1, int(attempts)), admission_guard
                )
                ledger_purpose = repair.purpose
                ledger_identity = repair.reservation_identity(
                    ledger_identity, purpose, max(1, int(attempts))
                )
            ledger = _ledger()
            database = ledger.database_path
            ledger.ensure_experiment(
                experiment,
                cap_micros=cny_to_micros(experiment_cap),
                pricing_fingerprint=_pricing_fingerprint(),
                now=_utc_now(),
            )
            try:
                ledger.reserve(
                    experiment,
                    request_key=request_key,
                    amount_micros=amount_micros,
                    purpose=ledger_purpose,
                    model=model,
                    identity=ledger_identity,
                    now=_utc_now(),
                    admission_guard=admission_guard,
                )
            except SpendCapExceeded as exc:
                # Callers already handle one "the cap stopped this call" signal.
                raise SpendLimitExceeded(str(exc)) from exc
        _reserved_cny += reservation
        if direct_usage is not None:
            direct_usage._model = model
            _bind_direct_usage(direct_usage, reservation, database, experiment, request_key or "", nonce)
        elif experiment and experiment_cap is not None and request_key:
            # Written by this process, in this call: the only thing that may be
            # authorized below.
            _fresh_reservations.add((experiment, str(request_key)))
    return reservation


def experiment_spend(experiment: str | None = None) -> dict[str, int] | None:
    """Durable totals for acceptance evidence. There is no reset by design."""

    resolved = experiment or experiment_id()
    if not resolved:
        return None
    return _ledger().experiment_spend(resolved)


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def micros_to_cny(micros: int) -> float:
    return int(micros) / MICROS_PER_CNY
