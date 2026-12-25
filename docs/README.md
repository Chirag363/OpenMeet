# OpenMeet Documentation

## Guides

| Document | Purpose |
| --- | --- |
| [architecture.md](architecture.md) | Runtime boundaries, meeting state machine, and target agent-harness architecture (with Mermaid diagrams). |
| [operations.md](operations.md) | Configuration, public callbacks, data handling, backups, upgrades, and troubleshooting. |
| [vps.md](vps.md) | Running OpenMeet on a server with your own domain. |
| [cli.md](cli.md) | Operator CLI (`./bin/openmeet`) usage, automation, and uncertain-join recovery. |
| [transport-test.md](transport-test.md) | Live Google Meet and Zoom end-to-end verification checklist. |
| [implementation-plan.md](implementation-plan.md) | Current codebase map, implemented scope, and release priorities. |
| [code-review.md](code-review.md) | Original feature review findings and implementation progress. |

## Component READMEs

- [Root README](../README.md) — Overview, diagrams, quick start, and layout.
- [apps/api/README.md](../apps/api/README.md) — FastAPI control plane, worker, module layout, and tests.
- [apps/web/README.md](../apps/web/README.md) — Landing page and console: sign-in flow and feature folders.
- [apps/coder](operations.md#coding-service) — Optional coding service for website and code tasks.
- [infra/README.md](../infra/README.md) — Trust boundaries, Docker Compose, and hybrid dev database setup.
- [packages/README.md](../packages/README.md) — API contract, Python and TypeScript SDKs.
- [integrations/README.md](../integrations/README.md) — Connect OpenDual, OpenMausBot, Claude Code, or any MCP client.
