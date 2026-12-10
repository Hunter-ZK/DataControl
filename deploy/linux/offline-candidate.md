# Offline release candidate integrity

This procedure only inventories a separately staged candidate directory. It does not
build an offline release, scan the contents of archives, sign artifacts, or authorize
deployment. Inspect each artifact and archive for credentials, metadata, model traces,
business data and vulnerable dependencies before staging.

Supported top-level folders: wheelhouse, frontend, images, locks, evidence, docs.
Do not use the repository root, the application database directory or an existing
production installation. Use a new operator-controlled staging directory with no
concurrent writers. Stage only approved build artifacts, dependency locks, candidate
SBOM/scan reports and non-sensitive installation instructions.

~~~sh
python scripts/release_manifest.py create /path/to/staged-candidate --commit <full-40-character-commit> --target linux-x86_64-py3.14
python scripts/release_manifest.py verify /path/to/staged-candidate --expected-sha256 <trusted-manifest-sha256> --expected-commit <full-40-character-commit> --expected-target linux-x86_64-py3.14
~~~

Verify on the destination before installation. Transfer the expected manifest digest
via an independently authenticated channel; SHA-256 alone does not provide provenance.
The tool rejects unlisted or changed files, symlinks, hard links and selected sensitive
file types. It cannot detect all sensitive contents; it does not read archive members.
The result always reports productionApproved=false and signatureVerified=false.
Separate artifact signing, locked dependencies, air-gap install, target Linux OS
containment, HTTPS, capacity, recovery and approval are mandatory release gates.
