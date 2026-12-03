from typing import Literal, Protocol

RunState = Literal["draft", "queued", "running", "completed", "failed"]
RunEvent = Literal["submit", "claim", "start_demo", "complete", "requeue", "fail"]

_TRANSITIONS: dict[tuple[RunState, RunEvent], RunState] = {
    ("draft", "submit"): "queued",
    ("failed", "submit"): "queued",
    ("queued", "claim"): "running",
    ("draft", "start_demo"): "running",
    ("running", "complete"): "completed",
    ("running", "requeue"): "queued",
    ("running", "fail"): "failed",
}
IN_PROGRESS = frozenset({"queued", "running"})


class RunStatus(Protocol):
    status: RunState


def next_run_state(state: RunState, event: RunEvent) -> RunState | None:
    return _TRANSITIONS.get((state, event))


def advance_run(run: RunStatus, event: RunEvent) -> None:
    """Apply a legal transition after the caller locks and validates the run."""
    destination = next_run_state(run.status, event)
    if destination is None:
        raise ValueError(f"Cannot apply {event} to a {run.status} run.")
    run.status = destination
