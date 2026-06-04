"""
Run this to verify Component 5 is working before moving on.
Tests 1-3 are instant (no LLM call). Tests 4-5 call the API.

    cd learn_claude
    python -m reasoner.test_reasoner
"""

from sandbox.docker_sandbox import ExecutionResult
from planner.planner import Step
from observer.observer import observe, Status
from reasoner.reasoner import Reasoner, ReasonContext, Action, Decision


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def make_step(index=1, cmd="pip install airflow") -> Step:
    return Step(index=index, description="test step", command=cmd,
                expected_outcome="package installed")

def make_result(stdout="", stderr="", exit_code=0) -> ExecutionResult:
    return ExecutionResult(stdout=stdout, stderr=stderr, exit_code=exit_code,
                           success=(exit_code == 0), duration_ms=100)

def make_context(observation, attempt=1, goal="install airflow", step=None) -> ReasonContext:
    step = step or make_step()
    plan = [step, Step(index=2, description="verify", command="airflow version",
                       expected_outcome="version printed")]
    return ReasonContext(
        goal=goal,
        plan=plan,
        current_step=step,
        observation=observation,
        memory={"steps_completed": [], "errors_seen": []},
        attempt_number=attempt,
    )


# ------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------

def run_tests():
    passed = 0
    failed = 0
    reasoner = Reasoner()

    # Test 1: SUCCESS observation → CONTINUE with no LLM call (instant)
    obs = observe(make_result(stdout="Successfully installed airflow-2.8.0"), make_step())
    decision = reasoner.reason(make_context(obs))
    if decision.action == Action.CONTINUE:
        print("[PASS] SUCCESS observation -> CONTINUE (no LLM call)")
        passed += 1
    else:
        print(f"[FAIL] expected CONTINUE, got {decision.action}")
        failed += 1

    # Test 2: WARNING observation → CONTINUE with no LLM call (instant)
    obs = observe(make_result(stdout="done\nDeprecationWarning: old API"), make_step())
    decision = reasoner.reason(make_context(obs))
    if decision.action == Action.CONTINUE:
        print("[PASS] WARNING observation -> CONTINUE (no LLM call)")
        passed += 1
    else:
        print(f"[FAIL] expected CONTINUE, got {decision.action}")
        failed += 1

    # Test 3: attempt >= MAX_ATTEMPTS → GIVE_UP with no LLM call (instant)
    obs = observe(make_result(stderr="some error", exit_code=1), make_step())
    decision = reasoner.reason(make_context(obs, attempt=3))
    if decision.action == Action.GIVE_UP:
        print("[PASS] max attempts reached -> GIVE_UP (no LLM call)")
        passed += 1
    else:
        print(f"[FAIL] expected GIVE_UP, got {decision.action}")
        failed += 1

    print()
    print("(Tests 4-5 call the LLM...)")
    print()

    # Test 4: dependency conflict → LLM should suggest RETRY_WITH_FIX
    stderr = "ERROR: Cannot install apache-airflow==2.9.1 because these package versions have conflicting dependencies."
    obs = observe(make_result(stderr=stderr, exit_code=1), make_step())
    decision = reasoner.reason(make_context(obs, attempt=1))
    if decision.action in (Action.RETRY_WITH_FIX, Action.GIVE_UP):
        print(f"[PASS] dependency conflict -> {decision.action.value}")
        print(f"       explanation: {decision.explanation}")
        if decision.next_command:
            print(f"       fix command: {decision.next_command}")
        passed += 1
    else:
        print(f"[FAIL] unexpected action: {decision.action}")
        failed += 1

    print()

    # Test 5: package not found → LLM should suggest RETRY_WITH_FIX or GIVE_UP
    stderr = "ERROR: No matching distribution found for apache-airflow==99.0.0"
    obs = observe(make_result(stderr=stderr, exit_code=1), make_step())
    decision = reasoner.reason(make_context(obs, attempt=1))
    if decision.action in (Action.RETRY_WITH_FIX, Action.GIVE_UP):
        print(f"[PASS] package not found -> {decision.action.value}")
        print(f"       explanation: {decision.explanation}")
        if decision.next_command:
            print(f"       fix command: {decision.next_command}")
        passed += 1
    else:
        print(f"[FAIL] unexpected action: {decision.action}")
        failed += 1

    print()
    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 5 (Reasoner) -- READY")
    else:
        print("Fix the failures above before moving to Component 6.")


if __name__ == "__main__":
    try:
        run_tests()
    except Exception as e:
        print(f"\n[ERROR] {e}")
