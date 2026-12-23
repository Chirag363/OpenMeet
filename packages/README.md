# Shared Packages (`packages`)

Boundary for reusable, harness-level packages as OpenMeet evolves from a standalone meeting assistant into an agent-agnostic meeting harness (see [docs/architecture.md](../docs/architecture.md)).

- `contracts/openapi.json` — Generated description of the API. The console's types in `apps/web/src/lib/openapi.ts` come from it

To update both after changing a route or `apps/api/openmeet_api/contracts.py`:

```bash
(cd apps/api && uv run python -m openmeet_api.contracts)
(cd apps/web && npm run types)
```

- [`sdk-python/`](sdk-python/README.md) and [`sdk-typescript/`](sdk-typescript/README.md) — Small clients for writing your own meeting agent. Both sit on top of the MCP server and are not published to PyPI or npm yet
