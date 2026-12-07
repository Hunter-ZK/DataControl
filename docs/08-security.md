# 08 · Security boundary

## Portal

- user-facing asset services remain read-only;
- authentication/authorization is enforced by Portal endpoints where currently implemented;
- stable asset IDs are used for references;
- application audit data remains Portal-owned;
- the development Token signing secret may use a fixed local-only fallback; staging/production must set `DATACONTROL_ENV=staging|production` and a unique `DATACONTROL_AUTH_SECRET` of at least 32 UTF-8 bytes. Startup fails closed if either production requirement is not met.

Generate a secret outside the repository, for example:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Inject it through the deployment secret manager or process environment. Do not commit it to `.env`, Git, logs or images. Changing the secret invalidates previously issued tokens.

## Embedded DataAgent

- DataAgent code is shipped under `DataControl/agent`, not fetched from another repository at runtime;
- dsh is a replaceable Agent Runtime, not a security boundary by itself;
- MCP/HTTP/CLI adapters must remain thin protocol projections;
- Agent3 Core owns deterministic semantic/SQL validation and policy decisions;
- production database credentials are never given to dsh;
- production SQL execution is disabled in the current product boundary;
- unexpected write/approval surfaces are rejected unless explicitly introduced by a later approved scope;
- hidden model reasoning is not exposed to the Portal;
- detailed debug capture is disabled by default; when explicitly enabled it records bounded event metadata only, not prompts, SQL, tool inputs/results, model output, raw stdout or stderr.

## Known pre-production blockers

Scope clarification: DataControl permanently excludes real business databases, business records (including masked records), production SQL execution and production row-level data access. Only metadata and human-created examples/test fixtures enter the domain corpus. Full multi-user identity/metadata authorization is deferred until relevant deployment; local single-user development on synthetic assets may proceed. The findings below describe historical code gaps, not a requirement to add production data access.

- The current MCP server is deliberately gated by `AGENT3_MCP_POC_MODE=1` and uses a static development identity. It is not a multi-user authorization design.
- The Portal currently authenticates Agent conversations, but the user identity is not propagated into the dsh/MCP request context. Future identity propagation is for conversation ownership, task/artifact isolation and metadata maintenance. The historical RowFilterPolicy is not a product requirement; production row-level data authorization is out of scope.
- Some asset and semantic read APIs remain unauthenticated in the current development portal. Keep the development service loopback-restricted; define endpoint authentication before internal multi-user deployment. Fine-grained metadata ACLs are required only if the organization restricts metadata access.
- The Agent Gateway has no independent end-user authentication and must remain bound to loopback behind the authenticated Portal. Do not expose port 8910 or MCP port 8900 to a user network.
- DuckDB is an evaluation backend, not a secure sandbox boundary. Any future sandbox must add OS/container isolation, resource quotas, no production credentials and default-deny network access.

## Migration gate

The source baseline is `Hunter-ZK/DataAgent-dsh@f04e266c6fe93e6e89d7e4b5c6e31128082a8c96`. Migration must preserve its architecture/security invariants rather than blindly copy files. `agent/runtime-manifest.json` remains `integrated: false` until the local runtime and end-to-end acceptance pass.
