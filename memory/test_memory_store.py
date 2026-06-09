"""
Run this to verify the Memory Store is working before moving on.
No Docker or API calls needed — pure unit tests.

    cd learn_claude
    python -m memory.test_memory_store
"""

import os
import tempfile

from sandbox.docker_sandbox import ExecutionResult
from observer.observer import observe
from memory.memory_store import MemoryStore


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def make_result(stdout="", stderr="", exit_code=0) -> ExecutionResult:
    return ExecutionResult(stdout=stdout, stderr=stderr, exit_code=exit_code,
                           success=(exit_code == 0), duration_ms=500)


# ------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------

def run_tests():
    passed = 0
    failed = 0

    memory = MemoryStore()

    # Test 1: record a successful step → appears in get_history()
    obs1 = observe(make_result(stdout="Requirement already satisfied"))
    memory.record(
        thought="First I should update pip to ensure latest resolver",
        command="pip install --upgrade pip",
        description="Update pip",
        observation=obs1,
    )

    history = memory.get_history()
    if len(history) == 1 and history[0].status == "success":
        print("[PASS] successful step recorded -> get_history() returns 1 TAORecord")
        passed += 1
    else:
        print(f"[FAIL] expected 1 success record, got: {history}")
        failed += 1

    # Test 2: TAORecord preserves thought and command exactly
    record = history[0]
    if record.thought == "First I should update pip to ensure latest resolver" \
            and record.command == "pip install --upgrade pip":
        print("[PASS] TAORecord preserves thought and command")
        passed += 1
    else:
        print(f"[FAIL] thought/command mismatch: {record}")
        failed += 1

    # Test 3: record a failed step → error_type populated, status is known_error
    stderr = "ERROR: No matching distribution found for apache-airflow==99.0.0"
    obs2 = observe(make_result(stderr=stderr, exit_code=1))
    memory.record(
        thought="Install airflow at the requested version",
        command="pip install apache-airflow==99.0.0",
        description="Install airflow",
        observation=obs2,
    )

    history = memory.get_history()
    failed_record = history[1]
    if failed_record.status == "known_error" and failed_record.error_type == "package_not_found":
        print("[PASS] failed step has correct status and error_type")
        passed += 1
    else:
        print(f"[FAIL] expected known_error/package_not_found, got status={failed_record.status} error_type={failed_record.error_type}")
        failed += 1

    # Test 4: get_context() compact summary reflects successes and failures
    ctx = memory.get_context()
    if len(ctx["steps_completed"]) == 1 and len(ctx["steps_failed"]) == 1:
        print("[PASS] get_context() correctly splits completed vs failed")
        passed += 1
    else:
        print(f"[FAIL] get_context() mismatch: {ctx}")
        failed += 1

    # Test 5: get_context() has all expected keys
    required = {"steps_completed", "steps_failed", "errors_seen", "total_attempts"}
    if required.issubset(ctx.keys()):
        print("[PASS] get_context() has all required keys")
        passed += 1
    else:
        print(f"[FAIL] missing keys: {required - ctx.keys()}")
        failed += 1

    # Test 6: save/load round-trip — full history survives serialisation
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
        tmp_path = f.name

    try:
        memory.save(tmp_path)
        memory2 = MemoryStore()
        memory2.load(tmp_path)
        h2 = memory2.get_history()
        if len(h2) == 2 and h2[0].thought == history[0].thought:
            print(f"[PASS] save/load round-trip preserves {len(h2)} TAORecords")
            passed += 1
        else:
            print(f"[FAIL] round-trip mismatch: {h2}")
            failed += 1
    finally:
        os.unlink(tmp_path)

    # Test 7: Planner context — get_history() returns records in order
    obs3 = observe(make_result(stdout="airflow version 2.8.4"))
    memory.record(
        thought="Verify airflow is installed and runnable",
        command="airflow version",
        description="Verify airflow",
        observation=obs3,
    )
    history = memory.get_history()
    if [r.description for r in history] == ["Update pip", "Install airflow", "Verify airflow"]:
        print("[PASS] get_history() returns records in insertion order")
        passed += 1
    else:
        print(f"[FAIL] wrong order: {[r.description for r in history]}")
        failed += 1

    print()
    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Memory Store — READY")
    else:
        print("Fix the failures above before moving to Planner.")


if __name__ == "__main__":
    run_tests()
