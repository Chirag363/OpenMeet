# Contributing to OpenMeet

Read the [architecture guide](docs/architecture.md) and [implementation plan](docs/implementation-plan.md) to find the feature you want to change. For a bug report, include the revision, whether you used Compose or a native install, the platform, the meeting status, and the steps that led to the problem. Use redacted logs. Keep API keys, signing secrets, meeting links, and participant data out of public reports and fixtures.

## Develop locally

Use Python 3.13 and Node.js 24 to match the container image. The backend declares Python 3.12 or newer. Install `uv` and `libpq` for native backend development. Use a disposable PostgreSQL database with pgvector for the full workflow. [Configuration reference](docs/operations.md#configuration)

1. Run `./bin/openmeet setup --no-start` to create `.env` with secrets. For hybrid local development, start only PostgreSQL with `pgvector` using `docker compose -f infra/compose.dev.yaml up -d --wait db` (binds `127.0.0.1:5432`) and set `OPENMEET_DATABASE_URL` in `.env` accordingly.
2. Start the API from `apps/api/`:

   ```sh
   cd apps/api
   uv sync --locked
   uv run --locked --env-file ../../.env uvicorn openmeet_api.main:app --workers 1 --no-access-log
   ```

3. Start the worker from `apps/api/` in another terminal:

   ```sh
   uv run --locked --env-file ../../.env python -m openmeet_api.worker
   ```

4. Start the dashboard from `apps/web/` in another terminal:

   ```sh
   cd apps/web
   npm ci
   npm run dev
   ```

During development the console is on [port 3000](http://localhost:3000) and passes requests to the API on [port 8000](http://127.0.0.1:8000/docs). After `npm run build`, the API also serves the built console itself. For a temporary transport-only run, leave `OPENMEET_DATABASE_URL` blank and start only the API and your client. An in-memory run has no persistent archive or knowledge indexing. Use the [callback guide](docs/operations.md#public-callbacks) for a real provider call.

## Run checks

From `apps/api/`, run:

```sh
uv sync --locked
uv run --locked pytest -q
```

To exercise storage, migrations, summaries, and vector indexing, set `OPENMEET_TEST_DATABASE_URL` to a disposable PostgreSQL database with pgvector (such as `infra/compose.dev.yaml`) and rerun the suite. The PostgreSQL fixture creates and drops a temporary schema and skips if the variable is unset. The backend tests use test credentials and fake providers. Live callback and playback checks are separate. [Transport verification](docs/transport-test.md)

From `apps/web/`, run:

```sh
npm ci
npm run typecheck
npm run build
```

For the coding service and the OpenMausBot bridge, run these from the repository root:

```sh
node --test apps/coder/coder.test.mjs
uv run --no-project --with-editable ./packages/sdk-python python integrations/openmausbot/test_bridge.py
```

For a CLI change, run `./bin/openmeet --help` and the affected command from the repository root. Use a controlled API instance to verify the resulting status, exit code, and separation of JSON output from diagnostics. [CLI guide](docs/cli.md)

## Prepare a change for review

- Explain the affected workflow and list the checks you ran, including whether PostgreSQL or a live provider was involved.
- Add a focused regression check for changes to lifecycle, authentication, migrations, or job behavior. Prefer fake providers and disposable data.
- Add a new migration for schema changes. Keep applied migration files stable and register new files in the [migration runner](apps/api/openmeet_api/core/db.py).
- Update the environment template and [configuration reference](docs/operations.md#configuration) when introducing or changing a setting. Update the [CLI guide](docs/cli.md) when changing a flag or exit code.
