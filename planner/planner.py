import json
import os
from dataclasses import dataclass
from typing import List

import anthropic
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are a planning agent for an autonomous shell agent.
Given a goal, produce an ordered list of shell commands to achieve it inside a
Python 3.11 Docker container (Debian-based, no sudo needed).

Output rules — follow them exactly:
- Return ONLY a valid JSON array. No prose, no markdown, no code fences.
- Each element must have exactly these four keys:
    "index"            integer starting at 1
    "description"      short human-readable label for the step
    "command"          the exact shell command to run
    "expected_outcome" one sentence describing what success looks like
- Always end with a verification step that confirms the goal was achieved
  (e.g. print the version, import the package, run --version, etc.)
- If the input is already a shell command, wrap it in a minimal plan
  (run the command + one verification step).
- Keep steps atomic — one logical action per step.
- Use pip for Python packages. Use apt-get -y for system packages."""


@dataclass
class Step:
    index: int
    description: str
    command: str
    expected_outcome: str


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

    def plan(self, goal: str) -> List[Step]:
        """Call the LLM and return an ordered list of Steps."""
        print(f"[PLAN]  Thinking about: '{goal}'")
        raw = self._call_llm(goal)
        steps = self._parse(raw, goal)
        print(f"[PLAN]  {len(steps)} steps ready")
        return steps

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _call_llm(self, goal: str) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"Goal: {goal}"}],
        )
        return response.content[0].text

    def _parse(self, raw: str, goal: str) -> List[Step]:
        text = self._strip_fences(raw)

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # retry once with a stronger instruction
            print("[PLAN]  Bad JSON from LLM — retrying...")
            raw2 = self._call_llm(
                f"{goal}\n\nCRITICAL: your previous response was not valid JSON. "
                "Return ONLY a raw JSON array, no other text."
            )
            text2 = self._strip_fences(raw2)
            try:
                data = json.loads(text2)
            except json.JSONDecodeError as e:
                raise PlannerError(
                    f"LLM returned invalid JSON after retry.\nError: {e}\nRaw:\n{raw2}"
                )

        return [
            Step(
                index=item["index"],
                description=item["description"],
                command=item["command"],
                expected_outcome=item["expected_outcome"],
            )
            for item in data
        ]

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Remove markdown code fences if the model adds them despite instructions."""
        text = text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            # drop first line (```json or ```) and last line (```)
            text = "\n".join(lines[1:-1]).strip()
        return text
