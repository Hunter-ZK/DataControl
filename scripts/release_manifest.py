"""Offline candidate artifact inventory; integrity only, not release signing.

Operate on a separately staged artifact directory, never the project checkout.
The trusted expected manifest digest must arrive through a separate channel.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MANIFEST = "candidate-manifest.json"
ALLOWED_ROOTS = {"wheelhouse", "frontend", "images", "locks", "evidence", "docs"}
FORBIDDEN_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".pfx", ".p12", ".env", ".log"}
MAX_FILES = 20_000
MAX_MANIFEST = 8_000_000


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_root(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Use a real staged artifact directory")
    return root.resolve()


def inventory(root):
    root = safe_root(root)
    entries = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if relative.as_posix() == MANIFEST:
            if path.is_symlink() or not path.is_file():
                raise ValueError("Manifest must be a regular file")
            continue
        if (relative.parts[0] not in ALLOWED_ROOTS
                or any(part.startswith(".") for part in relative.parts)
                or path.suffix.lower() in FORBIDDEN_SUFFIXES
                or path.name.lower() in {"services.json", "credentials.json", "secrets.json"}):
            raise ValueError("Unexpected or sensitive path in staged artifacts")
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError("Symlink or special artifact refused")
        if stat.S_ISDIR(mode):
            continue
        if path.stat().st_nlink != 1:
            raise ValueError("Hard-linked artifact refused")
        if len(entries) >= MAX_FILES:
            raise ValueError("Too many staged files")
        entries.append({"path": relative.as_posix(), "size": path.stat().st_size, "sha256": digest(path)})
    if not entries:
        raise ValueError("No staged files")
    return entries


def create(root, commit, target):
    root = safe_root(root)
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"linux-(x86_64|aarch64)-py3\.(13|14)", target):
        raise ValueError("Full commit and explicit Linux/Python target required")
    manifest = root / MANIFEST
    if manifest.exists() or manifest.is_symlink():
        raise FileExistsError("Refusing to replace existing manifest")
    files = inventory(root)
    data = {"schemaVersion": 1, "classification": "unapproved_candidate", "sourceCommit": commit,
            "target": target, "files": files, "productionApproved": False}
    raw = (json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Manifest exceeds size budget")
    fd = os.open(manifest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
    return {"manifestSha256": hashlib.sha256(raw).hexdigest(), "fileCount": len(files),
            "productionApproved": False}


def verify(root, expected_sha256, *, expected_commit=None, expected_target=None):
    root = safe_root(root)
    manifest = root / MANIFEST
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > MAX_MANIFEST:
        raise ValueError("Missing or invalid manifest")
    raw = manifest.read_bytes()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256) or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Manifest digest mismatch")
    data = json.loads(raw)
    if (not isinstance(data, dict) or data.get("schemaVersion") != 1
            or data.get("classification") != "unapproved_candidate" or data.get("productionApproved") is not False
            or not re.fullmatch(r"[0-9a-f]{40}", str(data.get("sourceCommit")))
            or not re.fullmatch(r"linux-(x86_64|aarch64)-py3\.(13|14)", str(data.get("target")))):
        raise ValueError("Invalid candidate manifest")
    if expected_commit and data["sourceCommit"] != expected_commit:
        raise ValueError("Unexpected source commit")
    if expected_target and data["target"] != expected_target:
        raise ValueError("Unexpected platform target")
    files = inventory(root)
    if files != data.get("files"):
        raise ValueError("Staged artifacts differ from manifest")
    return {"integrityVerified": True, "fileCount": len(files), "sourceCommit": data["sourceCommit"],
            "target": data["target"], "signatureVerified": False, "productionApproved": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    gen = subs.add_parser("create")
    gen.add_argument("root", type=Path)
    gen.add_argument("--commit", required=True)
    gen.add_argument("--target", required=True)
    check = subs.add_parser("verify")
    check.add_argument("root", type=Path)
    check.add_argument("--expected-sha256", required=True)
    check.add_argument("--expected-commit")
    check.add_argument("--expected-target")
    args = parser.parse_args()
    try:
        result = (create(args.root, args.commit, args.target) if args.action == "create"
                  else verify(args.root, args.expected_sha256, expected_commit=args.expected_commit,
                              expected_target=args.expected_target))
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, f"Candidate verification failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
