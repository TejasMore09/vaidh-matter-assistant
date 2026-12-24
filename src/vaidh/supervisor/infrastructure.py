"""Was a result shaped by the model provider's errors instead of by the strategy?

One rule for every strategy, computed from the saved calls alone. It never looks at the strategy, the
answer or the score, so it cannot favour one of them. A request is infrastructure-affected if the
provider returned at least one error in it, and

    budget exhausted   at most the two calls kept for the final answer were left, or
    step removed       some model step never got an answer after its last error, or
    time limit         the request ran out of time.
"""

from __future__ import annotations

from vaidh.core.db import Store

KEPT_CALLS = 2
TIMED_OUT = ("time limit", "deadline")


def affected(
    store: Store, turn: int, limit: int, failure: str | None = None, after_call: int = 0
) -> list[str]:
    """The reasons, or an empty list. `after_call` leaves out calls made before a trial began."""
    calls = store.all("SELECT * FROM llm_calls WHERE turn = ? AND call_id > ?", turn, after_call)
    if not any(call["status"] == "error" for call in calls):
        return []
    reasons = []
    if limit - len(calls) <= KEPT_CALLS:
        reasons.append("budget_exhausted")
    # Resends of one step carry the same request, so they share the first half of the key.
    steps: dict[tuple[str, str], set[str]] = {}
    for call in calls:
        key = (call["task_id"] or "", call["cache_key"].split(":")[0])
        steps.setdefault(key, set()).add(call["status"])
    if any("error" in seen and "ok" not in seen for seen in steps.values()):
        reasons.append("step_removed")
    if failure and any(words in failure for words in TIMED_OUT):
        reasons.append("time_limit")
    return reasons


def provenance(store: Store, turn: int | None = None, after_call: int = 0) -> str:
    """Where the model's answers came from. Only `live` means that every one was fetched for this run."""
    where, params = ("AND turn = ?", (turn,)) if turn is not None else ("", ())
    rows = store.all(
        f"SELECT mode, COUNT(*) AS n FROM llm_calls WHERE call_id > ? {where} GROUP BY mode",  # noqa: S608
        after_call,
        *params,
    )
    found = {row["mode"]: row["n"] for row in rows}
    if not found:
        return "no model calls"
    if set(found) == {"live"}:
        return "live"
    if "fake" in found:
        return "stand-in"
    return f"reused: {found['replayed']} of {sum(found.values())} answers"
