# Agent Harness — Local Autonomous Installer
### "Type a goal. The agent figures out the rest."

---

## What We Are Building

A local agent harness that takes a plain-English task from the user (e.g. "install airflow"),
executes shell commands inside a Docker sandbox one at a time, observes each result,
and decides the next action — all without human intervention.

This is a **true ReAct loop** system:
- **Thought**: LLM reasons about the latest observation and decides what to do next
- **Act**: Execute the chosen shell command inside the sandbox
- **Observe**: Capture stdout / stderr / exit code, classify the result
- **Repeat**: Feed the full Thought-Action-Observation history back to the LLM for the next decision
- **Memory**: Tracks the complete TAO history so every decision is informed by everything before it

There is no upfront plan. The LLM sees the actual output of each command before deciding
the next one. This means the agent genuinely reacts — if a detection step reveals no CUDA,
the next command is CPU-only install, not the CUDA install that would have been hardcoded in
a pre-baked plan.

The system either reports **success** (goal achieved) or **gives up** with a clear failure report
and asks the human for help.

---

## Architecture

```
User Input ("install airflow")
        │
        ▼
  ┌─────────────────────────────────────────┐
  │              ReAct Loop                 │
  │                                         │
  │  history = []                           │
  │                                         │
  │  ┌──────────────────────┐               │
  │  │  Planner (LLM)       │◀── history    │
  │  │  next_action(goal,   │               │
  │  │    history)          │               │
  │  │  → Thought + Command │               │
  │  │    or is_done=True   │               │
  │  └──────────┬───────────┘               │
  │             │ command                   │
  │             ▼                           │
  │  ┌──────────────────────┐               │
  │  │  Executor            │               │
  │  │  run(command)        │               │
  │  └──────────┬───────────┘               │
  │             │ ExecutionResult           │
  │             ▼                           │
  │  ┌──────────────────────┐               │
  │  │  Observer            │               │
  │  │  observe(result)     │               │
  │  │  → Observation       │               │
  │  └──────────┬───────────┘               │
  │             │                           │
  │             ▼                           │
  │  history.append(Thought, Command, Obs)  │
  │             │                           │
  │             └──────────────────────────▶│ (next iteration)
  │                                         │
  └─────────────────────────────────────────┘
        │ is_done=True or MAX_STEPS reached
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
| Memory Store  | In-memory TAO history + JSON log  |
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
The LLM call that drives the entire loop. Given the goal and the full Thought-Action-Observation
history so far, it decides the next single action to take — or declares the goal achieved.

This is not a batch planner. It generates one action at a time, after seeing actual command
output. This is what makes the loop genuinely reactive: if the LLM detects "No CUDA toolkit"
in the observation, it chooses a CPU-only install next — without any architecture change needed.

**What we build:**
- `planner/planner.py`
- Class `Planner` with method:
  - `next_action(goal: str, history: List[TAORecord]) → NextAction`
- `NextAction` dataclass: `{thought, command, description, expected_outcome, is_done, final_message}`
- `TAORecord` dataclass: `{thought, command, observation_summary, stdout, stderr, status}`
- Prompt engineering: LLM receives full TAO history and outputs structured JSON

**Success looks like:**
```python
planner = Planner()

# First call — empty history
action = planner.next_action("install apache airflow", history=[])
# action.thought      == "First I should update pip to ensure latest resolver"
# action.command      == "pip install --upgrade pip"
# action.description  == "Update pip"
# action.is_done      == False

# Second call — history has one entry (pip update succeeded)
action = planner.next_action("install apache airflow", history=[tao1])
# action.thought      == "pip updated. Now check Python version for compatibility"
# action.command      == "python --version"
# action.is_done      == False

# Later call — after airflow verified
action = planner.next_action("install apache airflow", history=[tao1, tao2, tao3, tao4])
# action.is_done      == True
# action.final_message == "Apache Airflow 2.9.1 installed and verified."
```

**Failure looks like:**
- LLM returns malformed JSON → retry once, then raise `PlannerError`
- After MAX_STEPS iterations the goal is not achieved → orchestrator gives up

---

### Component 4 — Observer

**What it is:**
Parses the raw `ExecutionResult` into a structured signal the Planner can understand.
Classifies output as: success, warning, known error, unknown error.

**What we build:**
- `observer/observer.py`
- Function `observe(result: ExecutionResult) → Observation`
- `Observation` dataclass: `{status, summary, raw_stdout, raw_stderr, error_type}`
- Status enum: `SUCCESS | WARNING | KNOWN_ERROR | UNKNOWN_ERROR`

**Success looks like:**
```python
obs = observe(result)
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
- Worst case: `status = UNKNOWN_ERROR`, full raw output passed to Planner in history

