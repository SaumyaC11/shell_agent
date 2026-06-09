import json
import os
from dataclasses import dataclass
from typing import List

import anthropic
from dotenv import load_dotenv

from memory.memory_store import TAORecord

load_dotenv()

SYSTEM_PROMPT = """You are an autonomous shell agent running inside a Python 3.11 Docker container (Debian-based, no sudo needed).

Your job: given a goal and the full history of everything done so far, decide the single next shell command to run — or declare the goal achieved or unachievable.

You will receive the goal and a history of previous steps. Each history entry shows your prior thought, the command that was run, the result status, and the raw output.

Output rules — follow exactly:
- Return ONLY a valid JSON object. No prose, no markdown, no code fences.
- The object must have exactly these keys:
    "thought"          your reasoning about the current state and what to do next
    "command"          the exact shell command to run (empty string if is_done is true)
    "description"      short human-readable label for this action (empty string if is_done is true)
    "expected_outcome" one sentence on what success looks like (empty string if is_done is true)
    "is_done"          true if the goal is achieved OR you are giving up, false otherwise
    "give_up"          true only when you cannot proceed and need human help (always paired with is_done: true)
    "final_message"    a summary sentence when is_done is true, otherwise empty string

Decision rules:
- Read the history carefully. If a command already succeeded, do not repeat it.
- If a command failed, understand WHY from the output and try a genuinely different approach.
- React to what you actually observe: if stdout says "No CUDA found", use CPU-only alternatives next.
- If you have tried multiple approaches and none work, set is_done=true, give_up=true and explain clearly.
- When you can confirm the goal is achieved (version printed, import succeeds, service running), set is_done=true, give_up=false.
- Use pip for Python packages. Use apt-get -y for system packages.
- Keep commands atomic — one logical action per command."""


@dataclass
class NextAction:
    thought: str
    command: str
    description: str
    expected_outcome: str
    is_done: bool
    give_up: bool
    final_message: str


class PlannerError(Exception):
    pass


class Planner:
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise PlannerError(
                "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
            )
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = os.getenv("MODEL", "claude-sonnet-4-6")

    def next_action(self, goal: str, history: List[TAORecord]) -> NextAction:
        """Given the goal and full TAO history, return the single next action to take."""
        step_num = len(history) + 1
        print(f"[PLAN]  Step {step_num} — thinking...")
        raw = self._call_llm(goal, history)
        return self._parse(raw, goal, history)

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _call_llm(self, goal: str, history: List[TAORecord]) -> str:
        user_message = self._build_message(goal, history)
        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text

    def _build_message(self, goal: str, history: List[TAORecord]) -> str:
        if not history:
            history_text = "(none — this is the first step)"
        else:
            parts = []
            for i, record in enumerate(history, 1):
                stdout_preview = record.stdout[:400].strip() if record.stdout.strip() else "(empty)"
                stderr_preview = record.stderr[:200].strip() if record.stderr.strip() else "(empty)"
                parts.append(
                    f"--- Step {i} ---\n"
                    f"Thought: {record.thought}\n"
                    f"Command: {record.command}\n"
                    f"Status: {record.status.upper()}\n"
                    f"Stdout: {stdout_preview}\n"
                    f"Stderr: {stderr_preview}"
                )
            history_text = "\n\n".join(parts)

        return (
            f"Goal: {goal}\n\n"
            f"History ({len(history)} steps so far):\n"
            f"{history_text}\n\n"
            f"What is the next action?"
        )

    def _parse(self, raw: str, goal: str, history: List[TAORecord]) -> NextAction:
        text = self._strip_fences(raw)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            print("[PLAN]  Bad JSON from LLM — retrying...")
            raw2 = self._call_llm(goal, history)
            text2 = self._strip_fences(raw2)
            try:
                data = json.loads(text2)
            except json.JSONDecodeError as e:
                raise PlannerError(
                    f"LLM returned invalid JSON after retry.\nError: {e}\nRaw:\n{raw2}"
                )

        return NextAction(
            thought=data.get("thought", ""),
            command=data.get("command", ""),
            description=data.get("description", ""),
            expected_outcome=data.get("expected_outcome", ""),
            is_done=bool(data.get("is_done", False)),
            give_up=bool(data.get("give_up", False)),
            final_message=data.get("final_message", ""),
        )

    @staticmethod
    def _strip_fences(text: str) -> str:
        text = text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1]).strip()
        return text
