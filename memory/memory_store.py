import json
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import List, Optional

from observer.observer import Observation, Status


@dataclass
class TAORecord:
    thought: str                # LLM's reasoning before choosing this command
    command: str                # shell command that was run
    description: str            # human-readable label
    status: str                 # success / warning / known_error / unknown_error
    observation_summary: str    # one-line summary of what happened
    stdout: str
    stderr: str
    error_type: Optional[str]   # e.g. "dependency_conflict", None on success
    timestamp: str


class MemoryStore:
    """
    Tracks the full Thought-Action-Observation history for the current session.
    Passed to the Planner on every call so each decision is informed by everything before it.
    """

    def __init__(self):
        self._records: List[TAORecord] = []

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def record(self, thought: str, command: str, description: str, observation: Observation):
        self._records.append(TAORecord(
            thought=thought,
            command=command,
            description=description,
            status=observation.status.value,
            observation_summary=observation.summary,
            stdout=observation.raw_stdout,
            stderr=observation.raw_stderr,
            error_type=observation.error_type,
            timestamp=datetime.now().isoformat(),
        ))

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_history(self) -> List[TAORecord]:
        """Full TAO history — passed to Planner.next_action() on every iteration."""
        return list(self._records)

    def get_context(self) -> dict:
        """Compact summary for session logging and display."""
        succeeded = [r for r in self._records if r.status in ("success", "warning")]
        failed = [r for r in self._records if r.status in ("known_error", "unknown_error")]
        return {
            "steps_completed": [f"{r.description}: {r.command}" for r in succeeded],
            "steps_failed": [f"{r.description} ({r.error_type or 'unknown'})" for r in failed],
            "errors_seen": [
                {"error_type": r.error_type, "command": r.command}
                for r in self._records if r.error_type
            ],
            "total_attempts": len(self._records),
        }

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self, path: str):
        with open(path, "w") as f:
            json.dump([asdict(r) for r in self._records], f, indent=2)

    def load(self, path: str):
        with open(path) as f:
            data = json.load(f)
        self._records = [TAORecord(**item) for item in data]
