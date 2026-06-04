"""
Run this to verify Component 4 is working before moving on.
No Docker or API calls needed — pure unit tests.

    cd learn_claude
    python -m observer.test_observer
"""

from sandbox.docker_sandbox import ExecutionResult
from planner.planner import Step
from observer.observer import observe, Status


def make_result(stdout="", stderr="", exit_code=0) -> ExecutionResult:
    return ExecutionResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        success=(exit_code == 0),
        duration_ms=100,
    )


def make_step(expected_outcome="should work") -> Step:
    return Step(index=1, description="test step", command="test", expected_outcome=expected_outcome)


def run_tests():
    passed = 0
    failed = 0

    step = make_step()

    # Test 1: clean success
    obs = observe(make_result(stdout="Successfully installed requests-2.31.0"), step)
    if obs.status == Status.SUCCESS and obs.error_type is None:
        print("[PASS] clean success -> SUCCESS")
        passed += 1
    else:
        print(f"[FAIL] expected SUCCESS, got {obs.status}")
        failed += 1

    # Test 2: success with warning
    obs = observe(make_result(stdout="done\nDeprecationWarning: old API"), step)
    if obs.status == Status.WARNING:
        print("[PASS] success + DeprecationWarning -> WARNING")
        passed += 1
    else:
        print(f"[FAIL] expected WARNING, got {obs.status}")
        failed += 1

    # Test 3: dependency conflict
    stderr = "ERROR: Cannot install apache-airflow==2.9.1 because these package versions have conflicting dependencies."
    obs = observe(make_result(stderr=stderr, exit_code=1), step)
    if obs.status == Status.KNOWN_ERROR and obs.error_type == "dependency_conflict":
        print(f"[PASS] pip conflict -> KNOWN_ERROR / dependency_conflict")
        passed += 1
    else:
        print(f"[FAIL] expected dependency_conflict, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 4: package not found
    stderr = "ERROR: No matching distribution found for apache-airflow==99.0.0"
    obs = observe(make_result(stderr=stderr, exit_code=1), step)
    if obs.status == Status.KNOWN_ERROR and obs.error_type == "package_not_found":
        print(f"[PASS] bad version -> KNOWN_ERROR / package_not_found")
        passed += 1
    else:
        print(f"[FAIL] expected package_not_found, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 5: command not found
    obs = observe(make_result(stderr="airflow: command not found", exit_code=127), step)
    if obs.status == Status.KNOWN_ERROR and obs.error_type == "command_not_found":
        print(f"[PASS] command not found -> KNOWN_ERROR / command_not_found")
        passed += 1
    else:
        print(f"[FAIL] expected command_not_found, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 6: timeout (from Executor)
    obs = observe(make_result(stderr="Command timed out after 60s", exit_code=-1), step)
    if obs.status == Status.KNOWN_ERROR and obs.error_type == "timeout":
        print(f"[PASS] executor timeout -> KNOWN_ERROR / timeout")
        passed += 1
    else:
        print(f"[FAIL] expected timeout, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 7: import error
    stderr = "ModuleNotFoundError: No module named 'airflow'"
    obs = observe(make_result(stderr=stderr, exit_code=1), step)
    if obs.status == Status.KNOWN_ERROR and obs.error_type == "import_error":
        print(f"[PASS] import error -> KNOWN_ERROR / import_error")
        passed += 1
    else:
        print(f"[FAIL] expected import_error, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 8: unknown error (no pattern matches)
    obs = observe(make_result(stderr="something totally unexpected happened", exit_code=1), step)
    if obs.status == Status.UNKNOWN_ERROR and obs.error_type is None:
        print(f"[PASS] unrecognised error -> UNKNOWN_ERROR")
        passed += 1
    else:
        print(f"[FAIL] expected UNKNOWN_ERROR, got {obs.status} / {obs.error_type}")
        failed += 1

    # Test 9: observer never crashes — even on junk input
    try:
        bad_result = ExecutionResult(stdout=None, stderr=None, exit_code=1, success=False, duration_ms=0)
        obs = observe(bad_result, step)
        print(f"[PASS] observer handles junk input gracefully -> {obs.status}")
        passed += 1
    except Exception as e:
        print(f"[FAIL] observer crashed on junk input: {e}")
        failed += 1

    print()
    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 4 (Observer) -- READY")
    else:
        print("Fix the failures above before moving to Component 5.")


if __name__ == "__main__":
    run_tests()
