"""Exercise the narrow staging layout with inert synthetic package records."""
import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import native_offline_layout as layout
from scripts import release_manifest


def make_candidate(tmp_path, monkeypatch):
    source, inputs, candidate, destination = [tmp_path / name for name in ("build", "inputs", "candidate", "target")]
    commit, target = "b" * 40, "linux-x86_64-py3.13"
    monkeypatch.setattr(layout, "_target", lambda: target)
    monkeypatch.setattr(layout, "_check_wheels", lambda root: None)
    monkeypatch.setattr(layout, "_build_frontends", lambda source, root: source)
    monkeypatch.setattr(layout, "_checkout", lambda *_: "24.12.0")

    def write(path, data):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    for path in layout.STATIC:
        write(source / path.replace("templates/", "deploy/linux/"), b"approved template")
    for n in range(1, int(layout.SCHEMA[-4:]) + 1):
        revision = layout.SCHEMA if n == int(layout.SCHEMA[-4:]) else f"20261224_{n:04d}"
        write(source / f"migrations/versions/{revision}_change.py", b"# synthetic migration")
    for app in layout.SURFACES:
        write(source / f"{app}/dist/index.html", b'<script src="/assets/entry.js"></script>')
        write(source / f"{app}/dist/assets/entry.js", b"void 0")
        manifest = {"name": app, "version": "1.0.0", "dependencies": {"vue": "3.0.0"}}
        lock = {"lockfileVersion": 3, "packages": {
            "": manifest, "node_modules/vue": {"version": "3.0.0", "resolved": "https://example.invalid/vue.tgz",
                                               "license": "MIT", "integrity": "sha512-" + "a" * 86 + "=="}}}
        write(source / f"{app}/package.json", json.dumps(manifest).encode())
        write(inputs / f"locks/{app}.json", json.dumps(lock).encode())
    write(source / "backend/app/main.py", b"# inert test fixture")
    (inputs / "wheelhouse").mkdir()
    for package in ("datacontrol", "psycopg", "psycopg_binary"):
        with ZipFile(inputs / f"wheelhouse/{package}-1.0-py3-none-any.whl", "w") as z:
            z.writestr(f"{package}-1.0.dist-info/METADATA", f"Name: {package}\nVersion: 1.0\n")
            if package == "datacontrol":
                z.writestr("backend/app/main.py", b"# inert test fixture")
    digest = layout.assemble(source, inputs, candidate, commit=commit, target=target)["manifestSha256"]
    return SimpleNamespace(candidate=candidate, destination=destination, commit=commit, target=target,
                           digest=digest, source=source, inputs=inputs)


def _verify(c, **kwargs):
    return layout.verify(c.candidate, c.destination, **{"digest": c.digest, "commit": c.commit,
                                                        "target": c.target, **kwargs})


def test_restore_reproducible_candidate_empty_dest_and_integrity(tmp_path, monkeypatch):
    c = make_candidate(tmp_path, monkeypatch)
    repeated = layout.assemble(c.source, c.inputs, tmp_path / "repeated", commit=c.commit, target=c.target)
    assert repeated["manifestSha256"] == c.digest
    result = _verify(c, install=True)
    assert result["payloadVerified"] and result["wheelCount"] == 3
    assert not result["productionApproved"] and not result["signatureVerified"]
    assert not result["environmentInstalled"]
    for entry in (*layout.STATIC, "web/dist/index.html", "admin-web/dist/index.html"):
        assert (c.destination / entry).is_file()
    assert _verify(c) == result
    assert not (c.destination / "backend").exists()
    with pytest.raises(ValueError, match="new destination"):
        _verify(c, install=True)
    (c.destination / "alembic.ini").write_bytes(b"different")
    with pytest.raises(ValueError, match="altered"):
        _verify(c)
    (c.destination / "alembic.ini").unlink()
    with pytest.raises(ValueError, match="missing"):
        _verify(c)


def test_restore_wrong_commit_platform_extra_files_and_forged_mapping(tmp_path, monkeypatch):
    c = make_candidate(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="platform"):
        _verify(c, install=True, target="linux-aarch64-py3.13")
    with pytest.raises(ValueError, match="commit"):
        _verify(c, install=True, commit="c" * 40)
    file = c.candidate / layout.MAP
    mapping = json.loads(file.read_bytes())
    mapping["files"][0]["destination"] = "../outside"
    file.write_bytes(layout._json(mapping))
    with pytest.raises(ValueError, match="differ"):
        _verify(c, install=True)
    # A changed manifest with an internally consistent digest must not be
    # allowed to write arbitrary paths either.
    (c.candidate / release_manifest.MANIFEST).unlink()
    c.digest = release_manifest.create(c.candidate, c.commit, c.target)["manifestSha256"]
    with pytest.raises(ValueError, match="mapping"):
        _verify(c, install=True)
    assert not c.destination.exists() and not (tmp_path / "outside").exists()


def test_missing_migrations_stale_wheel_missing_lock_and_nonpayload_refused(tmp_path, monkeypatch):
    c = make_candidate(tmp_path, monkeypatch)
    dest = tmp_path / "again"
    for relative, changed, message in (
        ("backend/app/main.py", b"other", "wheel"),
        ("migrations/versions/20261224_0023_change.py", None, "migration"),
        ("web/dist/assets/entry.js", None, "assets"),
        ("web/dist/unlisted.txt", b"extra", "allowlist"),
        ("admin-web/package.json", b"{}", "lock"),
    ):
        target = c.source / relative
        original = target.read_bytes() if target.exists() else None
        if changed is None:
            target.unlink()
        else:
            target.write_bytes(changed)
        with pytest.raises(ValueError, match=message):
            layout.assemble(c.source, c.inputs, dest, commit=c.commit, target=c.target)
        assert not dest.exists()
        if original is None:
            target.unlink()
        else:
            target.write_bytes(original)
    (c.inputs / "locks/web.json").write_text('{"lockfileVersion":3,"packages":{}}')
    with pytest.raises(ValueError, match="lockfile"):
        layout.assemble(c.source, c.inputs, dest, commit=c.commit, target=c.target)
    assert not dest.exists()


def test_partial_restore_is_not_promoted(tmp_path, monkeypatch):
    c = make_candidate(tmp_path, monkeypatch)
    copy = layout._copy

    def interrupted(source, dest):
        copy(source, dest)
        if source.name == "alembic.ini":
            raise OSError("interrupted")

    monkeypatch.setattr(layout, "_copy", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        _verify(c, install=True)
    assert not c.destination.exists()
