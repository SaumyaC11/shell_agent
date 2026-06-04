# Agent Harness — Local Autonomous Installer
### "Type a goal. The agent figures out the rest."

---

## What We Are Building

A local agent harness that takes a plain-English task from the user (e.g. "install airflow"),
plans the required shell steps using an LLM, executes them inside a Docker sandbox,
observes the output, and self-heals on errors — all without human intervention.

This is a **Plan → ReAct loop** system:
- **Plan**: LLM breaks the goal into ordered steps once
- **Act**: Execute a shell command inside the sandbox
- **Observe**: Capture stdout / stderr / exit code
- **Reason**: LLM decides — continue, retry with a fix, or give up
- **Memory**: Tracks what has been done, what failed, current state

The system either reports **success** (goal achieved) or **gives up** with a clear failure report
and asks the human for help.

---

## Architecture

```
User Input ("install airflow")
        │
        ▼
  ┌─────────────┐
  │  Planner    │  LLM call — breaks goal into ordered steps
  │  (LLM)      │
  └──────┬──────┘
         │ ordered step list
         ▼
  ┌──────────────────────────────────────┐
  │           Sandbox (Docker)           │
  │                                      │
  │   ┌──────┐   ┌─────────┐   ┌──────┐ │
  │   │ Act  │──▶│ Observe │──▶│Reason│ │
  │   │(run  │   │(stdout/ │   │(LLM) │ │
  │   │ cmd) │   │ stderr) │   │      │ │
  │   └──────┘   └─────────┘   └──┬───┘ │
  │        ▲                       │     │
  │        └───── retry/next ──────┘     │
  │                                      │
  │   ┌──────────────────────────────┐   │
  │   │   Memory & Context Store     │   │
  │   │  (steps done, errors, state) │   │
  │   └──────────────────────────────┘   │
  └──────────────────────────────────────┘
         │
         ▼
  ✓ Success            ✗ Give Up
  (report done)        (report + ask human)
```

---

## Tech Stack

| Layer         | Technology                        |
|---------------|-----------------------------------|
| Language      | Python 3.11+                      |
| LLM           | Claude API (claude-sonnet-4-6)    |
| Sandbox       | Docker (via docker-py SDK)        |
| Memory Store  | In-memory dict + optional JSON log|
| CLI           | Plain Python (argparse or input)  |
| Config        | .env file (API key, model, limits)|

---

## Build Components (in order)

---

### Component 1 — Docker Sandbox

**What it is:**
A Docker container that we can send shell commands into and get structured output back.
This is the safe environment — nothing touches the host machine.

**What we build:**
- `sandbox/docker_sandbox.py`
- Class `DockerSandbox` with methods:
  - `start()` — spin up a container
  - `execute(command: str) → ExecutionResult` — run a command, return output
  - `stop()` — tear down the container
- `ExecutionResult` dataclass: `{stdout, stderr, exit_code, success, duration_ms}`

**Success looks like:**
```python
sandbox = DockerSandbox()
sandbox.start()
result = sandbox.execute("echo hello")
# result.stdout == "hello\n"
# result.exit_code == 0
# result.success == True

result = sandbox.execute("cat nonexistent_file")
# result.stderr == "cat: nonexistent_file: No such file or directory"
# result.exit_code == 1
# result.success == False
sandbox.stop()
```

**Failure looks like:**
- Docker not installed → clear error message, not a crash
- Container fails to start → logged, system exits gracefully

---

### Component 2 — Command Executor

**What it is:**
A thin wrapper around the sandbox that adds logging, timeout handling, and retry primitives.
Sits between the orchestrator and the raw sandbox.

**What we build:**
- `executor/executor.py`
- Class `Executor` with method:
  - `run(command: str, timeout_sec: int) → ExecutionResult`
- Logs every command + result to a session log file

**Success looks like:**
```python
executor = Executor(sandbox)
result = executor.run("pip install requests", timeout_sec=60)
# Prints: [EXEC] pip install requests
# Prints: [OK]   exit_code=0, duration=4200ms
# Returns ExecutionResult
```

**Failure looks like:**
```python
result = executor.run("sleep 999", timeout_sec=5)
# Prints: [TIMEOUT] command exceeded 5s — killed
# result.success == False
# result.stderr contains timeout note
```

---

### Component 3 — Planner

**What it is:**
The first LLM call. Takes the user's plain-English goal and returns an ordered list of
shell commands or steps to achieve it.

