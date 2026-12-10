# S5 release and recovery — implementation increment

## Recovery

- Back up the application database using SQLite online backup; do not copy a live WAL-backed database using ordinary file copy.
- Run `python scripts/backup_knowledge.py --source .local/datacontrol.db --output .local/backups/<unique>.db --verify-rebuild` on a controlled local synthetic corpus. Choose a new destination.
- Recovery drill restores only into a temporary directory, revokes copied auth sessions and run grants, clears provider session handles, invalidates task leases, and rebuilds the derived search index. Verify counts, SHA-256 and integrity.
- Real restoration requires stopped services, migration/version verification, access-controlled storage, credential rotation, revocation, index rebuild and independent acceptance. Backup contains sensitive account hashes and application history. Encryption and retention remain deployment responsibilities.

## Release evidence

Production remains blocked. Before release: approve platform-specific dependency lockfiles and artifact digests, verify registry provenance, build offline wheelhouse and Node dependencies on the target OS/architecture, test installation without network, retain signed artifacts and attestations, review vulnerabilities and exceptions, complete S6 tests. Never upload local databases, credentials, traces or internal metadata to CI.


### Build-time evidence workflow

`security-evidence.yml` resolves the Python 3.14 Linux source-build environment, produces candidate npm lockfiles (without install scripts), Python/Node SBOMs and advisory/static analysis reports. The workflow fails on advisory or scanner failures according to configured gates; evidence is retained separately. These are *candidate* inventories, not approved lockfiles. Only public package identifiers are sent to advisory registries in GitHub CI, not application or user data. No scanner or registry access is introduced into protected runtime. Other target OS/architecture builds, scanner provenance/version pinning, hash-locked offline install, secret scanning, signed release and remediation remain required.


## 2026-12-10 当前证据状态

- [security-evidence workflow 48447570433](https://github.com/Hunter-ZK/DataControl/actions/runs/48447570433) 在当前代码基线通过；其输出仍属于候选 SBOM、依赖/静态分析证据，不是已批准的正式依赖锁文件。
- [主 CI 48447570403](https://github.com/Hunter-ZK/DataControl/actions/runs/48447570403) 17/17 jobs 通过；这不替代目标 Linux 服务器离线安装和恢复演练。
- 当前尚未证明：目标 OS/架构完整 lockfile、离线 wheelhouse/Node 包、签名制品与来源证明、秘密扫描及例外审批、加密备份与保留策略、异机恢复和正式 S6 验收。
- 生产启动仍应 fail closed；不得通过配置开关绕过 S0 release gate。当前没有可宣称的生产发布包。

## Follow-up increment

Organization-table counts and department-rule ownership/actor invariants are included in backup/recovery checks. A trusted expected SHA-256 can be required before temporary recovery. Existing synthetic pilot upgrade produces a separate pre-migration SQLite snapshot. Candidate offline files can be inventoried and verified with `scripts/release_manifest.py`; see [offline candidate](../../deploy/linux/offline-candidate.md). No signature, complete offline dependency bundle, encryption or production restore approval is implied.
