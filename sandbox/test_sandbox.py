"""
Run this to verify Component 1 is working before moving on.

    cd learn_claude
    python -m sandbox.test_sandbox
"""

from sandbox.docker_sandbox import DockerSandbox, SandboxError


def run_tests():
    passed = 0
    failed = 0

    with DockerSandbox() as sandbox:

        # Test 1: basic echo
        result = sandbox.execute("echo hello")
        if result.stdout.strip() == "hello" and result.success:
            print(f"[PASS] echo hello -> '{result.stdout.strip()}'  ({result.duration_ms}ms)")
            passed += 1
        else:
            print(f"[FAIL] echo hello -> stdout='{result.stdout}' exit={result.exit_code}")
            failed += 1

        # Test 2: command that fails
        result = sandbox.execute("cat this_file_does_not_exist.txt")
        if not result.success and result.exit_code != 0:
            print(f"[PASS] failing command -> exit_code={result.exit_code}, stderr='{result.stderr.strip()}'")
            passed += 1
        else:
            print(f"[FAIL] expected failure but got exit_code={result.exit_code}")
            failed += 1

        # Test 3: stdout and stderr are separate
        result = sandbox.execute("echo to_stdout; echo to_stderr >&2")
        if "to_stdout" in result.stdout and "to_stderr" in result.stderr:
            print(f"[PASS] stdout/stderr separation works")
            passed += 1
        else:
            print(f"[FAIL] stdout='{result.stdout}' stderr='{result.stderr}'")
            failed += 1

        # Test 4: Python is available in the container
        result = sandbox.execute("python3 --version")
        if result.success and "Python" in (result.stdout + result.stderr):
            version = (result.stdout + result.stderr).strip()
            print(f"[PASS] python available -> {version}  ({result.duration_ms}ms)")
            passed += 1
        else:
            print(f"[FAIL] python not available in container")
            failed += 1

        # Test 5: pip install works (this exercises the real use case)
        print("[    ] pip install requests (may take 10-30s)...", end="", flush=True)
        result = sandbox.execute("pip install requests --quiet")
        if result.success:
            print(f"\r[PASS] pip install requests OK  ({result.duration_ms}ms)        ")
            passed += 1
        else:
            print(f"\r[FAIL] pip install requests exit={result.exit_code}\n{result.stderr[:300]}")
            failed += 1

        # Test 6: state persists between commands (requests installed above is importable)
        result = sandbox.execute("python3 -c \"import requests; print(requests.__version__)\"")
        if result.success:
            print(f"[PASS] installed package persists across commands -> requests {result.stdout.strip()}")
            passed += 1
        else:
            print(f"[FAIL] installed package not importable: {result.stderr.strip()}")
            failed += 1

    print(f"\n{'='*40}")
    print(f"Results: {passed} passed, {failed} failed")
    if failed == 0:
        print("Component 1 (Docker Sandbox) — READY")
    else:
        print("Fix the failures above before moving to Component 2.")


if __name__ == "__main__":
    try:
        run_tests()
    except SandboxError as e:
        print(f"\n[ERROR] {e}")
