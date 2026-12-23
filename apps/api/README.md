# OpenMeet API & Worker (`apps/api`)

FastAPI control plane, Recall.ai transport adapter, live spoken Q&A runtime, knowledge indexing, background jobs, and the server for the built console, organized by feature under `openmeet_api/`.

## Module Architecture

```mermaid
flowchart TB
    Main["main.py (FastAPI app & lifespan)"]
    Worker["worker.py (Async job runner)"]

    subgraph Core["core/"]
        Config["config.py"]
        Creds["credentials.py (Fernet)"]
        DB["db.py (Postgres + migrations)"]
    end

    subgraph Jobs["jobs/"]
        Queue["queue.py (Leased DB queue)"]
    end

    subgraph Transports["transports/"]
        Base["base.py (MeetingTransport protocol)"]
        RecallClient["recall/client.py"]
        RecallEvents["recall/events.py"]
    end

    subgraph Features["features/"]
        Meetings["meetings/ (routes, session, store, replies, summary, links, conversation)"]
        Knowledge["knowledge/ (routes, store, content, pdf subprocess, embeddings)"]
        Agent["agent/ (answer graph, OpenAI realtime speech)"]
    end

    Gateway["gateway/ (MCP, agent tokens, policy, events)"]

    Main --> Core
    Main --> Meetings
    Main --> Knowledge
    Main --> Agent
    Main --> RecallClient
    Main --> Gateway
    Gateway --> Meetings
    Worker --> Core
    Worker --> Queue
    Worker --> Meetings
    Worker --> Knowledge
    Meetings --> Base
    Meetings --> Agent
    Meetings --> Knowledge
    RecallClient --> Base
    RecallEvents --> Base
```

## Directory Layout

| Path | Responsibility |
| --- | --- |
| `openmeet_api/main.py` | FastAPI factory, lifespan restore/reconciliation loop, `/health` endpoint |
| `openmeet_api/harness.py` | The interface between OpenMeet and an agent: questions, replies, and meeting events |
| `openmeet_api/console.py` | Serves the console, its cookie sign-in, and limits public addresses to the callbacks |
| `openmeet_api/contracts.py` | Typed API responses, exported to `packages/contracts/openapi.json` |
| `openmeet_api/worker.py` | Background jobs (1 summary + 1 document index at a time). Runs inside the API with `OPENMEET_RUN_WORKER=1`, or on its own |
| `openmeet_api/core/` | Env config validation, encrypted credential store, PostgreSQL connection & migrations |
| `openmeet_api/jobs/` | Lease-based PostgreSQL job queue (`enqueue`, `claim`, `finish`) |
| `openmeet_api/transports/` | Provider-agnostic `MeetingTransport` contracts + Recall.ai adapter & signature verification |
| `openmeet_api/features/meetings/` | Operator routes, playback agent routes, session lifecycle, wake-word detection, the floor (when an agent speaks), summaries |
| `openmeet_api/features/knowledge/` | Knowledge base routes, upload validation, isolated PDF subprocess extractor, embeddings, pgvector search |
| `openmeet_api/features/connectors/` | Lookups through Composio and Treg, allowed changes, and the operator's MCP servers |
| `openmeet_api/features/actions/` | Drafted changes, approvals, and the team list |
| `openmeet_api/features/proactive/` | Looks things up when the topic changes, and replays past meetings |
| `openmeet_api/features/auth/` | Revocable sign-ins for browsers and apps |
| `openmeet_api/features/agent/` | The built-in assistant, grounded answer generation, and voice synthesis |
| `openmeet_api/gateway/` | Outside agents: tokens, policy, the shared bot, the MCP server, and live events |
| `openmeet_api/static/` | Browser playback script served to Recall's `output_media` page |
| `migrations/` | Ordered SQL schema migrations (`001`–`008`) |
| `tests/` | Unit tests (including `test_replay.py`, which replays a recorded call) and Postgres integration test (`test_postgres.py`) |

## Trust Boundaries & Routes

| Surface | Auth | Routes |
| --- | --- | --- |
| **Private Operator API** | `Authorization: Bearer` with `$OPENMEET_ADMIN_TOKEN` or a sign-in token | `/transport/settings*`, `/transport/sessions*`, `/transport/knowledge*`, `/transport/connectors*`, `/transport/actions*`, `/transport/people*`, `/transport/tool-servers*`, `/transport/proactive`, `/transport/agents*`, `GET /transport/events`, `/transport/signins*`, `/docs` |
| **Sign in** | Operator token in the body | `POST /transport/login`, `POST /api/workspace/login` |
| **Agent gateway** | Each agent's own `oma_` token | `/mcp`, `GET /gateway/events` ([guide](../../integrations/README.md)) |
| **Public Recall Callbacks** | `webhook-*` / `svix-*` HMAC signature | `POST /transport/recall/lifecycle`, `POST /transport/recall/transcript` |
| **Public Playback Agent** | Per-meeting hashed bearer token | `GET /transport/agent.js`, `GET /transport/agent/{id}`, `GET /transport/agent/{id}/audio`, `POST /transport/agent/{id}/audio/{clip_id}` |
| **Health** | None | `GET /health` (checks PostgreSQL connectivity when configured) |

## Local Development

Run from `apps/api/` (Python 3.13, `uv`, and `libpq5` required):

```sh
uv sync --locked
uv run --locked --env-file ../../.env uvicorn openmeet_api.main:app --workers 1 --no-access-log
```

Summaries and indexing need the worker. Add `OPENMEET_RUN_WORKER=1` to run it inside the API, or start it in a second terminal (requires `OPENMEET_DATABASE_URL`):

```sh
uv run --locked --env-file ../../.env python -m openmeet_api.worker
```

> Keep `--workers 1` for the API process: live session locks, pending clip handoff, and reply tasks live in process memory. See [docs/operations.md](../../docs/operations.md) for details.

## Running Tests

```sh
uv run --locked pytest -v
```

To also run the tests that need PostgreSQL (`test_postgres.py` and most of `test_gateway.py`), start the dev database via `docker compose -f infra/compose.dev.yaml up -d --wait db` and set `OPENMEET_TEST_DATABASE_URL`:

```sh
OPENMEET_TEST_DATABASE_URL=postgresql://openmeet:openmeet-dev-password@127.0.0.1:5432/openmeet \
  uv run --locked pytest -v
```
