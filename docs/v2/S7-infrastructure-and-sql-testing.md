# DataControl infrastructure and SQL test increment

Baseline 92d8ed9; this increment implements local code and acceptance candidates, not S6 sign-off.

## Fixed boundaries
- Existing application/metadata SQLite remains; no business DB connections. Only artificial fixtures in independent DuckDB test environments.
- Production/staging startup remains denied. Never expose a developer profile for organizational use.
- The SQL test CLI distinguishes execution success from explicit expected-result assertions. Expected results are independently supplied; passing is limited to the tested fixtures and compatible dialect, not production correctness.

## Changes and acceptance
- Argon2id via argon2-cffi; verify old scrypt hashes and CAS-upgrade at login. Casbin permission decisions default deny; ADMIN/DEVELOPER behavior preserved. Resource owner checks remain mandatory. Configurable roles and independent review policy still require product confirmation.
- SQL test-case schema, bounded rows/tables/columns and payload, identifier/type allowlists, parameterized fixture insertion, bounded subprocess and exact column/row assertions. Local runner remains unexposed; Docker candidate with independent CI smoke and negative tests. No real data, no DDL from user, no automatic fixture inference.
- Nginx example provides TLS, request limits and blocks internal routes. Not enabled: formal domain, trusted proxy and cookie/CSRF policy remain S1/S6 gates. Verify CSP against the built Vue UI, rather than shipping an untested policy.
- k6 metadata baseline: run only against a controlled synthetic environment. Set DC_BASE_URL, DC_TEST_TOKENS (comma-separated independent user sessions), DC_VUS=10/50/100 and DC_DURATION. This is not Agent or SQL load acceptance.
- SQLite task admission now serializes quota checks with writes; defaults are 10 nonterminal tasks per user and 100 globally (initial engineering limits, not measured capacity). Idempotent replays remain allowed and terminal tasks free slots. Non-SQLite admission is denied pending a verified replacement. Concurrent submission regression test added.
- Existing business-task Worker retains domain state, idempotency key, lease/fence/checkpoints. Celery/Redis migration is not approved until a spike proves Python 3.14, offline dependencies, durable dispatch/outbox, duplicate delivery, cancellation and preserved domain state. No new broker or task execution interface was installed here.
- Existing security-evidence CI is retained. uv lock, SBOM, artifact signing/checksum, offline build and scans still need independent acceptance; no invented lockfile or audit result.
- See docs/08-security.md and S0-system-architecture.md for remaining S1–S6 requirements.

## References
- https://casbin.apache.org/docs/python-rbac-tutorial/
- https://argon2-cffi.readthedocs.io/
- https://duckdb.org/security
- https://docs.getdbt.com/docs/build/unit-tests
- https://docs.celeryq.dev/
- https://grafana.com/docs/k6/