**What we build:**
- `planner/planner.py`
- Class `Planner` with method:
  - `plan(goal: str) → List[Step]`
- `Step` dataclass: `{index, description, command, expected_outcome}`
- Prompt engineering: instruct the LLM to output structured JSON

**Success looks like:**
```python
planner = Planner()
steps = planner.plan("install apache airflow")
# Returns:
# [
#   Step(index=1, description="Update pip", command="pip install --upgrade pip", ...),
#   Step(index=2, description="Install airflow", command='pip install "apache-airflow==2.9.0"', ...),
#   Step(index=3, description="Initialize DB", command="airflow db init", ...),
#   Step(index=4, description="Verify install", command="airflow version", ...),
# ]
```

**Failure looks like:**
- LLM returns malformed JSON → retry once, then raise `PlannerError`
- Goal is too vague → LLM asks a clarifying question back (handled by orchestrator)

---

### Component 4 — Observer

**What it is:**
Parses the raw `ExecutionResult` into a structured signal the Reasoner can understand.
Classifies output as: success, warning, known error, unknown error.

**What we build:**
- `observer/observer.py`
- Function `observe(result: ExecutionResult, step: Step) → Observation`
- `Observation` dataclass: `{status, summary, raw_stdout, raw_stderr, error_type}`
- Status enum: `SUCCESS | WARNING | KNOWN_ERROR | UNKNOWN_ERROR`

**Success looks like:**
```python
obs = observe(result, step)
# For a pip conflict:
# obs.status == KNOWN_ERROR
# obs.error_type == "dependency_conflict"
# obs.summary == "Package version conflict detected in stderr"

# For a clean install:
# obs.status == SUCCESS
# obs.summary == "Command exited 0, no errors detected"
```

**Failure looks like:**
- Observer itself should never crash — it wraps everything defensively
- Worst case: `status = UNKNOWN_ERROR`, full raw output passed to Reasoner

---

### Component 5 — Reasoner

**What it is:**
The second LLM call. Takes the full context (goal, plan, current step, observation,
memory of past errors) and decides what to do next.

**What we build:**
- `reasoner/reasoner.py`
- Class `Reasoner` with method:
  - `reason(context: ReasonContext) → Decision`
- `ReasonContext`: goal, plan, current_step, observation, memory, attempt_number
- `Decision` dataclass: `{action, next_command, explanation}`
- Action enum: `CONTINUE | RETRY_WITH_FIX | SKIP | GIVE_UP`

**Success looks like:**
```python
# After a pip version conflict:
decision = reasoner.reason(context)
# decision.action == RETRY_WITH_FIX
# decision.next_command == 'pip install "apache-airflow==2.8.0" --constraint ..."'
# decision.explanation == "Version 2.9.0 conflicts with Python 3.12, downgrading to 2.8.0"

# After successful command:
decision = reasoner.reason(context)
# decision.action == CONTINUE
# decision.explanation == "Step completed successfully, moving to next step"
```

**Failure looks like:**
```python
# After 3 failed retries on same step:
decision = reasoner.reason(context)
# decision.action == GIVE_UP
# decision.explanation == "Unable to resolve dependency conflict after 3 attempts"
```

---

### Component 6 — Memory / State Store

**What it is:**
A simple in-memory store (with optional JSON persistence) that tracks the full session:
steps completed, errors encountered, commands tried, current state.

**What we build:**
- `memory/memory_store.py`
- Class `MemoryStore` with methods:
  - `record_step(step, result, observation, decision)`
  - `get_context() → dict` — full history for LLM context
  - `get_errors() → List` — errors seen so far
  - `save_to_file(path)` / `load_from_file(path)`

**Success looks like:**
```python
memory.record_step(step=step2, result=result, ...)
ctx = memory.get_context()
# {
#   "steps_completed": [1],
#   "steps_failed": [],
#   "errors_seen": [],
#   "current_step": 2,
#   "attempts_on_current": 1
# }
```

**Failure looks like:**
- Memory file write fails → warn but continue (memory is non-critical)

---

### Component 7 — Orchestrator (Main Loop)

**What it is:**
The brain that wires all components together. Runs the Plan → Act → Observe → Reason
loop from start to finish.

**What we build:**
- `orchestrator/orchestrator.py`
- Class `Orchestrator` with method:
  - `run(goal: str) → OrchestratorResult`
