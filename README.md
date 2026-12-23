# OpenMeet

OpenMeet is an MIT-licensed, self-hosted meeting assistant for Google Meet and Zoom — evolving into an **agent-agnostic meeting harness** that lets you run meetings in standalone mode or attach external agents.

Today, OpenMeet joins calls as a named participant via [Recall.ai](https://www.recall.ai), listens to live transcription, answers spoken questions using OpenAI text and realtime voice, indexes approved knowledge bases with `pgvector` citations, and archives transcripts, summaries, decisions, and action items.

> **Current runtime scope:** One operator workspace, one API worker process, and one active meeting at a time. Run the [live transport verification checklist](docs/transport-test.md) against your provider accounts before relying on production calls.

## Architecture

```mermaid
flowchart LR
    Operator["Operator (Browser / CLI)"] -->|"Session cookie or Bearer token"| Web["apps/web (Next.js Dashboard)"]
    Operator -->|"Bearer token"| API["apps/api (FastAPI Control Plane)"]
    Web -->|"BFF proxy /api/workspace/*"| API
    API -->|"Join, leave, recover"| Recall["Recall.ai Meeting Bot"]
    Recall <-->|"Audio and live transcript"| Call["Google Meet / Zoom"]
    Recall -->|"Signed webhooks & audio poll"| API
    API -->|"Answers, voice, query embeddings"| OpenAI["OpenAI API"]
    API -->|"Meetings, transcripts, jobs"| DB[("PostgreSQL + pgvector")]
    Worker["openmeet_api.worker"] -->|"Claim jobs, save summaries & vectors"| DB
    Worker -->|"Summaries & document embeddings"| OpenAI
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

You need Docker with Compose, Python 3 to generate secrets, a Recall.ai workspace, an API key for an AI provider (OpenAI or Google Gemini cover everything), and a public HTTPS origin for Recall callbacks.

### Option 1: Docker Compose (Recommended for Self-Hosting)

1. Copy [.env.example](.env.example) to `.env` and generate independent secrets:

   ```sh
   cp .env.example .env
   python3 -c 'import secrets; print(secrets.token_urlsafe(32)); print(secrets.token_urlsafe(32))'
   python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
   ```

   Set `OPENMEET_ADMIN_TOKEN` (32+ ASCII chars, no whitespace), `OPENMEET_DB_PASSWORD`, `OPENMEET_ENCRYPTION_KEY`, and `OPENMEET_PUBLIC_URL` (your HTTPS callback origin, no path).

2. Start the full stack from the repository root:

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

3. Expose only the [public callback routes](docs/operations.md#public-callbacks) on `OPENMEET_PUBLIC_URL` and subscribe the lifecycle endpoint in Recall. Keep the dashboard, operator API, and database off public ingress.
4. Open [http://localhost:3000](http://localhost:3000) (landing page) or go straight to [http://localhost:3000/console](http://localhost:3000/console) (**Open console**), sign in with `OPENMEET_ADMIN_TOKEN`, save your provider keys in **Settings**, and click **Check connections**.
5. Join a call you control, admit the bot, wait for **Listening**, and say: *"OpenMeet, what did we decide?"*

### Option 2: Hybrid Local Development (Faster Reloads)

Run only PostgreSQL + `pgvector` in Docker via [`infra/compose.dev.yaml`](infra/compose.dev.yaml), then run `apps/api` and `apps/web` natively. See [infra/README.md](infra/README.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Interfaces

| Interface | What you can do |
| --- | --- |
| **Meetings** | Join or leave, monitor bot state, recover uncertain joins, read recent transcript and cited answers, download the full transcript, and review or delete archived summaries. |
| **Knowledge bases** | Upload PDF, Markdown, or UTF-8 text (up to 5 MB) and watch indexing. Bases remain private for meetings until you select **Allow spoken answers**. |
| **Settings** | Store encrypted Recall and AI provider keys on the server and verify provider and model availability. |
| **CLI** | Join, inspect/recover status, and leave from a terminal or script via [`./bin/openmeet`](bin/openmeet). |

```sh
./bin/openmeet join
./bin/openmeet status
./bin/openmeet leave
```

## Repository Layout

```text
OpenMeet/
├── apps/
│   ├── api/            # FastAPI backend, worker, migrations, tests, Dockerfile
│   └── web/            # Next.js operator dashboard (feature-sliced UI + BFF proxy)
├── bin/
│   └── openmeet        # Standalone zero-dependency operator CLI
├── docs/               # Architecture, operations, CLI, verification, and review guides
├── infra/              # Hybrid dev Compose stack and deployment notes
├── integrations/       # Reserved for external agent integrations (e.g., OpenDual)
├── packages/           # Reserved for shared contracts, MCP server, and SDKs
├── compose.yaml        # Root Docker Compose stack (db, api, worker, dashboard)
└── CONTRIBUTING.md
```

## Documentation

- [Documentation index](docs/README.md)
- [Architecture and harness direction](docs/architecture.md)
- [Backend API & worker guide](apps/api/README.md)
- [Web dashboard guide](apps/web/README.md)
- [Infrastructure & deployment guide](infra/README.md)
- [Deployment and operations](docs/operations.md)
- [CLI guide](docs/cli.md)
- [Live transport verification](docs/transport-test.md)
- [Contributing](CONTRIBUTING.md)
- [Architecture and release plan](docs/implementation-plan.md)
- [Feature code review](docs/code-review.md)

## License

[MIT](LICENSE)
