# 08 · Security boundary

See [S0 system architecture](v2/S0-system-architecture.md) for threat model, ADRs and the S0–S6 implementation order.

## Scope and release gate

DataControl permanently excludes real business databases, production SQL execution and real business records (including masked records). Only metadata and human-created examples/synthetic fixtures enter the domain corpus. Current development is for controlled loopback use with synthetic assets, not approved for organizational deployment. Staging/production startup is deliberately blocked at Portal, Gateway and MCP until the S6 acceptance gate is implemented.

## Implemented local controls

- All ordinary Portal API routes require a valid user in development; login and health have limited exceptions. Object ownership and administrator authorization continue to apply. Separate internal service credentials have a restricted metadata-read/introspection scope and are not user credentials.
- Development login issues opaque server-side bearer sessions, stored as hashes; logout and logout-all revoke them. Interactive grants are bound to the issuing session. HMAC tokens are rejected in protected development; browser login uses an HttpOnly SameSite=Strict cookie and exact loopback origin plus custom-header validation for state-changing requests. Direct local CLI/API clients retain opaque bearer support.
- Portal and Gateway service tokens are created by the launcher in the ignored local security directory. The Gateway client sends its token to the configured loopback origin only. Do not print or commit credentials.
- Portal issues opaque, expiring run grants (only hashes are persisted). Gateway checks run ID/mode/tier; MCP validates grants via Portal and binds request identity, without exposing the token to the model prompt. Grants check current user, resource state, session and knowledge revision. Activation is single-use, with a durable 45-second lease renewed every 10 seconds and revocation after completion. Test fixtures alone can retain the historical static identity.
- Agent child environment is allowlisted, output and event buffers are bounded, and local-model calls share one admission slot across one-shot and streaming Gateway calls. Markdown does not load remote images or external links. External models are denied by default. Explicit developer opt-in is for synthetic experiments only, never internal metadata.
- Governance objects have separate content versions and optimistic row revisions; protected write/approval requests must submit the revision they read. Concurrent changes produce a conflict rather than silently replacing reviewed content. SQLite triggers advance a knowledge revision on authoritative writes; runs, checkpoints and artifact approval reject drift. This is not an immutable historical snapshot.
- Installation no longer reseeds a populated application database. Verification uses a temporary application/search database. Local runtime directories are ignored by Git.

## Remaining pre-production blockers

- S1: approve HTTPS cookie origin configuration or organization SSO; local password change, account lifecycle and shared login limits are implemented; organization identity policy still requires approval. Confirm whether organization requires asset-level metadata ACLs. Internal metadata service remains a scoped service account, not asset-level delegated authorization.
- S2: operating-system/container-level filesystem, process, network and secret isolation, default-deny egress, OS-backed capability containment, tool allowlist now defaults to deny unknown tools; OS enforcement remains mandatory. Environment filtering alone is not a sandbox. Local secrets under the same OS account remain readable by that account; Windows ACL deployment is not certified.
- S3: transaction/load tests on the approved application database, explicit consistent metadata snapshot export/verification is implemented; automatic historical snapshot retention and derived index freshness and independent review. SQLite remains the development baseline; optimistic row revisions do not establish global multi-user consistency.
- S4: unify task/agent execution lifecycle, durable capacity coordination and failure recovery. SQLite durable admission supplements in-process limits and concurrent admission is regression-tested; multi-host coordination and fault testing are not certified. Capacity rejection defers business tasks without spending an attempt.
- S5: dependency locking, SBOM, vulnerability/secret/static scans, approved offline release, audit retention, deployment topology and real restore acceptance. Isolated SQLite recovery drill now revokes copied credentials and invalidates live worker fences.
- S6: protected end-to-end, multi-user negative/chaos and restore tests in the target environment; independent review before release. Do not remove the startup block just to run a demo.

DuckDB remains an evaluation backend, not a secure execution boundary. No live production-data connector may be added.

## Migration gate

The source baseline is `Hunter-ZK/DataAgent-dsh@f04e266c6fe93e6e89d7e4b5c6e31128082a8c96`. Agent3 Core remains deterministic; dsh is a replaceable runtime, not the security authority. CI on a local stub validates the call chain but is not real-model or production acceptance. `agent/runtime-manifest.json` remains subject to its own integration gate.
