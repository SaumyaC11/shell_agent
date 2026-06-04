from dataclasses import dataclass
from enum import Enum
from typing import Optional

from sandbox.docker_sandbox import ExecutionResult
from planner.planner import Step


class Status(Enum):
    SUCCESS = "success"
    WARNING = "warning"
    KNOWN_ERROR = "known_error"
    UNKNOWN_ERROR = "unknown_error"


@dataclass
class Observation:
    status: Status
    summary: str
    error_type: Optional[str]   # None on success/warning
    raw_stdout: str
    raw_stderr: str


# Patterns checked against combined stdout+stderr (case-insensitive).
# Order matters — more specific patterns first.
KNOWN_ERROR_PATTERNS = [
    ("timed out after",                        "timeout"),
    ("no matching distribution found",         "package_not_found"),
    ("could not find a version that satisfies","dependency_conflict"),
    ("resolutionimpossible",                   "dependency_conflict"),
    ("conflicting dependencies",               "dependency_conflict"),
    ("cannot install",                         "dependency_conflict"),
    ("command not found",                      "command_not_found"),
    ("externally-managed-environment",         "externally_managed"),
    ("modulenotfounderror",                    "import_error"),
    ("importerror",                            "import_error"),
    ("could not fetch url",                    "network_error"),
    ("connection timed out",                   "network_error"),
    ("network is unreachable",                 "network_error"),
    ("permission denied",                      "permission_denied"),
    ("no space left on device",                "disk_full"),
]

WARNING_PATTERNS = [
    "deprecationwarning",
    "userwarning",
    "futurewarning",
    "warning:",
]


def observe(result: ExecutionResult, step: Step) -> Observation:
    """
    Classify an ExecutionResult into a structured Observation.
    Never raises — worst case returns UNKNOWN_ERROR with full raw output.
    """
    try:
        return _classify(result, step)
    except Exception as e:
        return Observation(
            status=Status.UNKNOWN_ERROR,
            summary=f"Observer internal error: {e}",
            error_type=None,
            raw_stdout=result.stdout,
            raw_stderr=result.stderr,
        )


def _classify(result: ExecutionResult, step: Step) -> Observation:
    combined = (result.stdout + result.stderr).lower()

    if result.success:
        has_warning = any(p in combined for p in WARNING_PATTERNS)
        if has_warning:
            return Observation(
                status=Status.WARNING,
                summary="Command succeeded but warnings were detected in output",
                error_type=None,
                raw_stdout=result.stdout,
                raw_stderr=result.stderr,
            )
        return Observation(
            status=Status.SUCCESS,
            summary=f"Command exited 0. Expected: {step.expected_outcome}",
            error_type=None,
            raw_stdout=result.stdout,
            raw_stderr=result.stderr,
        )

    # failed — check known patterns
    for pattern, error_type in KNOWN_ERROR_PATTERNS:
        if pattern in combined:
            return Observation(
                status=Status.KNOWN_ERROR,
                summary=f"Recognised failure: {error_type.replace('_', ' ')}",
                error_type=error_type,
                raw_stdout=result.stdout,
                raw_stderr=result.stderr,
            )

    # failed but no pattern matched
    return Observation(
        status=Status.UNKNOWN_ERROR,
        summary=f"Command failed (exit={result.exit_code}) — cause unrecognised",
        error_type=None,
        raw_stdout=result.stdout,
        raw_stderr=result.stderr,
    )
