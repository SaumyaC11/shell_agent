import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import List

from executor.executor import Executor
from memory.memory_store import MemoryStore
from observer.observer import observe, Status
from planner.planner import Planner, Step
from reasoner.reasoner import Action, ReasonContext, Reasoner
from sandbox.docker_sandbox import DockerSandbox, SandboxError

MAX_RETRIES_PER_STEP = 3


@dataclass
class OrchestratorResult:
    success: bool
    steps_completed: int
    steps_failed: int
    final_message: str
    log_path: str


class Orchestrator:
    """
    Wires Planner → [Executor → Observer → Reasoner] loop → Memory.
    Entry point: orchestrator.run(goal)
    """

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)

    def run(self, goal: str) -> OrchestratorResult:
        self._header(goal)

        planner = Planner()
        reasoner = Reasoner()
        memory = MemoryStore()

        steps: List[Step] = planner.plan(goal)
        self._print_plan(steps)

        steps_completed = 0
        steps_failed = 0
        log_path = ""

        with DockerSandbox() as sandbox:
            executor = Executor(sandbox, log_dir=self.log_dir)
            log_path = executor.log_path()

            for step in steps:
                self._step_header(step, len(steps))
                current_command = step.command
                attempt = 0
                step_done = False

                while not step_done:
                    attempt += 1

                    # ACT
                    result = executor.run(current_command)

                    # OBSERVE
                    obs = observe(result, step)

                    # REASON
                    context = ReasonContext(
                        goal=goal,
                        plan=steps,
                        current_step=step,
                        observation=obs,
                        memory=memory.get_context(),
                        attempt_number=attempt,
                    )
                    decision = reasoner.reason(context)

                    # RECORD
                    memory.record(step, current_command, obs, decision, attempt)

                    # DECIDE
                    if decision.action == Action.CONTINUE:
                        self._print_step_done(step, attempt)
                        steps_completed += 1
                        step_done = True

                    elif decision.action == Action.RETRY_WITH_FIX:
                        if attempt >= MAX_RETRIES_PER_STEP:
                            # safety valve: stop retrying even if Reasoner says retry
                            self._print_give_up(step, decision.explanation)
                            steps_failed += 1
                            self._merge_log(log_path, memory)
                            return self._result(
                                success=False,
                                steps_completed=steps_completed,
                                steps_failed=steps_failed,
                                message=f"Gave up on step {step.index} after {attempt} attempts. "
                                        f"Reason: {decision.explanation}",
                                log_path=log_path,
                                memory=memory,
                            )
                        # swap in the fix command and loop
                        next_cmd = decision.next_command or current_command
                        print(f"[RETRY]  attempt {attempt + 1} — {decision.explanation}")
                        print(f"         new cmd: {next_cmd}")
                        current_command = next_cmd

                    elif decision.action == Action.SKIP:
                        print(f"[SKIP]   step {step.index} skipped — {decision.explanation}")
                        step_done = True

                    elif decision.action == Action.GIVE_UP:
                        self._print_give_up(step, decision.explanation)
                        steps_failed += 1
                        self._merge_log(log_path, memory)
                        return self._result(
                            success=False,
                            steps_completed=steps_completed,
                            steps_failed=steps_failed,
                            message=f"Could not complete step {step.index}: {decision.explanation}",
                            log_path=log_path,
                            memory=memory,
                        )

        self._merge_log(log_path, memory)

        return self._result(
            success=True,
            steps_completed=steps_completed,
            steps_failed=steps_failed,
            message=f"Goal achieved in {steps_completed} steps.",
            log_path=log_path,
            memory=memory,
        )

    # ------------------------------------------------------------------
    # Print helpers
    # ------------------------------------------------------------------

    def _header(self, goal: str):
        print()
        print("=" * 50)
        print(f"  Agent Harness")
        print(f"  Goal: {goal}")
        print("=" * 50)

    def _print_plan(self, steps: List[Step]):
        print(f"\n[PLAN]  {len(steps)} steps:")
        for s in steps:
            print(f"        [{s.index}] {s.description}")
        print()

    def _step_header(self, step: Step, total: int):
        print(f"--- Step {step.index}/{total}: {step.description} ---")

    def _print_step_done(self, step: Step, attempts: int):
        retry_note = f" ({attempts - 1} retry)" if attempts > 1 else ""
        print(f"[DONE]  step {step.index} complete{retry_note}\n")

    def _print_give_up(self, step: Step, explanation: str):
        print(f"[GIVE UP] step {step.index} failed - {explanation}")

    def _merge_log(self, log_path: str, memory: MemoryStore):
        """Append the memory summary into the executor's session log — one file total."""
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

    def _result(self, success, steps_completed, steps_failed, message, log_path, memory) -> OrchestratorResult:
        print()
        print("=" * 50)
        status = "SUCCESS" if success else "FAILED"
        print(f"  {status}")
        print(f"  {message}")
        print(f"  Steps completed : {steps_completed}")
        print(f"  Steps failed    : {steps_failed}")
        print(f"  Session log     : {log_path}")
        print("=" * 50)
        print()
        return OrchestratorResult(
            success=success,
            steps_completed=steps_completed,
            steps_failed=steps_failed,
            final_message=message,
            log_path=log_path,
        )
