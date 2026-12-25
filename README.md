# OpenMeet

OpenMeet is an MIT-licensed, self-hosted meeting assistant for Google Meet and Zoom — and a **meeting harness for any agent**. Use the built-in assistant, or bring your own over MCP.

Today, OpenMeet joins calls as a named participant via [Recall.ai](https://www.recall.ai), listens to live transcription, answers spoken questions using OpenAI text and realtime voice, indexes approved knowledge bases with `pgvector` citations, and archives transcripts, summaries, decisions, and commitments.

> **Current runtime scope:** One operator workspace, one API process, and one active meeting at a time. Run the [live transport verification checklist](docs/transport-test.md) against your provider accounts before relying on production calls.

## Architecture

```mermaid
flowchart LR
    Operator["Operator (Browser / CLI)"] -->|"Session cookie or Bearer token"| Web["Console (apps/web)"]
    Operator -->|"Bearer token"| API["apps/api (FastAPI)"]
    Web -->|"Served by"| API
    API -->|"Join, leave, recover"| Recall["Recall.ai Meeting Bot"]
    Recall <-->|"Audio and live transcript"| Call["Google Meet / Zoom"]
    Recall -->|"Signed webhooks & audio poll"| API
    API -->|"Answers, voice, summaries, embeddings"| OpenAI["AI provider"]
    API -->|"Meetings, transcripts, jobs"| DB[("PostgreSQL + pgvector")]
```

### Live Spoken Q&A Flow

```mermaid
sequenceDiagram
    participant Op as Operator
    participant API as FastAPI API
    participant R as Recall.ai Bot
    participant Ag as Playback Agent Page
    participant AI as OpenAI API
    participant DB as PostgreSQL

    Op->>API: PUT /transport/sessions/{id}
    API->>DB: Reserve active meeting slot
    API->>R: POST /api/v1/bot/
    R-->>API: Signed lifecycle events (waiting_room -> listening)
    R-->>API: Signed transcript.data webhook
    API->>DB: Persist utterance & pending question
    API->>AI: Optional embedding search + grounded answer
    AI-->>API: Answer text with [S1] citations
    API->>AI: Realtime TTS synthesis
    AI-->>API: WAV audio clip
    Ag->>API: GET /transport/agent/{id}/audio
    API-->>Ag: One-time audio handoff
    Ag->>API: POST /transport/agent/{id}/audio/{clip_id}
    Op->>API: POST /transport/sessions/{id}/stop
    R-->>API: bot.call_ended
    API->>DB: Queue summary job for worker
```

## Quick Start

You need Docker with Compose, Python 3, a [Recall.ai](https://www.recall.ai) account, and an OpenAI or Google Gemini key.

### Option 1: Docker Compose (Recommended for Self-Hosting)

```sh
git clone https://github.com/Chirag363/OpenMeet.git
cd OpenMeet
./bin/openmeet setup
```

`setup` creates the secrets, asks how Recall should reach your server, and starts everything. For a first try, choose the free temporary address. For a server with your own domain, follow the [VPS guide](docs/vps.md).

Then open [http://localhost:8000/console](http://localhost:8000/console), sign in with the token it printed, and follow **Set up**. It checks each key as you add it. Join a call you host, let the bot in, wait for **Listening**, and say: *"OpenMeet, can you hear me?"*

The public address only answers Recall. The console, the API, and agents stay on your machine. [What is public](docs/operations.md#public-callbacks)

### Option 2: Hybrid Local Development (Faster Reloads)

Run only PostgreSQL + `pgvector` in Docker via [`infra/compose.dev.yaml`](infra/compose.dev.yaml), then run `apps/api` and `apps/web` natively. See [infra/README.md](infra/README.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Interfaces

| Interface | What you can do |
| --- | --- |
| **Meetings** | Join or leave, monitor bot state, recover uncertain joins, read recent transcript and cited answers, download the full transcript, and review or delete archived summaries. |
| **Actions** | Say "OpenMeet, file a ticket for that" and approve the draft. Works with Linear, Jira, GitHub, Slack, and your own MCP tools. Set it up under **Connectors**. |
| **Tasks** | Ask for longer work in a call, such as "change the headline on our site". An agent does it in the background while OpenMeet goes on listening. You see how it is going, change or stop it, and approve what goes live. [How it works](docs/operations.md#tasks) |
| **Decisions** | See who decided and promised what, how it changed between meetings, and which commitments are finished, with the ticket or pull request as proof. Or ask in a call. [How it works](docs/operations.md#decisions-and-commitments) |
| **Notes and handover** | OpenMeet can notice when something in your apps fits the conversation and tell you privately. Step out of a call and let an agent answer for you within a brief you write. |
| **Agents** | Let OpenDual, OpenMausBot, Claude Code, or any MCP client join the call through the same bot. Each has its own token and limits, and you approve what it says if you want to. [Guide](integrations/README.md) |
| **Knowledge bases** | Upload PDF, Markdown, or UTF-8 text (up to 5 MB) and watch indexing. Bases remain private for meetings until you select **Allow spoken answers**. |
| **Settings** | Store encrypted Recall and AI provider keys on the server and verify provider and model availability. |
| **CLI** | Install, join, inspect/recover status, and leave from a terminal or script via [`./bin/openmeet`](bin/openmeet). |

```sh
./bin/openmeet setup
./bin/openmeet join
./bin/openmeet status
./bin/openmeet leave
```

## Repository Layout

```text
OpenMeet/
├── apps/
│   ├── api/            # FastAPI backend, background jobs, migrations, tests
│   ├── coder/          # Optional: website and code changes with Claude Code or Codex
│   └── web/            # Landing page and console, built to static files
├── bin/
│   └── openmeet        # Setup and operator CLI, no dependencies
├── docs/               # Architecture, operations, CLI, verification, and review guides
├── infra/              # Hybrid dev Compose stack and deployment notes
├── integrations/       # Guides for connecting your own agent (OpenDual, OpenMausBot, Claude Code)
├── packages/           # Shared API contract; and small Python and TypeScript SDKs
├── Dockerfile          # One image with the API and the built console
├── compose.yaml        # Database, OpenMeet, and an optional tunnel or Caddy
└── CONTRIBUTING.md
```

## Documentation

- [Documentation index](docs/README.md)
- [Architecture and harness direction](docs/architecture.md)
- [Connect your own agent](integrations/README.md)
- [Backend API & worker guide](apps/api/README.md)
- [Web dashboard guide](apps/web/README.md)
- [Infrastructure & deployment guide](infra/README.md)
- [Deployment and operations](docs/operations.md)
- [Run it on a VPS](docs/vps.md)
- [CLI guide](docs/cli.md)
- [Live transport verification](docs/transport-test.md)
- [Contributing](CONTRIBUTING.md)
- [Architecture and release plan](docs/implementation-plan.md)
- [Feature code review](docs/code-review.md)

## License

[MIT](LICENSE)
