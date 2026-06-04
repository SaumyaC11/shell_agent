import json
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import List, Optional

from observer.observer import Observation, Status
from planner.planner import Step
from reasoner.reasoner import Decision, Action


@dataclass
class StepRecord:
    step_index: int
    step_description: str
    command_run: str        # may differ from step.command if Reasoner suggested a fix
    exit_code: int
    success: bool
    status: str             # SUCCESS / WARNING / KNOWN_ERROR / UNKNOWN_ERROR
    error_type: Optional[str]
    action_taken: str       # CONTINUE / RETRY_WITH_FIX / SKIP / GIVE_UP
    explanation: str
    attempt: int
    duration_ms: int
    timestamp: str


class MemoryStore:
    """
    Tracks everything that has happened in the current session.
    Used by the Reasoner so it knows what was already tried and failed.
    """

    def __init__(self):
        self._records: List[StepRecord] = []
        self.attempts_on_current: int = 0

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def record(
        self,
        step: Step,
        command_run: str,
        observation: Observation,
        decision: Decision,
        attempt: int,
    ):
        record = StepRecord(
            step_index=step.index,
            step_description=step.description,
            command_run=command_run,
            exit_code=0 if observation.status == Status.SUCCESS else 1,
            success=observation.status in (Status.SUCCESS, Status.WARNING),
            status=observation.status.value,
            error_type=observation.error_type,
            action_taken=decision.action.value,
            explanation=decision.explanation,
            attempt=attempt,
            duration_ms=0,
            timestamp=datetime.now().isoformat(),
        )
        self._records.append(record)

    # ------------------------------------------------------------------
    # Read — used by Reasoner via get_context()
    # ------------------------------------------------------------------

    def get_context(self) -> dict:
        """Return a compact summary dict the Reasoner puts in ReasonContext.memory."""
        completed = [
            f"[{r.step_index}] {r.step_description}"
            for r in self._records
            if r.success and r.action_taken == Action.CONTINUE.value
        ]
        failed = [
            f"[{r.step_index}] {r.step_description} ({r.error_type or 'unknown'})"
            for r in self._records
            if not r.success
        ]
        errors_seen = [
            {"step": r.step_index, "error_type": r.error_type, "command": r.command_run}
            for r in self._records
            if r.error_type
        ]
        return {
            "steps_completed": completed,
            "steps_failed": failed,
            "errors_seen": errors_seen,
            "total_attempts": len(self._records),
        }

    def get_errors(self) -> List[StepRecord]:
        return [r for r in self._records if not r.success]

    def errors_for_step(self, step_index: int) -> List[StepRecord]:
        return [r for r in self._records if r.step_index == step_index and not r.success]

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self, path: str):
        with open(path, "w") as f:
            json.dump([asdict(r) for r in self._records], f, indent=2)

    def load(self, path: str):
        with open(path) as f:
            data = json.load(f)
        self._records = [StepRecord(**item) for item in data]