- Handles: max retries per step, max total steps, graceful shutdown
- `OrchestratorResult`: `{success, steps_completed, steps_failed, final_message, log_path}`

**Success looks like:**
```
[AGENT] Goal: install apache airflow
[PLAN]  4 steps planned
[STEP 1/4] Update pip... OK (2.1s)
[STEP 2/4] Install airflow... FAILED (dependency conflict)
[REASON]   Retrying with fixed version constraint
[STEP 2/4] Install airflow (retry 1)... OK (45s)
[STEP 3/4] Initialize DB... OK (8.3s)
[STEP 4/4] Verify install... OK (1.2s)
[DONE]  Goal achieved in 4 steps (1 retry). airflow version: 2.8.0
```

**Failure looks like:**
```
[AGENT] Goal: install apache airflow
[PLAN]  4 steps planned
[STEP 2/4] Install airflow... FAILED
[REASON]   Retrying (attempt 2/3)... FAILED
[REASON]   Retrying (attempt 3/3)... FAILED
[GIVE UP]  Could not resolve: "No matching distribution found for apache-airflow==2.8.0"
[REPORT]   3 steps completed, failed at step 2. See session log: logs/session_20240529.json
[HUMAN]    Please check your Python version or network connection and try again.
```

---

### Component 8 — CLI Interface

**What it is:**
The user-facing layer. Accepts the goal, streams live output, shows final result.

**What we build:**
- `main.py` — entry point
- Interactive mode: `python main.py` → prompts for goal
- Direct mode: `python main.py "install airflow"`
- Live streaming of step output to terminal

**Success looks like:**
```bash
$ python main.py "install airflow"

  Agent Harness v0.1
  ──────────────────
  Goal: install airflow

  Planning...
  ✓ 4 steps ready

  [1/4] Updating pip...           ✓ done (2s)
  [2/4] Installing airflow...     ✗ error → retrying
  [2/4] Installing airflow...     ✓ done (45s)
  [3/4] Initializing database...  ✓ done (8s)
  [4/4] Verifying install...      ✓ done (1s)

  ✓ SUCCESS — airflow 2.8.0 is installed and running.
  Session log saved to: logs/session_20240529_143022.json
```

**Failure looks like:**
```bash
  ✗ FAILED at step 2 after 3 attempts.
  Reason: Could not resolve Python 3.12 dependency conflict.
  Full log: logs/session_20240529_143022.json

  What to try:
  - Switch to Python 3.11 and re-run
  - Or run: python main.py "install airflow with python 3.11"
```

---

## Project File Structure

```
learn_claude/
├── spec.md                    ← this file
├── main.py                    ← CLI entry point
├── .env                       ← ANTHROPIC_API_KEY, config
├── requirements.txt
│
├── sandbox/
│   └── docker_sandbox.py      ← Component 1
│
├── executor/
│   └── executor.py            ← Component 2
│
├── planner/
│   └── planner.py             ← Component 3
│
├── observer/
│   └── observer.py            ← Component 4
│
├── reasoner/
│   └── reasoner.py            ← Component 5
│
├── memory/
│   └── memory_store.py        ← Component 6
│
├── orchestrator/
│   └── orchestrator.py        ← Component 7
│
└── logs/                      ← session logs (auto-created)
```

---

## Definition of Done (Full System)

The system is complete when this command works end-to-end:

```bash
python main.py "install apache airflow"
```

And the agent:
1. Plans the steps without human input
2. Executes them inside Docker (not on the host)
3. Recovers from at least one real error automatically
4. Reports the final airflow version running inside the container
5. Writes a complete session log to `logs/`

---

## What This Is NOT

- Not a general-purpose computer-use agent
- Not a production deployment tool
- Not meant to handle every possible OS/environment
- The Docker sandbox is for learning — real production harnesses use full VMs or cloud sandboxes

---

## Build Order Summary

| # | Component       | Depends On     | Est. Complexity |
|---|-----------------|----------------|-----------------|
| 1 | Docker Sandbox  | nothing        | Medium          |
| 2 | Executor        | 1              | Low             |
| 3 | Planner         | Claude API     | Medium          |
| 4 | Observer        | 2              | Low             |
| 5 | Reasoner        | Claude API, 4  | Medium          |
| 6 | Memory Store    | nothing        | Low             |
| 7 | Orchestrator    | 1–6            | High            |
| 8 | CLI             | 7              | Low             |
