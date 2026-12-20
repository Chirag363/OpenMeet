# OpenMeet Architecture

This document covers both OpenMeet's **current implemented runtime** and the **target agent-harness architecture** guiding upcoming milestones.

## 1. Current Runtime & Trust Boundaries

OpenMeet currently runs as a single-workspace deployment with one API process, one background worker, a Next.js BFF dashboard, and PostgreSQL with `pgvector`. Recall.ai provides the hosted meeting bot transport for Google Meet and Zoom; OpenAI provides chat, speech, and embeddings.

```mermaid
flowchart TB
    subgraph OperatorZone["Private Operator Network"]
        CLI["bin/openmeet CLI"]
        Browser["Operator Browser"]
        Web["apps/web (Next.js BFF Proxy)"]
    end

    subgraph RuntimeZone["OpenMeet Backend (apps/api)"]
        API["FastAPI (1 worker, in-memory live state)"]
        Worker["openmeet_api.worker (1 summary + 1 index)"]
        Creds[("Encrypted provider-keys.bin")]
        DB[("PostgreSQL + pgvector")]
    end

    subgraph External["External Providers"]
        Recall["Recall.ai (Hosted Meet / Zoom Bot)"]
        OpenAI["OpenAI (Chat, Realtime TTS, Embeddings)"]
    end

    Browser -->|"HttpOnly cookie"| Web
    Web -->|"Bearer token"| API
    CLI -->|"Bearer token"| API
    API -->|"Join / leave / recover"| Recall
    Recall -->|"HMAC-signed lifecycle & transcript webhooks"| API
    Recall -->|"Per-meeting token audio poll"| API
    API -->|"Answers, voice, query vectors"| OpenAI
    API --> DB
    Worker --> DB
    Worker -->|"Summaries & doc vectors"| OpenAI
    API --- Creds
    Worker --- Creds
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

## 3. Target Agent-Harness Architecture (Roadmap)

As OpenMeet evolves, the same runtime will support two modes:

- **Standalone Mode:** OpenMeet runs its built-in agent (reasoning, knowledge bases, tools, summaries, screen stage).
- **Integrated Mode:** External agents (such as **OpenDual** or any MCP/A2A-compatible harness) bring their own memory, identity, and execution while OpenMeet owns the meeting lifecycle, media transport, gateway, event bus, policies, and speech arbitration.

```mermaid
flowchart LR
    subgraph Agents["Logical Agents"]
        Standalone["Standalone Agent Adapter"]
        OpenDual["External Agent (e.g. OpenDual)"]
        Other["Other MCP / A2A Agents"]
    end

    subgraph Harness["OpenMeet Meeting Harness"]
        MCP["Inbound MCP + REST + SSE"]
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

### Target Safety Model (Two-Dimensional)
Because any participant on a shared call can speak, tool and context governance evaluates two axes:
1. **Mutation risk:** `read_only` | `draft_write` | `sensitive_write`
2. **Data visibility:** `call_shareable` | `private_only` (returned to the owning agent/operator, never spoken aloud or rendered on the shared screen)

See [implementation-plan.md](implementation-plan.md) for current release priorities and verification status.
