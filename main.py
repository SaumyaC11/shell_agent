"""
Agent Harness — Local Autonomous Installer
Usage:
    python main.py                        # interactive mode
    python main.py "install airflow"      # direct mode
"""

import sys
from orchestrator.orchestrator import Orchestrator
from sandbox.docker_sandbox import SandboxError


BANNER = """
+--------------------------------------------------+
|           Agent Harness  v0.1                    |
|  Type a goal. The agent figures out the rest.    |
+--------------------------------------------------+
"""


def run(goal: str):
    orchestrator = Orchestrator()
    result = orchestrator.run(goal)

    if not result.success:
        print("\nWhat you can try:")
        print("  - Rephrase the goal and run again")
        print("  - Check the session log for details: " + result.log_path)
        sys.exit(1)


def interactive_mode():
    print(BANNER)
    print("Type your goal below (or 'quit' to exit).\n")

    while True:
        try:
            goal = input("Goal: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        if not goal:
            continue
        if goal.lower() in ("quit", "exit", "q"):
            print("Bye.")
            break

        run(goal)
        print()


def main():
    if len(sys.argv) > 1:
        # direct mode: goal passed as CLI argument
        goal = " ".join(sys.argv[1:])
        run(goal)
    else:
        # interactive mode
        interactive_mode()


if __name__ == "__main__":
    try:
        main()
    except SandboxError as e:
        print(f"\n[ERROR] Docker issue: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(0)
