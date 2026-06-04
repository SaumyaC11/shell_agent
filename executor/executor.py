import json
import os
import threading
import time
from datetime import datetime

from sandbox.docker_sandbox import DockerSandbox, ExecutionResult


class Executor:
    """
    Wraps DockerSandbox with three additions:
      1. Timeout — kills the wait after timeout_sec, returns a TIMEOUT result
      2. Terminal logging — prints [EXEC] / [OK] / [FAIL] / [TIMEOUT] lines
      3. Session log — every command + result written to logs/session_<id>.json
    """

    def __init__(self, sandbox: DockerSandbox, log_dir: str = "logs"):
        self.sandbox = sandbox
        self.log_dir = log_dir
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._log_entries = []
        os.makedirs(log_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, command: str, timeout_sec: int = 300) -> ExecutionResult:
        print(f"[EXEC] {command}")
        result = self._run_with_timeout(command, timeout_sec)
        self._print_result(result, timeout_sec)
        self._append_log(command, result)
        return result

    def log_path(self) -> str:
        return os.path.join(self.log_dir, f"session_{self.session_id}.json")

    # ------------------------------------------------------------------
    # Timeout via daemon thread + container kill
    # When a timeout fires we kill all processes in the container so
    # no zombie holds locks (e.g. dpkg lock from a timed-out apt-get).
    # ------------------------------------------------------------------

    def _run_with_timeout(self, command: str, timeout_sec: int) -> ExecutionResult:
        result_holder = [None]
        start_time = time.time()

        def target():
            result_holder[0] = self.sandbox.execute(command)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout=timeout_sec)

        if thread.is_alive():
            duration_ms = int((time.time() - start_time) * 1000)
            # Kill all user processes in the container so locks are released
            # before the next command runs. Ignore errors if container is gone.
            try:
                self.sandbox.execute("kill -9 -1")
            except Exception:
                pass
            return ExecutionResult(
                stdout="",
                stderr=f"Command timed out after {timeout_sec}s",
                exit_code=-1,
                success=False,
                duration_ms=duration_ms,
            )

        return result_holder[0]

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------

    def _print_result(self, result: ExecutionResult, timeout_sec: int):
        timed_out = not result.success and f"timed out after {timeout_sec}s" in result.stderr

        if timed_out:
            print(f"[TIMEOUT] exceeded {timeout_sec}s")
        elif result.success:
            print(f"[OK]     exit=0  {result.duration_ms}ms")
        else:
            print(f"[FAIL]   exit={result.exit_code}  {result.duration_ms}ms")
            if result.stderr:
                # show first 300 chars so long stack traces don't flood the terminal
                snippet = result.stderr.strip()[:300]
                print(f"         stderr: {snippet}")

    def _append_log(self, command: str, result: ExecutionResult):
        entry = {
            "timestamp": datetime.now().isoformat(),
            "command": command,
            "exit_code": result.exit_code,
            "success": result.success,
            "duration_ms": result.duration_ms,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        self._log_entries.append(entry)
        with open(self.log_path(), "w") as f:
            json.dump(self._log_entries, f, indent=2)
