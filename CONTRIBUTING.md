# Contributing to OpenMeet

Read the [architecture map](docs/implementation-plan.md) to find the feature you want to change. For a bug report, include the revision, whether you used Compose or a native install, the platform, the meeting status, and the steps that led to the problem. Use redacted logs. Keep API keys, signing secrets, meeting links, and participant data out of public reports and fixtures.

## Develop locally

Use Python 3.13 and Node.js 24 to match the container images. The backend declares Python 3.12 or newer. Install `uv` and `libpq` for native backend development. Use a disposable PostgreSQL database with pgvector for the full workflow. [Configuration reference](docs/operations.md#configuration)

1. Copy `.env.example` to `.env` and follow the [quick start](README.md#quick-start) to generate application secrets. Set `OPENMEET_DATABASE_URL` to a database reachable from the host. The bundled Compose database has no published host port. Use a separately reachable database for native development, or run the whole stack through Compose.
2. Start the API from `backend/`:

   ```sh
   cd backend
   uv sync --locked
   uv run --locked --env-file ../.env uvicorn app.main:app --workers 1 --no-access-log
   ```

3. Start the worker from `backend/` in another terminal:

   ```sh
   uv run --locked --env-file ../.env python -m app.worker
   ```

4. Start the dashboard from `frontend/` in another terminal:

   ```sh
   npm ci
   npm run dev
   ```

The dashboard uses [port 3000](http://localhost:3000) and the API uses [port 8000](http://127.0.0.1:8000/docs). For a temporary transport-only run, leave `OPENMEET_DATABASE_URL` blank and start only the API and your client. An in-memory run has no persistent archive or knowledge indexing. Use the [callback guide](docs/operations.md#public-callbacks) for a real provider call.

## Run checks

From `backend/`, run:

```sh
uv sync --locked
uv run --locked pytest -q
```

To exercise storage, migrations, summaries, and vector indexing, set `OPENMEET_TEST_DATABASE_URL` to a disposable PostgreSQL database with pgvector and rerun the suite. The PostgreSQL fixture creates and drops a temporary schema and skips if the variable is unset. The backend tests use test credentials and fake providers. Live callback and playback checks are separate. [Transport verification](docs/transport-test.md)

From `frontend/`, run:

```sh
npm ci
npm run typecheck
npm run build
```

For a CLI change, run `./bin/openmeet --help` and the affected command from the repository root. Use a controlled API instance to verify the resulting status, exit code, and separation of JSON output from diagnostics. [CLI guide](docs/cli.md)

## Prepare a change for review

- Explain the affected workflow and list the checks you ran, including whether PostgreSQL or a live provider was involved.
- Add a focused regression check for changes to lifecycle, authentication, migrations, or job behavior. Prefer fake providers and disposable data.
- Add a new migration for schema changes. Keep applied migration files stable and register new files in the [migration runner](backend/app/db/postgres.py).
- Update the environment template and [configuration reference](docs/operations.md#configuration) when introducing or changing a setting. Update the [CLI guide](docs/cli.md) when changing a flag or exit code.
