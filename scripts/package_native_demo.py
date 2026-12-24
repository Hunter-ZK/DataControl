"""Build the native review distribution from fresh web/dist and admin-web/dist builds."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "DataControl-Native"
ENTRY = ("Start-Mac.command", "Refresh-Mac.command", "Start-Windows.cmd", "Refresh-Windows.cmd")
SOURCES = ("demo-requirements.lock", "alembic.ini", "scripts/native_demo.py", "scripts/native_demo.html",
           "scripts/demo_runtime.py", "scripts/native_operations.py")


def notices():
    """Collect licenses for the two bundled frontends, excluding build-only modules."""
    found = {}

    def visit(modules, name):
        directory = modules / name
        if not (directory / "package.json").is_file():
            return
        manifest = json.loads((directory / "package.json").read_text("utf-8"))
        key = (name, manifest["version"])
        if key in found:
            return
        licenses = [p for p in directory.iterdir() if p.is_file()
                    and p.name.lower().split(".")[0] in ("license", "licence", "notice", "copying")]
        found[key] = "\n".join(p.read_text("utf-8", errors="replace") for p in sorted(licenses))
        if not licenses:
            found[key] = str(manifest.get("license", "See project license"))
        for dep in manifest.get("dependencies", {}):
            for base in [directory, *directory.parents]:
                if not base.is_relative_to(ROOT):
                    break
                if (base / "node_modules" / dep / "package.json").is_file():
                    visit(base / "node_modules", dep)
                    break

    for project in ("web", "admin-web"):
        folder = ROOT / project
        manifest = json.loads((folder / "package.json").read_text("utf-8"))
        for dep in manifest["dependencies"]:
            if not (folder / "node_modules" / dep / "package.json").is_file():
                raise RuntimeError(f"Build {project} first")
            visit(folder / "node_modules", dep)
    return "\n\n".join(f"{name} {version}\n{value}" for (name, version), value in sorted(found.items()))


def package(output):
    sums = []

    def put(name, data):
        attr = zipfile.ZipInfo(f"{NAME}/{name}")
        attr.create_system = 3
        attr.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
        attr.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(attr, data, compresslevel=9)
        sums.append(f"{sha256(data).hexdigest()}  {name}")

    def add(name):
        source = ROOT / name
        if not source.resolve().is_relative_to(ROOT) or source.is_symlink():
            raise RuntimeError("Invalid source in package")
        data = source.read_bytes().replace(b"\r\n", b"\n")
        if name.endswith(".cmd"):
            data = data.replace(b"\n", b"\r\n")
        put(name if name in ENTRY else "application/" + name, data)

    with zipfile.ZipFile(output, "x") as archive:
        for name in ENTRY + SOURCES:
            add(name)
        for tree in ("backend/app", "migrations"):
            for path in sorted((ROOT / tree).rglob("*.py")):
                add(path.relative_to(ROOT).as_posix())
        for tree in ("web/dist", "admin-web/dist"):
            add(f"{tree}/index.html")
            for path in sorted((ROOT / tree / "assets").iterdir()):
                if path.suffix not in {".js", ".css"}:
                    raise RuntimeError(f"Unexpected frontend build asset: {path.name}")
                add(path.relative_to(ROOT).as_posix())
        put("先读我.txt", b"\xef\xbb\xbf" + (ROOT / "docs/v2/native-desktop.md").read_bytes())
        put("复验清单.md", (ROOT / "docs/v2/native-recovery.md").read_bytes().replace(b"\r\n", b"\n"))
        put("application/THIRD-PARTY.txt", notices().encode("utf-8"))
        put("application/SHA256SUMS", ("\n".join(sums) + "\n").encode("utf-8"))
    print(output.name, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
