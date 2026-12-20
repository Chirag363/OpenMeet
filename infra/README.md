# OpenMeet Infrastructure (`infra`)

Deployment topology, network trust boundaries, and local development database orchestration.

## Network Trust Boundaries

```mermaid
flowchart TB
    subgraph Internet["Public Internet"]
        Recall["Recall.ai Cloud"]
        Browser["Operator Browser"]
    end

    subgraph Edge["Reverse Proxy (TLS Termination)"]
        Public["Public Callback Origin (OPENMEET_PUBLIC_URL)"]
        Private["Private / VPN Ingress"]
    end

    subgraph Stack["Docker Compose Stack"]
        Web["dashboard :3000 (loopback)"]
        API["api :8000 (loopback, 1 worker)"]
        Worker["worker"]
        DB[("db: pgvector/pgvector:0.8.7-pg18 (internal)")]
        Vol[("credentials volume")]
    end

    Recall -->|"ONLY /transport/recall/* and /transport/agent*"| Public
    Public --> API
    Browser --> Private
    Private --> Web
    Web -->|"http://api:8000"| API
    API --> DB
    Worker --> DB
    API --- Vol
    Worker --- Vol
```

> Never expose `/transport/settings`, `/transport/sessions`, `/transport/knowledge`, `/docs`, or PostgreSQL on the public callback origin.

## Files

- Root [`compose.yaml`](../compose.yaml) — Full production-style stack (`db`, `api`, `worker`, `dashboard`) built from `apps/api` and `apps/web`.
- [`infra/compose.dev.yaml`](compose.dev.yaml) — Database-only Compose file exposing PostgreSQL + `pgvector` on `127.0.0.1:5432` for hybrid native development and running `apps/api/tests/test_postgres.py`.

## Usage

### Full Stack (Self-Hosting & End-to-End Testing)

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f api worker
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
