# OpenMeet Architecture

This document covers both OpenMeet's **current implemented runtime** and the **agent-harness architecture** it is built around.

## 1. Current Runtime & Trust Boundaries

OpenMeet runs as a single-workspace deployment: one process for the API, the console, and background jobs, and PostgreSQL with `pgvector`. Recall.ai provides the hosted meeting bot for Google Meet and Zoom. A provider you choose supplies answers, voice, and embeddings.

```mermaid
flowchart TB
    subgraph Private["Your machine or private network"]
        CLI["bin/openmeet"]
        Browser["Browser"]
        Agents["Your own agents (MCP)"]
    end

    subgraph Runtime["OpenMeet (one container)"]
        Front["console.py: which address may reach what"]
        API["FastAPI (1 process, live state in memory)"]
        Jobs["Background jobs (1 summary + 1 index)"]
        Creds[("Encrypted provider-keys.bin")]
    end
    DB[("PostgreSQL + pgvector")]

    subgraph External["External providers"]
        Recall["Recall.ai (Meet / Zoom bot)"]
        AI["AI provider (answers, voice, embeddings)"]
    end

    Browser -->|"HttpOnly cookie"| Front
    CLI -->|"Bearer token"| Front
    Agents -->|"Agent token"| Front
    Recall -->|"Signed webhooks, per-meeting token (public address)"| Front
    Front --> API
    API -->|"Join / leave / recover"| Recall
    API --> AI
    API --> DB
    API --- Creds
    Jobs --> DB
    Jobs --> AI
```

### Key Runtime Invariants
- **Single active meeting:** Enforced by a partial unique index in PostgreSQL (`meetings` where status is non-terminal).
- **Single API process:** Live session locks, one-time audio clip handoff, and in-flight reply tasks live in API memory.
- **Event deduplication:** Every recognized Recall webhook stores `(meeting_id, delivery_id)` in `meeting_events` inside the same transaction as utterance/state persistence.
- **Knowledge privacy:** Bases default to private (`allow_spoken_answers = false`). Retrieval runs only when explicitly approved and attached to the call.
- **PDF isolation:** PDF extraction runs inside a killable isolated subprocess (`python -E -s -B -m openmeet_api.features.knowledge.pdf`) with CPU, memory, and wall-clock limits.

## 2. Meeting Session Lifecycle

```mermaid
stateDiagram-v2
    [*] --> starting
    starting --> joining: Bot ID returned
    starting --> join_unconfirmed: Uncertain network/5xx failure
    starting --> failed: Definitive provider rejection
    join_unconfirmed --> joining: Reconciled via Recall webhook/lookup
    join_unconfirmed --> failed: Operator releases slot after lookup
    joining --> waiting_room: bot.in_waiting_room
    waiting_room --> in_call: Admitted
    waiting_room --> failed: Kicked / timeout
    in_call --> listening: bot.in_call_recording
    in_call --> capture_denied: Recording permission denied
    capture_denied --> listening: Permission granted
    listening --> stopping: Leave requested
    joining --> stopping: Leave requested
    waiting_room --> stopping: Leave requested
    in_call --> stopping: Leave requested
    stopping --> ended: bot.call_ended / reconciled
    listening --> ended: Call ended externally
    ended --> [*]
    failed --> [*]
```

## 3. Agent Harness

The same runtime supports two modes:

- **Standalone Mode:** OpenMeet runs its built-in agent (reasoning, knowledge bases, tools, summaries, screen stage).
- **Integrated Mode:** External agents (such as **OpenDual** or any MCP client) bring their own memory, identity, and execution while OpenMeet owns the meeting lifecycle, media transport, gateway, event bus, policies, and speech arbitration.

```mermaid
flowchart LR
    subgraph Agents["Logical Agents"]
        Standalone["Standalone Agent Adapter"]
        OpenDual["External Agent (e.g. OpenDual)"]
        Other["Other MCP agents"]
    end

    subgraph Harness["OpenMeet Meeting Harness"]
        MCP["Inbound MCP + SSE"]
        Gateway["Shared Session Gateway (1 Bot to N Agents)"]
        Bus["Meeting Event Bus"]
        Policy["Delegation Policy (Risk x Visibility)"]
        Arbiter["Speech Arbiter & Attribution"]
        Stage["Signed 1280x720 Screenshare Stage"]
    end

    subgraph Transport["MeetingTransport Adapter"]
        Recall["Recall.ai (Camera Audio + Screenshare)"]
    end

    Standalone --> Gateway
    OpenDual <--> MCP
    Other <--> MCP
    MCP <--> Gateway
    Gateway --> Policy
    Gateway --> Bus
    Bus --> MCP
    Gateway --> Arbiter
    Arbiter --> Recall
    Stage --> Recall
```

### How it fits together
- **One interface.** The built-in assistant and outside agents both implement `MeetingAgent` in `harness.py`. The floor gives either of them a question and gets a reply back.
- **One bot.** Agents that join the same link share it. Each attaches and detaches separately. A bot that an agent sent leaves with the last agent.
- **One voice.** Everything spoken goes through a queue, one at a time and in a pause. Whoever is talking goes first, then direct questions, then requests, then OpenMeet's own offers. Requests expire, and "stop" clears whatever is being said.
- **Attribution.** An outside agent's words start with its name and who it speaks for, aloud and on the tile.
- **Changes need approval.** Agents only draft changes to other apps. One approval in the console runs a draft once, with the fields shown there. Composio sessions used for changes are limited to a short list of tools.
- **Private lookups.** An answer based on the operator's own accounts waits for approval in the console before it is spoken.
- **Notes nobody asked for.** When enabled, OpenMeet looks up a new topic once, with read-only tools, and shows what it finds only in the console. The spoken offer is a fixed sentence that says nothing about the note.
- **Handover.** An agent can answer for someone who stepped out. It gets their brief and no lookup tools of OpenMeet's. The call is told when this starts and stops.
- **Finished work.** An agent can ask to show text on the shared screen. It always needs approval.
- **Longer work.** The main agent stays in the call and turns longer work into a task (`features/tasks/`). One table holds every task, whoever does it: an agent of OpenMeet's own, the coding service, or an outside agent that reports its work. Only the main agent speaks. A task gets the request and a few captions, never more access than its agent has, and its result is said in a pause.
- **Coding service.** `apps/coder` is a separate container with no access to the database. It asks the API for work, runs Claude Code or Codex as another user on a copy of the repository, and keeps the GitHub token and the AI key to itself. The agent's model requests pass through it with a stand-in key, and the agent cannot reach private networks. It merges only the commit that was approved in the console.
- **Decisions and commitments.** The summary job takes notes that point at numbered captions, and code fills in who said it and when (`features/outcomes/`). A second, small request connects them with what still stands from earlier meetings. A commitment is followed through its ticket, pull request, or task with read-only lookups and fixed rules, never by asking a model whether it is done. What comes from another meeting is a private lookup.
- **Live events.** The console and agents follow a stream (SSE) that replays what was missed after a dropped connection. History is kept in memory, so after an API restart listeners are told to read the state again.

A2A is not built. No agent we support needs it yet.

### Safety Model (Two-Dimensional)
Because any participant on a shared call can speak, what an agent may do depends on two axes:
1. **Mutation risk:** `read_only` | `draft_write` | `sensitive_write`
2. **Data visibility:** `call_shareable` | `private_only` (returned to the owning agent/operator, never spoken aloud or rendered on the shared screen)

See [implementation-plan.md](implementation-plan.md) for current release priorities and verification status.
