import time
from dataclasses import dataclass

import docker
from docker.errors import DockerException, NotFound


@dataclass
class ExecutionResult:
    stdout: str
    stderr: str
    exit_code: int
    success: bool
    duration_ms: int


class SandboxError(Exception):
    pass


class DockerSandbox:
    """
    A Docker container we can send shell commands into and get structured output back.
    Nothing executed here touches the host machine.
    """

    def __init__(self, image: str = "python:3.11-slim"):
        self.image = image
        self.client = None
        self.container = None

    def start(self):
        """Spin up the sandbox container."""
        try:
            self.client = docker.from_env()
            self.client.ping()
        except DockerException as e:
            raise SandboxError(
                f"Cannot connect to Docker. Is Docker Desktop running?\nDetails: {e}"
            )

        print(f"[SANDBOX] Pulling image '{self.image}' (first run may take a minute)...")
        try:
            self.client.images.pull(self.image)
        except DockerException:
            # image already exists locally — that's fine
            pass

        self.container = self.client.containers.run(
            self.image,
            command="tail -f /dev/null",  # keep container alive between commands
            detach=True,
        )
        print(f"[SANDBOX] Container started: {self.container.short_id}")

    def execute(self, command: str) -> ExecutionResult:
        """
        Run a shell command inside the sandbox.
        Returns structured ExecutionResult regardless of success or failure.
        """
        if self.container is None:
            raise SandboxError("Sandbox not started. Call start() first.")

        start_time = time.time()

        try:
            exit_code, output = self.container.exec_run(
                cmd=["sh", "-c", command],
                demux=True,  # splits stdout and stderr into separate streams
            )
            stdout = output[0].decode("utf-8", errors="replace") if output[0] else ""
            stderr = output[1].decode("utf-8", errors="replace") if output[1] else ""
        except DockerException as e:
            duration_ms = int((time.time() - start_time) * 1000)
            return ExecutionResult(
                stdout="",
                stderr=str(e),
                exit_code=-1,
                success=False,
                duration_ms=duration_ms,
            )

        duration_ms = int((time.time() - start_time) * 1000)
        return ExecutionResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            success=(exit_code == 0),
            duration_ms=duration_ms,
        )

    def stop(self):
        """Stop and remove the container."""
        if self.container is not None:
            try:
                self.container.stop(timeout=5)
                self.container.remove()
                print("[SANDBOX] Container stopped and removed.")
            except (DockerException, NotFound):
                pass
            finally:
                self.container = None

    # context manager support: `with DockerSandbox() as s:`
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.stop()
