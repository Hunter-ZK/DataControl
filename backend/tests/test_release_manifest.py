import pytest

from scripts.release_manifest import create, verify

COMMIT = "a" * 40
TARGET = "linux-x86_64-py3.14"


def test_candidate_manifest_rejects_tampered_extra_and_wrong_target(tmp_path):
    wheels = tmp_path / "wheelhouse"
    wheels.mkdir()
    artifact = wheels / "sample.whl"
    artifact.write_bytes(b"synthetic artifact")
    report = create(tmp_path, COMMIT, TARGET)
    assert verify(tmp_path, report["manifestSha256"], expected_commit=COMMIT,
                  expected_target=TARGET)["integrityVerified"]
    with pytest.raises(ValueError, match="platform"):
        verify(tmp_path, report["manifestSha256"], expected_target="linux-aarch64-py3.14")
    with pytest.raises(ValueError, match="digest"):
        verify(tmp_path, "0" * 64)
    artifact.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differ"):
        verify(tmp_path, report["manifestSha256"])
    artifact.write_bytes(b"synthetic artifact")
    (wheels / "extra.whl").write_bytes(b"extra")
    with pytest.raises(ValueError, match="differ"):
        verify(tmp_path, report["manifestSha256"])


def test_candidate_manifest_rejects_sensitive_paths(tmp_path):
    folder = tmp_path / "evidence"
    folder.mkdir()
    (folder / "metadata.db").write_bytes(b"not an artifact")
    with pytest.raises(ValueError, match="sensitive"):
        create(tmp_path, COMMIT, TARGET)
