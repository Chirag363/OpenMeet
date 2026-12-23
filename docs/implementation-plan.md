# Architecture and release plan

OpenMeet is a self-hosted single-workspace application. Recall runs the Google Meet or Zoom participant and sends lifecycle and transcript events. A configurable AI provider supplies chat, speech, and embeddings. OpenAI and Gemini cover all three. Provider contracts are implemented in code. End-to-end support for a specific account or host configuration requires the [transport checks](transport-test.md).

## Runtime flow

```mermaid
flowchart LR
    Dashboard[Next.js dashboard] --> API[FastAPI]
    CLI[OpenMeet CLI] --> API
    API -->|Join, leave, status| Recall[Recall meeting bot]
    Recall -->|Signed events and playback requests| API
    API -->|Meeting state and jobs| DB[(PostgreSQL with pgvector)]
    Worker[Background worker] -->|Claim jobs and save results| DB
    API -->|Answers, voice, retrieval queries| Models[AI providers]
    Worker -->|Summaries and document embeddings| Models
```

- **Meeting ownership.** PostgreSQL reserves at most one active meeting. The API owns live reply coordination and audio playback in memory. Join requests use a stable session ID. Verified and recognized events are recorded with delivery IDs for deduplication. Recovery reconciles ambiguous joins and pending leaves with the provider.
- **Question handling.** An addressed utterance can create a pending question. The live answer path builds evidence from recent transcript turns and, for an approved knowledge base, a small set of retrieved passages. Answers and citations are saved to PostgreSQL when configured. A started clip is handed out once because playback may be uncertain after a lost response.
- **Background work.** PostgreSQL stores summary and indexing jobs. The worker uses leases and a lease token when writing results. It handles one job of each kind concurrently. PDF extraction runs in a separate process with a resource budget. Summary requests have size and time limits.
- **Trust boundaries.** The dashboard and CLI use the operator API. Recall callbacks have separate signature verification. The playback page uses a per-meeting token to fetch and acknowledge clips. The public ingress exposes only the callback and playback routes. [Deployment and data handling](operations.md)

## Repository map

| Path | Purpose |
| --- | --- |
| [`apps/api/openmeet_api/main.py`](../apps/api/openmeet_api/main.py), [`apps/api/openmeet_api/worker.py`](../apps/api/openmeet_api/worker.py) | API factory, lifespan reconciliation, `/health`, and concurrent background worker. |
| [`apps/api/openmeet_api/core/`](../apps/api/openmeet_api/core/), [`apps/api/openmeet_api/jobs/`](../apps/api/openmeet_api/jobs/) | Configuration, encrypted credentials, PostgreSQL migrations, and leased job queue. |
| [`apps/api/openmeet_api/transports/`](../apps/api/openmeet_api/transports/) | `MeetingTransport` contracts, Recall.ai adapter, and webhook signature verification. |
| [`apps/api/openmeet_api/features/meetings/`](../apps/api/openmeet_api/features/meetings/), [`apps/api/openmeet_api/static/meeting-agent.js`](../apps/api/openmeet_api/static/meeting-agent.js) | Meeting routes, session lifecycle, wake-word detection, live replies, summaries, and browser playback. |
| [`apps/api/openmeet_api/features/knowledge/`](../apps/api/openmeet_api/features/knowledge/), [`apps/api/openmeet_api/features/agent/`](../apps/api/openmeet_api/features/agent/) | Document upload, isolated PDF extraction, pgvector search, answer graph, and voice. |
| [`apps/api/openmeet_api/features/connectors/`](../apps/api/openmeet_api/features/connectors/) | Read-only lookups through Composio and Treg. |
| [`apps/api/migrations/`](../apps/api/migrations/), [`apps/api/tests/`](../apps/api/tests/) | Database schema and backend test suite. |
| [`apps/web/src/app/page.tsx`](../apps/web/src/app/page.tsx), [`apps/web/src/features/`](../apps/web/src/features/) | Feature-sliced Next.js dashboard views (`auth`, `meetings`, `knowledge`, `connectors`, `settings`). |
| [`apps/web/src/app/api/workspace/`](../apps/web/src/app/api/workspace/), [`apps/web/src/lib/api.ts`](../apps/web/src/lib/api.ts) | Authenticated dashboard proxy and browser API client. |
| [`infra/`](../infra/), [`compose.yaml`](../compose.yaml), [`bin/openmeet`](../bin/openmeet) | Hybrid dev Compose stack, production Compose deployment, and operator CLI. |

## Support and verification

| Area | Implemented scope | Release evidence still needed |
| --- | --- | --- |
| Google Meet | Standard `meet.google.com` call links, controlled by host admission and capture settings. | A controlled Meet call from join through audible reply and archive. |
| Zoom | `zoom.us` meeting and personal-room join links, including region subdomains. | A controlled Zoom call and a separate check for accounts that need external-hosted meetings. |
| Live Q&A | English transcription configuration, questions addressed to the bot name, one active meeting. | Interrupted join and leave recovery, question recovery after API restart, and successful playback heard by a participant. |
| Knowledge | PDF, Markdown, and UTF-8 text. One approved base per meeting, with filenames and page numbers where available. | A grounded answer with a matching citation, an unsupported question, and a meeting-only check that makes no retrieval calls. |
| Archive and worker | PostgreSQL transcript export, summaries and retry, and one job per kind. | Fresh and upgrade migrations, timeout recovery, concurrent summary and indexing, and backup restoration. |
| Operator access | Dashboard and command-line join, status, recovery lookup, and leave. | Clean install, reverse proxy routing, and CLI checks against a running API. |

## Release priorities

1. Run the [local checks](../CONTRIBUTING.md#run-checks) and capture results for a clean database and an upgrade. Record the OpenMeet revision, provider region, meeting host relationship, and any feature limits discovered.
2. Complete the [live transport checklist](transport-test.md) on Meet and Zoom. Measure time from a final transcript event to an audible reply, with knowledge retrieval measured separately.
3. Add a CI gate for backend tests with PostgreSQL and pgvector, dashboard type checking and build, and a container build. Add worker and callback health signals for operators.
4. Prioritize archive pagination and prior answer history and revocable sessions for remote dashboard use. Decide on simplifying the live answer pipeline after its behavior has regression coverage. [Full review and progress](code-review.md)

Additional meeting platforms, multi-process API deployments, and a separately hosted bot transport are future work. A new provider would need to implement join, transcript events, playback, leave, and recovery, then pass the same live verification.
