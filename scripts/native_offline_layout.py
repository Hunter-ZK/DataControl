"""Assemble and restore an unapproved Linux staging payload. No service or database writes.

Use a trusted copy of this verifier, not one obtained from the candidate.
The caller must independently authenticate the manifest, commit and target.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from email.parser import BytesParser
import json
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import release_manifest as inventory

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "20261225_0030"
MAP = "locks/install-map.json"
PIP_LOCK = "locks/python.txt"
BOM = "evidence/component-inventory.json"
SURFACES = ("web", "admin-web")
TOOLS = ("staging_portal", "native_operations", "native_dictionary", "native_dictionary_changes", "scoped_worker")
TEMPLATES = ("portal-staging.env.example", "datacontrol-portal-staging.service", "datacontrol-worker@.service",
             "datacontrol-maintenance.service", "datacontrol-maintenance.timer")
STATIC = ("alembic.ini", "migrations/env.py", *(f"scripts/{s}.py" for s in TOOLS),
          *(f"templates/{p}" for p in TEMPLATES))
PAYLOAD = "images/runtime/"
MIGRATION = re.compile(r"migrations/versions/(\d{8}_(\d{4}))_[a-z0-9_]+\.py")
ASSET = re.compile(r"(?:web|admin-web)/dist/(?:index\.html|assets/[A-Za-z0-9_-]+\.(?:js|css|woff2?|svg|png))")
WHEEL = re.compile(r"[A-Za-z0-9_]+-[A-Za-z0-9_.+!]+-[A-Za-z0-9._-]+\.whl")


def _target():
    return f"{platform.system().lower()}-{platform.machine()}-py{sys.version_info.major}.{sys.version_info.minor}"


def _file(path):
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
        raise ValueError("Only singly linked regular files are accepted")
    return path


def _copy(source, destination):
    _file(source)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with source.open("rb") as reader, destination.open("xb") as writer:
        shutil.copyfileobj(reader, writer)


@contextmanager
def _fresh(path):
    if path.exists() or path.is_symlink():
        raise ValueError("Use a new destination; previous releases are never overwritten")
    with tempfile.TemporaryDirectory(dir=path.parent, prefix="dc-restore-") as temp:
        root = Path(temp) / "payload"
        root.mkdir(mode=0o700)
        yield root
        if path.exists() or path.is_symlink():
            raise ValueError("Destination changed")
        root.rename(path)


def _json(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def _wheel(path, source=None):
    """Read records only. No archive extraction or execution."""
    if not WHEEL.fullmatch(path.name):
        raise ValueError("Unexpected wheel path")
    with zipfile.ZipFile(path) as z:
        keys = z.namelist()
        locations = [name for name in keys if re.fullmatch(r"[^/]+\.dist-info/METADATA", name)]
        if (len(keys) != len(set(keys)) or len(locations) != 1
                or z.getinfo(locations[0]).file_size > 2_000_000):
            raise ValueError("Invalid wheel metadata")
        meta = BytesParser().parsebytes(z.read(locations[0]))
        name = re.sub("[-_.]+", "-", meta["Name"] or "").lower()
        version = meta["Version"] or ""
        if (not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name)
                or not re.fullmatch(r"[A-Za-z0-9_.+!]+", version)
                or path.name.split("-")[0].lower().replace("_", "-") != name
                or path.name.split("-")[1] != version
                or any("@" in req for req in meta.get_all("Requires-Dist", []))):
            raise ValueError("Unpinned or ambiguous wheel")
        if name == "datacontrol" and source:
            sources = {p.relative_to(source).as_posix(): _file(p) for p in (source / "backend/app").rglob("*.py")}
            members = {p for p in keys if not p.startswith(locations[0].split("/")[0] + "/")}
            if not sources or members != sources.keys() or any(
                    z.getinfo(k).file_size != p.stat().st_size or z.read(k) != p.read_bytes()
                    for k, p in sources.items()):
                raise ValueError("Product wheel and checked-out application differ")
        return {"name": name, "version": version, "sha256": inventory.digest(path),
                "license": (meta["License-Expression"] or meta["License"] or "REVIEW_REQUIRED")[:160]}


def _npm(lock, package=None):
    data = json.loads(lock.read_bytes())
    records = data.get("packages", {})
    if data.get("lockfileVersion") != 3 or "" not in records or len(records) < 2:
        raise ValueError("A complete npm lockfile v3 is required for each frontend")
    if package:
        expected = json.loads(package.read_bytes())
        for key in ("name", "version", "dependencies", "devDependencies", "optionalDependencies"):
            if records[""].get(key) != expected.get(key):
                raise ValueError("Frontend manifest and lock differ")
    for group in ("dependencies", "devDependencies"):
        if any("node_modules/" + name not in records for name in records[""].get(group, {})):
            raise ValueError("Missing direct npm dependency")
    result = []
    for path, record in sorted(records.items()):
        if not path:
            continue
        url = urlsplit(record.get("resolved", ""))
        if (not path.startswith("node_modules/") or not record.get("version") or url.scheme != "https"
                or not url.hostname or url.username is not None or url.query or url.fragment
                or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", record.get("integrity", ""))):
            raise ValueError("npm dependency must have an exact version, integrity and credential-free URL")
        result.append({"path": path, "version": record["version"], "integrity": record["integrity"],
                       "license": record.get("license") or "REVIEW_REQUIRED"})
    return result


def _locks(candidate, source=None):
    wheels = [_wheel(_file(p), source) for p in sorted((candidate / "wheelhouse").iterdir())]
    packages = {record["name"] for record in wheels}
    if len(packages) != len(wheels) or not {"datacontrol", "psycopg", "psycopg-binary"}.issubset(packages):
        raise ValueError("Require exactly one wheel per application and dependency, including PostgreSQL")
    lines = []
    for record in wheels:
        name = record["name"] + ("[postgres]" if record["name"] == "datacontrol" else "")
        lines.append(f'{name}=={record["version"]} --hash=sha256:{record["sha256"]}\n')
    modules = {app: _npm(candidate / f"locks/{app}.json", source / app / "package.json" if source else None)
               for app in SURFACES}
    return {"python": wheels, "npm": modules, "licenseApproval": False}, "".join(lines).encode()


def _mapping(root, commit, target, node):
    if not re.fullmatch(r"24\.\d+\.\d+", node):
        raise ValueError("Use an exact Node 24 build version")
    entries = []
    revisions = []
    for file in inventory.inventory(root):
        name = file["path"]
        if name in {MAP, BOM, PIP_LOCK, "locks/web.json", "locks/admin-web.json"}:
            continue
        if name.startswith("wheelhouse/") and WHEEL.fullmatch(name.removeprefix("wheelhouse/")):
            continue
        if name.startswith(PAYLOAD):
            dest = name.removeprefix(PAYLOAD)
            migration = MIGRATION.fullmatch(dest)
            if migration:
                revisions.append(migration[1])
            elif dest not in STATIC:
                raise ValueError("Unapproved runtime path")
        elif name.startswith("frontend/") and ASSET.fullmatch(name.removeprefix("frontend/")):
            dest = name.removeprefix("frontend/")
        else:
            raise ValueError("Not in the scoped staging payload allowlist")
        entries.append({**file, "destination": dest})
    paths = {row["destination"] for row in entries}
    if len(paths) != len(entries) or not set(STATIC).issubset(paths):
        raise ValueError("Missing or duplicate runtime files")
    expected = list(range(1, int(SCHEMA[-4:]) + 1))
    if SCHEMA not in revisions or sorted(int(x[-4:]) for x in revisions) != expected:
        raise ValueError("Incomplete migration series")
    for app in SURFACES:
        main = f"{app}/dist/index.html"
        if main not in paths:
            raise ValueError("Missing frontend index")
        text = (root / "frontend" / main).read_text(encoding="utf-8")
        assets = re.findall(r"""(?:href|src)=["']/assets/([^"']+)["']""", text)
        if (not any(x.endswith(".js") for x in assets)
                or any(f"{app}/dist/assets/{x}" not in paths for x in assets)):
            raise ValueError("Missing frontend entry assets")
    return {"version": 1, "sourceCommit": commit, "schema": SCHEMA, "target": target,
            "python": platform.python_version(), "node": node, "files": entries}


def _checkout(source, commit):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=source, text=True).strip()
    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain"):
        raise ValueError("A clean, pinned build checkout is required")
    return subprocess.check_output(["node", "--version"], text=True).strip().removeprefix("v")


def _check_wheels(root):
    # Resolve only verified, target-compatible wheels on the build host. Do not
    # invoke package management on a candidate supplied for verification.
    subprocess.run([sys.executable, "-I", "-m", "pip", "--isolated", "install", "--dry-run",
                    "--ignore-installed", "--no-index", "--no-cache-dir", "--only-binary=:all:",
                    "--require-hashes", "--find-links", str(root / "wheelhouse"),
                    "-r", str(root / PIP_LOCK)], check=True, capture_output=True)


def _build_frontends(source, root):
    """Build from tracked inputs and reviewed locks, ignoring any pre-existing dist or local .env."""
    work = root.parent / "build"
    files = subprocess.check_output(["git", "ls-files", "-z", "--", *SURFACES], cwd=source).decode()
    for name in files.rstrip("\0").split("\0"):
        if name not in {f"{app}/package-lock.json" for app in SURFACES}:
            _copy(source / name, work / name)
    for app in SURFACES:
        _copy(root / f"locks/{app}.json", work / app / "package-lock.json")
        for args in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
            subprocess.run(["npm", "--offline", "--ignore-scripts", *args],
                           cwd=work / app, check=True, capture_output=True)
    return work


def assemble(source, inputs, out, *, commit, target):
    source = inventory.safe_root(source)
    inputs = inventory.safe_root(inputs)
    if target != _target() or not re.fullmatch(r"linux-(x86_64|aarch64)-py3\.(13|14)", target):
        raise ValueError("Build on the exact Linux target")
    if out.resolve().is_relative_to(source) or out.resolve().is_relative_to(inputs):
        raise ValueError("Use a separate candidate directory")
    node = _checkout(source, commit)
    with _fresh(out) as root:
        for name in STATIC:
            rel = name.replace("templates/", "deploy/linux/")
            _copy(source / rel, root / PAYLOAD / name)
        for script in sorted((source / "migrations/versions").glob("*.py")):
            _copy(script, root / PAYLOAD / "migrations/versions" / script.name)
        if (inputs / "locks").is_symlink() or (inputs / "wheelhouse").is_symlink():
            raise ValueError("Refusing linked input directory")
        for app in SURFACES:
            _copy(inputs / f"locks/{app}.json", root / f"locks/{app}.json")
        for wheel in sorted((inputs / "wheelhouse").iterdir()):
            _copy(wheel, root / "wheelhouse" / wheel.name)
        bom, lock = _locks(root, source)
        (root / PIP_LOCK).write_bytes(lock)
        _check_wheels(root)
        built = _build_frontends(source, root)
        for app in SURFACES:
            dist = built / app / "dist"
            if dist.is_symlink():
                raise ValueError("Refusing linked build directory")
            for path in sorted(dist.rglob("*")):
                if path.is_symlink() or not path.is_dir():
                    _copy(path, root / "frontend" / path.relative_to(built))
        (root / "evidence").mkdir()
        (root / BOM).write_bytes(_json(bom))
        (root / MAP).write_bytes(_json(_mapping(root, commit, target, node)))
        return inventory.create(root, commit, target)


def _check(root, layout):
    expected = {x["destination"]: x for x in layout["files"]}
    seen = set()
    for path in root.rglob("*"):
        if path.is_dir() and not path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if (rel not in expected or _file(path).stat().st_size != expected[rel]["size"]
                or inventory.digest(path) != expected[rel]["sha256"]):
            raise ValueError("Unexpected or altered installed file")
        seen.add(rel)
    if seen != expected.keys():
        raise ValueError("Installed files missing")


def verify(candidate, destination, *, digest, commit, target, install=False):
    root = inventory.safe_root(candidate)
    if target != _target() or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected platform and source commit required")
    if destination.resolve().is_relative_to(root):
        raise ValueError("Do not install inside the candidate")
    _file(root / inventory.MANIFEST)
    report = inventory.verify(root, digest, expected_commit=commit, expected_target=target)
    # Never trust destinations from a supplied map, even a digest-matching map.
    encoded = (root / MAP).read_bytes()
    layout = _mapping(root, commit, target, json.loads(encoded)["node"])
    if encoded != _json(layout):
        raise ValueError("Invalid installation mapping or runtime version")
    bom, lock = _locks(root)
    if (root / BOM).read_bytes() != _json(bom) or (root / PIP_LOCK).read_bytes() != lock:
        raise ValueError("Component inventory or lock mismatch")
    if install:
        with _fresh(destination) as staging:
            for row in layout["files"]:
                _copy(root / row["path"], staging / row["destination"])
            _check(staging, layout)
    _check(inventory.safe_root(destination), layout)
    return {**report, "payloadVerified": True, "payloadFiles": len(layout["files"]),
            "schema": SCHEMA, "wheelCount": len(bom["python"]), "environmentInstalled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("assemble", "install", "check"):
        command = sub.add_parser(action)
        command.add_argument("candidate", type=Path)
        command.add_argument("--commit", required=True)
        command.add_argument("--target", required=True)
        if action == "assemble":
            command.add_argument("--inputs", type=Path, required=True)
        else:
            command.add_argument("destination", type=Path)
            command.add_argument("--digest", required=True)
    args = parser.parse_args()
    try:
        if args.action == "assemble":
            report = assemble(ROOT, args.inputs, args.candidate, commit=args.commit, target=args.target)
        else:
            report = verify(args.candidate, args.destination, digest=args.digest, commit=args.commit,
                            target=args.target, install=args.action == "install")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError, zipfile.BadZipFile):
        parser.exit(2, "Staging material, dependency inventory or target verification failed.\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
