import json
import os
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

import anthropic
from dotenv import load_dotenv

from observer.observer import Observation, Status
from planner.planner import Step

load_dotenv()

MAX_ATTEMPTS = 3  # give up after this many tries on the same step

SYSTEM_PROMPT = """You are the reasoning agent in an autonomous shell agent harness.
A command was just run inside a Docker sandbox. It failed. Your job is to decide what to do next.

You will receive:
- The original goal
- The full plan (ordered steps)
- Which step just failed
- The error type and raw output
- How many attempts have been made on this step

You must respond with ONLY a valid JSON object — no prose, no markdown — with exactly these keys:
  "action"        one of: "retry_with_fix" | "skip" | "give_up"
  "next_command"  the exact shell command to retry with (null if action is skip or give_up)
  "explanation"   one sentence explaining your decision

Action guide:
- "retry_with_fix"  You know how to fix it. Provide a corrected next_command.
- "skip"            The step failed but is non-critical and the goal can still succeed without it.
- "give_up"         You cannot fix this. The human must intervene.

Common fixes by error type:
- dependency_conflict  → try a lower version, add --constraint flag, or pin compatible versions
- package_not_found    → check spelling, try without version pin, or search for correct package name
- command_not_found    → the binary isn't on PATH yet; add install step or use full path
- timeout              → retry the same command once (network may have been slow)
- import_error         → package installed but not importable; try reinstalling or check PYTHONPATH
- network_error        → retry once; if it fails again, give_up

Never retry more than once for the same error type if the fix didn't work."""


class Action(Enum):
    CONTINUE = "continue"
    RETRY_WITH_FIX = "retry_with_fix"
    SKIP = "skip"
    GIVE_UP = "give_up"


@dataclass
class Decision:
    action: Action
    next_command: Optional[str]
    explanation: str


@dataclass
class ReasonContext:
    goal: str
    plan: List[Step]
    current_step: Step
    observation: Observation
    memory: dict
    attempt_number: int


class ReasonerError(Exception):
    pass


class Reasoner:
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ReasonerError("ANTHROPIC_API_KEY not set.")
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = os.getenv("MODEL", "claude-sonnet-4-6")

    def reason(self, context: ReasonContext) -> Decision:
        """
        Decide what to do next based on the observation.
        Short-circuits for SUCCESS/WARNING (no LLM call needed).
        Calls LLM only when a real error needs reasoning.
        """
        # SUCCESS and WARNING always continue — no LLM call needed
        if context.observation.status == Status.SUCCESS:
            return Decision(
                action=Action.CONTINUE,
                next_command=None,
                explanation="Step completed successfully.",
            )

        if context.observation.status == Status.WARNING:
            return Decision(
                action=Action.CONTINUE,
                next_command=None,
                explanation="Step completed with warnings — proceeding.",
            )

        # Hard stop after too many attempts — no point burning more API calls
        if context.attempt_number >= MAX_ATTEMPTS:
            return Decision(
                action=Action.GIVE_UP,
                next_command=None,
                explanation=f"Step failed {context.attempt_number} times. Giving up.",
            )

        # Error — call the LLM
        print(f"[REASON] {context.observation.error_type or 'unknown error'} — asking LLM what to do...")
        raw = self._call_llm(context)
        return self._parse(raw)

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _call_llm(self, context: ReasonContext) -> str:
        user_message = self._build_message(context)
        response = self.client.messages.create(
            model=self.model,
            max_tokens=512,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text

    def _build_message(self, context: ReasonContext) -> str:
        plan_summary = "\n".join(
            f"  [{s.index}] {s.description}: {s.command}" for s in context.plan
        )
        completed = context.memory.get("steps_completed", [])
        errors_seen = context.memory.get("errors_seen", [])

        return f"""Goal: {context.goal}

Full plan:
{plan_summary}

Current step [{context.current_step.index}/{len(context.plan)}]: {context.current_step.description}
Command that failed: {context.current_step.command}
Expected outcome: {context.current_step.expected_outcome}

Error type: {context.observation.error_type or "unknown"}
Error summary: {context.observation.summary}

Stderr:
{context.observation.raw_stderr[:500] if context.observation.raw_stderr else "(empty)"}

Stdout:
{context.observation.raw_stdout[:300] if context.observation.raw_stdout else "(empty)"}

Attempt number: {context.attempt_number} of {MAX_ATTEMPTS}
Steps completed so far: {completed}
Previous errors on this step: {errors_seen}"""

    def _parse(self, raw: str) -> Decision:
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1]).strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ReasonerError(f"LLM returned invalid JSON: {e}\nRaw: {raw}")

        action_str = data.get("action", "give_up")
        try:
            action = Action(action_str)
        except ValueError:
            action = Action.GIVE_UP

        return Decision(
            action=action,
            next_command=data.get("next_command"),
            explanation=data.get("explanation", ""),
        )
