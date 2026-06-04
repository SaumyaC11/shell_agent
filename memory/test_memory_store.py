"""
Run this to verify Component 6 is working before moving on.
No Docker or API calls needed — pure unit tests.

    cd learn_claude
    python -m memory.test_memory_store
"""

import json
import os
import tempfile

from sandbox.docker_sandbox import ExecutionResult
from planner.planner import Step
from observer.observer import observe
from reasoner.reasoner import Decision, Action
from memory.memory_store import MemoryStore


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def make_step(index, cmd="pip install airflow") -> Step:
    return Step(index=index, description=f"step {index}", command=cmd,
                expected_outcome="done")

def make_result(stdout="", stderr="", exit_code=0) -> ExecutionResult:
    return ExecutionResult(stdout=stdout, stderr=stderr, exit_code=exit_code,
                           success=(exit_code == 0), duration_ms=500)

def continue_decision():
    return Decision(action=Action.CONTINUE, next_command=None, explanation="OK")

def retry_decision(cmd):
    return Decision(action=Action.RETRY_WITH_FIX, next_command=cmd, explanation="Trying fix")

def give_up_decision():
    return Decision(action=Action.GIVE_UP, next_command=None, explanation="Cannot fix")


# ------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------

def run_tests():
    passed = 0
    failed = 0

    memory = MemoryStore()

    # Test 1: record a successful step → shows in steps_completed
    step1 = make_step(1)
    obs1 = observe(make_result(stdout="done"), step1)
    memory.record(step1, step1.command, obs1, continue_decision(), attempt=1)

    ctx = memory.get_context()
    if len(ctx["steps_completed"]) == 1 and len(ctx["steps_failed"]) == 0:
        print("[PASS] successful step recorded -> steps_completed")
        passed += 1
    else:
        print(f"[FAIL] expected 1 completed, got: {ctx}")
        failed += 1

    # Test 2: record a failed step → shows in steps_failed and errors_seen
    step2 = make_step(2)
    stderr = "ERROR: No matching distribution found for apache-airflow==99.0.0"
    obs2 = observe(make_result(stderr=stderr, exit_code=1), step2)
    memory.record(step2, step2.command, obs2, retry_decision("pip install apache-airflow"), attempt=1)

    ctx = memory.get_context()
    if len(ctx["steps_failed"]) == 1 and len(ctx["errors_seen"]) == 1:
        print("[PASS] failed step recorded -> steps_failed + errors_seen")
        passed += 1
    else:
        print(f"[FAIL] expected 1 failed + 1 error, got: {ctx}")
        failed += 1

    # Test 3: errors_for_step filters by step index
    errors = memory.errors_for_step(2)
    if len(errors) == 1 and errors[0].step_index == 2:
        print("[PASS] errors_for_step(2) returns only step 2 errors")
        passed += 1
    else:
        print(f"[FAIL] expected 1 error for step 2, got {len(errors)}")
        failed += 1

    # Test 4: total_attempts increments correctly
    memory.record(step2, "pip install apache-airflow", obs2, give_up_decision(), attempt=2)
    ctx = memory.get_context()
    if ctx["total_attempts"] == 3:
        print(f"[PASS] total_attempts = {ctx['total_attempts']}")
        passed += 1
    else:
        print(f"[FAIL] expected total_attempts=3, got {ctx['total_attempts']}")
        failed += 1

    # Test 5: save to file and load back — records survive round-trip
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
        tmp_path = f.name

    try:
        memory.save(tmp_path)
        memory2 = MemoryStore()
        memory2.load(tmp_path)
        ctx2 = memory2.get_context()
        if ctx2["total_attempts"] == ctx["total_attempts"]:
            print(f"[PASS] save/load round-trip -> {tmp_path}")
            passed += 1
        else:
            print(f"[FAIL] round-trip mismatch: {ctx2}")
            failed += 1
    finally:
        os.unlink(tmp_path)

    # Test 6: get_context() dict has all keys the Reasoner expects
    required = {"steps_completed", "steps_failed", "errors_seen", "total_attempts"}
    if required.issubset(ctx.keys()):
        print("[PASS] get_context() has all required keys")
        passed += 1
    else:
        print(f"[FAIL] missing keys: {required - ctx.keys()}")
        failed += 1

    print()
    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 6 (Memory Store) -- READY")
    else:
        print("Fix the failures above before moving to Component 7.")


if __name__ == "__main__":
    run_tests()
