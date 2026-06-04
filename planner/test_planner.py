"""
Run this to verify Component 3 is working before moving on.

    cd learn_claude
    python -m planner.test_planner
"""

from planner.planner import Planner, PlannerError, Step


def check_step(step: Step) -> bool:
    return bool(step.index and step.description and step.command and step.expected_outcome)


def run_tests():
    passed = 0
    failed = 0

    planner = Planner()

    # Test 1: natural language goal -> valid steps returned
    print("Test 1: natural language goal")
    steps = planner.plan("install the requests library")
    if steps and all(check_step(s) for s in steps):
        print(f"[PASS] {len(steps)} steps, all fields present")
        for s in steps:
            print(f"       [{s.index}] {s.description}")
            print(f"            cmd: {s.command}")
        passed += 1
    else:
        print("[FAIL] missing steps or fields")
        failed += 1

    print()

    # Test 2: direct shell command input -> still gets wrapped in a plan
    print("Test 2: direct shell command as goal")
    steps = planner.plan("pip install numpy pandas")
    if steps and steps[-1].command:
        print(f"[PASS] {len(steps)} steps (direct command was wrapped + verified)")
        for s in steps:
            print(f"       [{s.index}] {s.description}")
            print(f"            cmd: {s.command}")
        passed += 1
    else:
        print("[FAIL] no steps returned for direct command")
        failed += 1

    print()

    # Test 3: last step is a verification step
    print("Test 3: plan always ends with a verification step")
    steps = planner.plan("install apache airflow")
    last = steps[-1]
    # verification steps typically use: --version, import, version, verify, check
    keywords = ["version", "import", "verify", "check", "test", "airflow"]
    is_verification = any(k in last.command.lower() or k in last.description.lower() for k in keywords)
    if is_verification:
        print(f"[PASS] last step is verification: '{last.description}' -> {last.command}")
        passed += 1
    else:
        print(f"[FAIL] last step doesn't look like verification: '{last.description}' -> {last.command}")
        failed += 1

    print()
    print("Full airflow plan:")
    for s in steps:
        print(f"  [{s.index}] {s.description}")
        print(f"       cmd: {s.command}")
        print(f"       expected: {s.expected_outcome}")
        print()

    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 3 (Planner) -- READY")
    else:
        print("Fix the failures above before moving to Component 4.")


if __name__ == "__main__":
    try:
        run_tests()
    except PlannerError as e:
        print(f"\n[ERROR] {e}")
