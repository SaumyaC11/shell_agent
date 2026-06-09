# Agent Harness

**Type a goal. The agent figures out the rest.**

An autonomous agent that executes plain-English goals inside a Docker sandbox using a true [ReAct] loop — no upfront plan, just reason-act-observe until done.

---

## How it works

```
Goal
 │
 └─► Planner (LLM)
       sees: goal + full history of [Thought → Command → Output] so far
       returns: next single command to run  (or "done")
         │
         ▼
       Executor  →  Docker container
         │
         ▼
       Observer  classifies output: SUCCESS / WARNING / KNOWN_ERROR / UNKNOWN_ERROR
         │
         ▼
       Memory  appends Thought + Command + Observation to history
         │
         └──────────────────────────────────────► back to Planner
```

This means the agent genuinely reacts. If step 2 reveals "No CUDA found", step 3 automatically picks a CPU-only install — because the LLM reads the actual output, not a script.

---

## Stack

| Layer | What |
|---|---|
| LLM | Claude API (`claude-sonnet-4-6`) |
| Sandbox | Docker (`python:3.11-slim`) |
| Memory | In-process TAO history + JSON session log |
| Language | Python 3.11+ |

---

## Quickstart

```bash
# 1. clone and install deps
pip install -r requirements.txt

# 2. add your Anthropic API key
cp .env.example .env
# edit .env: ANTHROPIC_API_KEY=sk-ant-...

# 3. make sure Docker Desktop is running

# 4. run
python main.py "install apache airflow"

# or interactive mode
python main.py
```

---

## What the session logs show

Every run writes a JSON file to `logs/session_<timestamp>.json`. The log contains every command that was run, its exit code, duration, and full stdout/stderr — plus a summary of what succeeded and what failed.

**Example from a real run** (`logs/session_20260608_211134.json`) — goal: *set up a working Kafka broker and verify message delivery*:

| Step | Command | Result |
|---|---|---|
| 1 | `apt-get install default-jdk wget` | SUCCESS — Java installed (137s) |
| 2 | Download Kafka 3.7.0 from apache.org | **FAILED** — wget exit 8, URL unreachable |
| 3 | Download Kafka 3.6.1 from archive.apache.org | SUCCESS — agent pivoted to archive mirror |
| 4 | Start Zookeeper (daemon mode) | SUCCESS |
| 5 | Start Kafka broker (daemon mode) | SUCCESS — agent knew to start Zookeeper first |
| 6 | Create topic `test-topic` | SUCCESS — `Created topic test-topic` |
| 7 | Start console consumer in background | SUCCESS |
| 8 | `echo 'Hello Kafka!' \| kafka-console-producer` then read consumer output | SUCCESS — `Hello Kafka!` received end-to-end |

This is not a package install — it's a full distributed system: Java runtime, Zookeeper, Kafka broker, topic, producer, and consumer, all configured and verified in one run. The agent hit a download failure, pivoted to an archive mirror, and produced real proof of message delivery in the final step.

---

## Where it will fail

**Systemd / service management**
Docker containers don't run systemd. Goals like *"install and start nginx"* or *"set up PostgreSQL as a service"* will install the package fine, then fail on `systemctl start`. The agent will try alternatives but cannot fix a missing init system.

**Kernel-level installs**
CUDA drivers, VirtualBox, anything using `dkms` — these need kernel module access the container doesn't have. The install appears to succeed but the module never loads.

**Interactive installers**
Miniconda, Oracle JDK, any installer that prompts for license acceptance — these hang silently until the 300s timeout fires. The agent has no way to send input mid-command.

---

## Project structure

```
├── main.py                  CLI entry point
├── orchestrator/            ReAct loop
├── planner/                 LLM — decides next action from TAO history
├── executor/                runs commands in Docker, handles timeout + logging
├── observer/                classifies stdout/stderr into structured signal
├── memory/                  TAO history store (Thought-Action-Observation)
├── sandbox/                 Docker container lifecycle
└── logs/                    session JSON logs (one per run)
```