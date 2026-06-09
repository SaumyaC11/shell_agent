import json
import os
from dataclasses import dataclass
from datetime import datetime

from executor.executor import Executor
from memory.memory_store import MemoryStore
from observer.observer import observe
from planner.planner import Planner, NextAction
from sandbox.docker_sandbox import DockerSandbox

MAX_STEPS = 20  # safety valve — prevents infinite loops


@dataclass
class OrchestratorResult:
    success: bool
    steps_completed: int
    steps_failed: int
    final_message: str
    log_path: str


class Orchestrator:
    """
    True ReAct loop: Thought -> Act -> Observe -> repeat until done or MAX_STEPS.
    No upfront plan. The Planner sees the full TAO history on every iteration
    and decides the single next action based on what actually happened.
    """

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)

    def run(self, goal: str) -> OrchestratorResult:
        self._header(goal)

        planner = Planner()
        memory = MemoryStore()
        step_num = 0
        log_path = ""

        with DockerSandbox() as sandbox:
            executor = Executor(sandbox, log_dir=self.log_dir)
            log_path = executor.log_path()

            while step_num < MAX_STEPS:
                step_num += 1

                # THINK — LLM sees full history and decides next action
                action = planner.next_action(goal, memory.get_history())

                if action.is_done:
                    self._merge_log(log_path, memory)
                    if action.give_up:
                        return self._result(
                            success=False,
                            memory=memory,
                            message=f"Agent gave up: {action.final_message}",
                            log_path=log_path,
                        )
                    return self._result(
                        success=True,
                        memory=memory,
                        message=action.final_message,
                        log_path=log_path,
                    )

                # ACT
                self._print_action(step_num, action)
                result = executor.run(action.command)

                # OBSERVE
                obs = observe(result)

                # RECORD — full TAO entry into memory for the next iteration
                memory.record(
                    thought=action.thought,
                    command=action.command,
                    description=action.description,
                    observation=obs,
                )

        # MAX_STEPS reached without the agent declaring done
        self._merge_log(log_path, memory)
        return self._result(
            success=False,
            memory=memory,
            message=f"Reached {MAX_STEPS} steps without completing the goal.",
            log_path=log_path,
        )

    # ------------------------------------------------------------------
    # Print helpers
    # ------------------------------------------------------------------

    def _header(self, goal: str):
        print()
        print("=" * 60)
        print(f"  Agent Harness — true ReAct loop")
        print(f"  Goal: {goal}")
        print("=" * 60)

    def _print_action(self, step_num: int, action: NextAction):
        print(f"\n[STEP {step_num}]")
        print(f"  Thought: {action.thought}")
        print(f"  Command: {action.command}")

    def _merge_log(self, log_path: str, memory: MemoryStore):
        """Merge the TAO history summary into the executor's session log."""
        try:
            with open(log_path) as f:
                commands = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            commands = []

        merged = {
            "commands": commands,
            "summary": memory.get_context(),
        }
        with open(log_path, "w") as f:
            json.dump(merged, f, indent=2)

    def _result(self, success: bool, memory: MemoryStore, message: str, log_path: str) -> OrchestratorResult:
        history = memory.get_history()
        steps_completed = sum(1 for r in history if r.status in ("success", "warning"))
        steps_failed = sum(1 for r in history if r.status in ("known_error", "unknown_error"))

        print()
        print("=" * 60)
        print(f"  {'SUCCESS' if success else 'FAILED'}")
        print(f"  {message}")
        print(f"  Steps completed : {steps_completed}")
        print(f"  Steps failed    : {steps_failed}")
        print(f"  Session log     : {log_path}")
        print("=" * 60)
        print()

        return OrchestratorResult(
            success=success,
            steps_completed=steps_completed,
            steps_failed=steps_failed,
            final_message=message,
            log_path=log_path,
        )
