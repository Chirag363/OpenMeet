# Shared Packages (`packages`)

Reserved boundary for reusable, harness-level packages as OpenMeet evolves from a standalone meeting assistant into an agent-agnostic meeting harness (see [docs/architecture.md](../docs/architecture.md)).

Planned additions (extracted as contracts stabilize — no premature empty stubs):

- `contracts/` — Exported OpenAPI specification, event schemas, and generated TypeScript types
- `mcp-server/` — Inbound MCP server exposing `openmeet.*` meeting tools to external agents
- `sdk-python/` — Thin typed Python client over REST + SSE + MCP
- `sdk-typescript/` — Thin typed TypeScript client over REST + SSE + MCP
