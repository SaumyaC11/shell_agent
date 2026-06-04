"""
Run this to verify Component 2 is working before moving on.

    cd learn_claude
    python -m executor.test_executor
"""

import json
import os

from sandbox.docker_sandbox import DockerSandbox, SandboxError
from executor.executor import Executor


def run_tests():
    passed = 0
    failed = 0

    with DockerSandbox() as sandbox:
        executor = Executor(sandbox)

        # Test 1: successful command — [OK] printed, result.success True
        result = executor.run("echo hello world")
        if result.success and "hello world" in result.stdout:
            print("[PASS] successful command\n")
            passed += 1
        else:
            print(f"[FAIL] expected success, got exit={result.exit_code}\n")
            failed += 1

        # Test 2: failing command — [FAIL] printed, result.success False
        result = executor.run("ls /this_path_does_not_exist")
        if not result.success and result.exit_code != 0:
            print("[PASS] failing command captured correctly\n")
            passed += 1
        else:
            print(f"[FAIL] expected failure, got exit={result.exit_code}\n")
            failed += 1

        # Test 3: timeout — command takes longer than timeout_sec (explicit short timeout)
        print("(next command will intentionally time out after 2s...)")
        result = executor.run("sleep 30", timeout_sec=2)
        if not result.success and "timed out" in result.stderr:
            print("[PASS] timeout works correctly\n")
            passed += 1
        else:
            print(f"[FAIL] expected timeout, got success={result.success}\n")
            failed += 1

        # Test 4: session log file exists and has 3 entries
        log = executor.log_path()
        if os.path.exists(log):
            with open(log) as f:
                entries = json.load(f)
            if len(entries) == 3:
                print(f"[PASS] session log has {len(entries)} entries -> {log}\n")
                passed += 1
            else:
                print(f"[FAIL] expected 3 log entries, found {len(entries)}\n")
                failed += 1
        else:
            print(f"[FAIL] log file not found at {log}\n")
            failed += 1

        # Test 5: log entry structure is correct
        with open(log) as f:
            entries = json.load(f)
        first = entries[0]
        required_keys = {"timestamp", "command", "exit_code", "success", "duration_ms", "stdout", "stderr"}
        if required_keys.issubset(first.keys()):
            print(f"[PASS] log entry has all required fields\n")
            passed += 1
        else:
            missing = required_keys - first.keys()
            print(f"[FAIL] log entry missing keys: {missing}\n")
            failed += 1

    print("=" * 40)
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 2 (Executor) -- READY")
    else:
        print("Fix the failures above before moving to Component 3.")


if __name__ == "__main__":
    try:
        run_tests()
    except SandboxError as e:
        print(f"\n[ERROR] {e}")
