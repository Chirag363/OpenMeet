# OpenMeet

OpenMeet is a self-hosted meeting assistant for Google Meet and Zoom. It answers named questions aloud, archives transcripts and summaries, and can use a selected knowledge base for document-backed answers.

## Run with Docker Compose

1. Copy `.env.example` to `.env`. Set `OPENMEET_PUBLIC_URL` to the public HTTPS origin for the API callbacks. Generate two independent tokens for `OPENMEET_ADMIN_TOKEN` and `OPENMEET_DB_PASSWORD`, and a separate key for `OPENMEET_ENCRYPTION_KEY`.

   ```sh
   python3 -c 'import secrets; print(secrets.token_urlsafe(32)); print(secrets.token_urlsafe(32))'
   python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
   ```

2. Start PostgreSQL with pgvector, FastAPI, the worker, and Next.js.

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

3. Open [localhost:3000](http://localhost:3000) and sign in with your operator token. In **Settings**, enter your Recall region and API key, Recall workspace signing secret, and OpenAI API key. **Check connections** checks Recall and the configured OpenAI models.
4. On your public HTTPS origin, route `/transport/recall/lifecycle`, `/transport/recall/transcript`, `/transport/agent.js`, and `/transport/agent/*` to FastAPI on port 8000. In Recall, subscribe the lifecycle endpoint to bot status changes. OpenMeet registers the transcript callback when it creates each bot.
5. On **Meetings**, join a call you control and admit the bot. Once it is listening, say “OpenMeet, what did we decide?” in a single turn. Confirm the reply appears in the dashboard and that participants can hear it. Leave the call from the dashboard to exercise archiving.

For a remote dashboard, serve Next.js over HTTPS with `OPENMEET_DASHBOARD_HTTPS=1`. Keep PostgreSQL and the administrative FastAPI routes on private ingress. For Zoom meetings hosted by a different account, verify the workspace's Zoom authorization and test joining before relying on that scenario.

## Use the dashboard

| Section | What you can do |
| --- | --- |
| **Meetings** | Join or leave, recover bot status, view live transcripts and answers, download full transcripts, and review or delete archived meetings. Summaries, decisions, and action items appear after the worker processes the final transcript. |
| **Knowledge bases** | Create a base, upload PDF, Markdown, or UTF-8 text, and watch indexing progress. Select a ready base when joining to allow document citations. Choose **Meeting conversation only** to use the transcript without vector search. |
| **Settings** | Save encrypted credentials, check provider access, and inspect storage configuration. |

Uploads are limited to 5 MB. PDFs need selectable text and may contain up to 100 pages. The default low-latency transcription mode supports English. OpenMeet stores transcripts, answers, summaries, and indexed text in PostgreSQL. It discards successful upload binaries after indexing. Recall processes live meeting audio. OpenAI receives the text needed for answering, summarizing, and embedding.

Back up both Compose volumes and store `OPENMEET_ENCRYPTION_KEY` separately. Deleting a meeting removes its OpenMeet archive. Deleting a document removes its chunks from future retrieval. OpenMeet supports one active call per installation. The API keeps any in-flight voice clip in memory and resumes persisted meeting state after a restart.

## Local development

Use Python 3.13 with uv and libpq, and Node.js 20.9 or later. Point `OPENMEET_DATABASE_URL` at a PostgreSQL database accessible from the API and worker. The PostgreSQL role needs permission to create the tables and use pgvector. Set `OPENMEET_ENABLE_KNOWLEDGE=0` to use PostgreSQL without document retrieval. Leave the database URL empty for an in-memory transport check.

Start the API and worker in separate terminals from `backend/`.

```sh
uv sync --locked
uv run --env-file ../.env uvicorn app.main:app --no-access-log
```

```sh
uv run --env-file ../.env python -m app.worker
```

Start the dashboard from `frontend/`.

```sh
npm ci
npm run dev
```

For the backend test suite, run `uv run pytest -q` from `backend/`. Set `OPENMEET_TEST_DATABASE_URL` to a disposable PostgreSQL database with pgvector to include the archive and vector job integration test. Frontend checks are `npm run typecheck` and `npm run build`.

[Implementation plan](docs/implementation-plan.md) · [Live transport test guide](docs/transport-test.md)
