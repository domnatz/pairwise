from dataclasses import dataclass
from itertools import product
from unittest import TestCase

from pairwise.reconciliation.run_lifecycle import (
    RunEvent,
    RunState,
    advance_run,
    next_run_state,
)

STATES: tuple[RunState, ...] = ("draft", "queued", "running", "completed", "failed")
EVENTS: tuple[RunEvent, ...] = ("submit", "claim", "start_demo", "complete", "requeue", "fail")
EXPECTED = {
    ("draft", "submit"): "queued",
    ("failed", "submit"): "queued",
    ("queued", "claim"): "running",
    ("draft", "start_demo"): "running",
    ("running", "complete"): "completed",
    ("running", "requeue"): "queued",
    ("running", "fail"): "failed",
}


@dataclass
class Run:
    status: RunState


class RunLifecycleTest(TestCase):
    def test_every_state_and_event(self):
        for state, event in product(STATES, EVENTS):
            with self.subTest(state=state, event=event):
                expected = EXPECTED.get((state, event))
                self.assertEqual(next_run_state(state, event), expected)
                run = Run(state)
                if expected is None:
                    with self.assertRaises(ValueError):
                        advance_run(run, event)
                    self.assertEqual(run.status, state)
                else:
                    advance_run(run, event)
                    self.assertEqual(run.status, expected)
