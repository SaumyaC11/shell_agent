"""
Run this to verify the Planner is working before moving on.
Makes real API calls — requires ANTHROPIC_API_KEY in .env.

    cd learn_claude
    python -m planner.test_planner
"""

from planner.planner import Planner, PlannerError, NextAction
from memory.memory_store import TAORecord
from datetime import datetime


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def make_tao(thought, command, status, stdout="", stderr="", error_type=None) -> TAORecord:
    return TAORecord(
        thought=thought,
        command=command,
        description=command[:40],
        status=status,
        observation_summary=f"Command exited 0" if status == "success" else f"Failed: {error_type}",
        stdout=stdout,
        stderr=stderr,
        error_type=error_type,
        timestamp=datetime.now().isoformat(),
    )


def check_action(action: NextAction) -> bool:
    return (
        isinstance(action.thought, str) and action.thought
        and isinstance(action.is_done, bool)
        and isinstance(action.give_up, bool)
    )


# ------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------

def run_tests():
    passed = 0
    failed = 0

    planner = Planner()

    # Test 1: empty history -> first action has all required fields and is not done
    print("Test 1: first action for a simple goal (empty history)")
    action = planner.next_action("install the requests library", history=[])
    if check_action(action) and not action.is_done and action.command:
        print(f"[PASS] first action returned")
        print(f"       thought:  {action.thought}")
        print(f"       command:  {action.command}")
        print(f"       desc:     {action.description}")
        passed += 1
    else:
        print(f"[FAIL] bad first action: {action}")
        failed += 1

    print()

    # Test 2: history shows CUDA not found -> next command should NOT use CUDA index URL
    print("Test 2: reacts to 'No CUDA' observation (core ReAct test)")
    history = [
        make_tao(
            thought="First update pip",
            command="pip install --upgrade pip",
            status="success",
            stdout="Requirement already satisfied: pip",
        ),
        make_tao(
            thought="Check if CUDA is available before choosing torch variant",
            command="nvcc --version",
            status="success",
            stdout="No CUDA toolkit found, will install CPU-only PyTorch",
        ),
    ]
    action = planner.next_action("install pytorch", history=history)
    uses_cuda_url = "cu1" in action.command or "cu12" in action.command
    if check_action(action) and not uses_cuda_url:
        print(f"[PASS] reacted to No CUDA -> chose CPU-friendly command")
        print(f"       thought:  {action.thought}")
        print(f"       command:  {action.command}")
        passed += 1
    else:
        print(f"[FAIL] still used CUDA URL despite 'No CUDA' in stdout")
        print(f"       command:  {action.command}")
        failed += 1

    print()

    # Test 3: history shows goal fully achieved -> is_done=True, give_up=False
    print("Test 3: recognises goal is achieved -> is_done=True")
    history = [
        make_tao(
            thought="Update pip first",
            command="pip install --upgrade pip",
            status="success",
            stdout="Requirement already satisfied: pip",
        ),
        make_tao(
            thought="Install requests",
            command="pip install requests",
            status="success",
            stdout="Successfully installed requests-2.31.0",
        ),
        make_tao(
            thought="Verify requests is importable",
            command="python -c \"import requests; print(requests.__version__)\"",
            status="success",
            stdout="2.31.0",
        ),
    ]
    action = planner.next_action("install the requests library", history=history)
    if action.is_done and not action.give_up and action.final_message:
        print(f"[PASS] is_done=True, give_up=False")
        print(f"       thought:       {action.thought}")
        print(f"       final_message: {action.final_message}")
        passed += 1
    else:
        print(f"[FAIL] expected is_done=True give_up=False, got is_done={action.is_done} give_up={action.give_up}")
        print(f"       thought: {action.thought}")
        failed += 1

    print()
    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Planner -- READY")
    else:
        print("Fix the failures above before moving to Orchestrator.")


if __name__ == "__main__":
    try:
        run_tests()
    except PlannerError as e:
        print(f"\n[ERROR] {e}")
