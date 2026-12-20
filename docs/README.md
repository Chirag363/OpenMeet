# OpenMeet Documentation

## Guides

| Document | Purpose |
| --- | --- |
| [architecture.md](architecture.md) | Runtime boundaries, meeting state machine, and target agent-harness architecture (with Mermaid diagrams). |
| [operations.md](operations.md) | Configuration, public callbacks, data handling, backups, upgrades, and troubleshooting. |
| [cli.md](cli.md) | Operator CLI (`./bin/openmeet`) usage, automation, and uncertain-join recovery. |
| [transport-test.md](transport-test.md) | Live Google Meet and Zoom end-to-end verification checklist. |
| [implementation-plan.md](implementation-plan.md) | Current codebase map, implemented scope, and release priorities. |
| [code-review.md](code-review.md) | Original feature review findings and implementation progress. |

## Component READMEs

- [Root README](../README.md) — Overview, diagrams, quick start, and layout.
- [apps/api/README.md](../apps/api/README.md) — FastAPI control plane, worker, module layout, and tests.
- [apps/web/README.md](../apps/web/README.md) — Next.js dashboard, BFF proxy auth flow, and feature slices.
- [infra/README.md](../infra/README.md) — Trust boundaries, Docker Compose, and hybrid dev database setup.
- [packages/README.md](../packages/README.md) — Planned shared harness packages.
- [integrations/README.md](../integrations/README.md) — Planned external agent integrations.
