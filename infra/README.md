# OpenMeet Infrastructure (`infra`)

Deployment topology, network trust boundaries, and local development database orchestration.

## Network Trust Boundaries

```mermaid
flowchart TB
    Recall["Recall.ai"] -->|"HTTPS"| Edge["Caddy, a tunnel, or your own proxy"]
    Edge -->|"Public hostname: callbacks only"| API
    Browser["Your browser and agents"] -->|"localhost, SSH, or a private network"| API

    subgraph Stack["Docker Compose"]
        API["api :8000 (API, console, background jobs)"]
        DB[("db (PostgreSQL + pgvector, internal)")]
        Vol[("credentials volume")]
    end

    API --> DB
    API --- Vol
```

OpenMeet refuses everything except the callbacks on a public hostname, so a proxy that forwards the whole port does not expose the console. [Public callbacks](../docs/operations.md#public-callbacks)

> Never expose `/transport/settings`, `/transport/sessions`, `/transport/knowledge`, `/docs`, or PostgreSQL on the public callback origin.

`/mcp` and `/gateway/events` are for outside agents. They follow the same rule. [Agent gateway](../docs/operations.md#agent-gateway)

## Files

- Root [`compose.yaml`](../compose.yaml) — The database and OpenMeet, plus an optional tunnel or Caddy chosen by `COMPOSE_PROFILES`.
- [`infra/compose.dev.yaml`](compose.dev.yaml) — Database-only Compose file exposing PostgreSQL + `pgvector` on `127.0.0.1:5432` for hybrid native development and running `apps/api/tests/test_postgres.py`.

## Usage

### Full Stack (Self-Hosting & End-to-End Testing)

```sh
./bin/openmeet setup
docker compose ps
docker compose logs -f api
```

### Hybrid Local Development (DB Only)

```sh
docker compose -f infra/compose.dev.yaml up -d --wait db
```

Stop without removing data:

```sh
docker compose -f infra/compose.dev.yaml down
```

See [docs/operations.md](../docs/operations.md) for backups, restores, configuration reference, and troubleshooting.
