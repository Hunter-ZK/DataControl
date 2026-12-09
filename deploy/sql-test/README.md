# Synthetic SQL test isolation candidate

Build on a trusted development/build machine, not in the air-gapped environment:
```sh
docker build -f deploy/sql-test/Dockerfile -t datacontrol-sql-test:dev .
docker run --rm -i --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m --cap-drop ALL --security-opt no-new-privileges --memory 256m --cpus 1 --pids-limit 32 datacontrol-sql-test:dev < deploy/sql-test/example.json
```

Exit 0 means fixture assertion passed; 1 means execution/rejection/assertion failure; 2 means invalid test case.
The image has no application credentials, no host volume or Docker socket, no network, no production database, and runs as a non-root user. Only synthetic fixtures are permitted. The container settings are a candidate, not a certified hostile multi-tenant boundary. Do not expose this as a public API or give Portal/Agent access to a Docker socket. Final deployment requires target-host isolation, resource exhaustion, concurrency, cleanup and independent review. Production startup remains blocked.

The example Dockerfile resolves dependencies at build time; it is not an approved locked offline release. Build the final image from vetted locked dependencies and a digest-pinned base; transfer verified artifacts only.