---

### Component 5 — Memory / State Store

**What it is:**
Tracks the complete Thought-Action-Observation history for the current session.
This history is what gets passed to the Planner on every call — it is the agent's working memory.
Also persists the session to a JSON log file.

**What we build:**
- `memory/memory_store.py`
- Class `MemoryStore` with methods:
  - `record(action: NextAction, observation: Observation)` — append one TAO entry
  - `get_history() → List[TAORecord]` — full history for Planner context
  - `get_context() → dict` — compact summary (completed steps, errors seen)
  - `save(path)` / `load(path)`

**Success looks like:**
```python
memory.record(action=action1, observation=obs1)
memory.record(action=action2, observation=obs2)

history = memory.get_history()
# [
#   TAORecord(
#     thought="First I should update pip",
#     command="pip install --upgrade pip",
#     observation_summary="Command exited 0",
#     status="success"
#   ),
#   TAORecord(
#     thought="pip updated, now check CUDA availability",
#     command="nvcc --version",
#     observation_summary="Command exited 0",
#     stdout="No CUDA toolkit found...",
#     status="success"
#   ),
# ]
# → Planner sees this and picks CPU-only install next
```

**Failure looks like:**
- Memory file write fails → warn but continue (memory is non-critical)

---

### Component 6 — Orchestrator (Main Loop)

**What it is:**
The loop that wires all components together. Calls Planner → Executor → Observer repeatedly
until the Planner says done or MAX_STEPS is reached.

**What we build:**
- `orchestrator/orchestrator.py`
- Class `Orchestrator` with method:
  - `run(goal: str) → OrchestratorResult`
- Handles: MAX_STEPS safety valve, graceful shutdown, session logging
- `OrchestratorResult`: `{success, steps_completed, steps_failed, final_message, log_path}`

**Success looks like:**
```
[AGENT] Goal: install apache airflow
[STEP 1] Thought: "Update pip first"
         Command: pip install --upgrade pip ... OK (2.1s)
[STEP 2] Thought: "Check Python version for airflow compatibility"
         Command: python --version ... OK (0.1s)
[STEP 3] Thought: "Install airflow"
         Command: pip install apache-airflow ... FAILED (dependency conflict)
[STEP 4] Thought: "Version conflict on 2.9.0, trying 2.8.4"
         Command: pip install apache-airflow==2.8.4 ... OK (45s)
[STEP 5] Thought: "Verify airflow is importable and runnable"
         Command: airflow version ... OK (1.2s)
[DONE]  Goal achieved in 5 steps. Apache Airflow 2.8.4 installed.
```

**Failure looks like:**
```
[STEP 4] Thought: "Version conflict, trying 2.8.4"
         Command: pip install apache-airflow==2.8.4 ... FAILED
[STEP 5] Thought: "2.8.4 also fails, trying 2.7.3"
         Command: pip install apache-airflow==2.7.3 ... FAILED
[STEP 6] Thought: "Multiple versions fail, likely Python 3.12 incompatibility"
         Command: python --version ... OK — Python 3.12.0
[GIVE UP] Cannot install airflow on Python 3.12 without constraints. Human must intervene.
```

---

### Component 7 — CLI Interface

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

  [1] Thought: Update pip first
      pip install --upgrade pip        ✓ done (2s)

  [2] Thought: Check Python version
      python --version                 ✓ done (0s)

  [3] Thought: Install airflow
      pip install apache-airflow       ✗ error → retrying next step

  [4] Thought: Version conflict, trying 2.8.4
      pip install apache-airflow==2.8.4  ✓ done (45s)

  [5] Thought: Verify install
      airflow version                  ✓ done (1s)

  ✓ SUCCESS — Apache Airflow 2.8.4 installed and verified.
  Session log saved to: logs/session_20240529_143022.json
```

**Failure looks like:**
```bash
  ✗ FAILED after 10 steps — could not resolve Python 3.12 dependency conflict.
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
│   └── planner.py             ← Component 3 (step-by-step ReAct planner)
│
├── observer/
│   └── observer.py            ← Component 4
│
├── memory/
│   └── memory_store.py        ← Component 5 (TAO history store)
│
├── orchestrator/
│   └── orchestrator.py        ← Component 6 (ReAct loop)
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
1. Decides steps one at a time based on actual command output — no upfront batch plan
2. Executes them inside Docker (not on the host)
3. Recovers from at least one real error by reasoning about the observation
4. Reports the final airflow version running inside the container
5. Writes a complete session log (including all Thoughts) to `logs/`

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
| 5 | Memory Store    | nothing        | Low             |
| 6 | Orchestrator    | 1–5            | High            |
| 7 | CLI             | 6              | Low             |
