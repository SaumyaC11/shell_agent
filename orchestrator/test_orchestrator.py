"""
End-to-end integration test for the Orchestrator.
Runs a real goal through the full true ReAct loop: Planner -> Docker -> Observer -> repeat.
Requires Docker running and ANTHROPIC_API_KEY in .env.

    cd learn_claude
    python -m orchestrator.test_orchestrator
"""

from orchestrator.orchestrator import Orchestrator


def run_tests():
    passed = 0
    failed = 0
    orchestrator = Orchestrator()

    # Test 1: simple goal that should succeed cleanly with no retries
    print("Test 1: install the requests library (should succeed with no errors)")
    result = orchestrator.run("install the requests library and verify it is importable")

    if result.success and result.steps_completed >= 1:
        print(f"[PASS] goal succeeded in {result.steps_completed} steps, log: {result.log_path}")
        passed += 1
    else:
        print(f"[FAIL] expected success, got: {result.final_message}")
        failed += 1

    print()

    # Test 2: direct shell command input (not natural language)
    print("Test 2: direct command input 'pip install httpx'")
    result = orchestrator.run("pip install httpx")

    if result.success:
        print(f"[PASS] direct command succeeded — {result.steps_completed} steps")
        passed += 1
    else:
        print(f"[FAIL] expected success, got: {result.final_message}")
        failed += 1

    print()
    print("=" * 50)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Orchestrator -- READY")
    else:
        print("Fix the failures above before moving to the CLI.")


if __name__ == "__main__":
    try:
        run_tests()
    except Exception as e:
        print(f"\n[ERROR] {e}")
        raise
