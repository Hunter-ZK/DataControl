from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shutil

import pytest

from dataagent_gateway.runner import HeadlessHarnessRunner, _debug_event_summary
from dataagent_gateway.skill_catalog import SKILL_NAMES, skill_files_valid


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bundle(tmp_path):
    target = tmp_path / "受控目录 with spaces"
    shutil.copytree(ROOT / ".dsh" / "skills", target / ".dsh" / "skills")
    return target


def test_catalog_is_exact_and_profile_inventory_does_not_claim_usage():
    assert len(SKILL_NAMES) == 14
    assert skill_files_valid(ROOT)
    files = HeadlessHarnessRunner(model_mode="deepseek").debug_config()["files"]
    skills = [item for item in files if item["kind"] == "skill"]
    assert {item["path"] for item in skills} == {f"agent/.dsh/skills/{n}/SKILL.md" for n in SKILL_NAMES}
    assert all(item["exists"] and not item["activeForRequest"] for item in skills)
    for item in files:
        if item["kind"] == "active-runtime":
            assert item["path"].startswith("DSH_HOME/profiles/")
            assert item["id"] == item["label"] + ":" + item["path"]


@pytest.mark.parametrize("invalid", [
    "# answer-format\nOld-style document without header",
    "---\nname: answer-format\n---\nbody",
    "---\nname: answer-format\ndescription:   \n---\nbody",
    "---\nname: answer-format\ndescription: [\n---\nbody",
    "---\nname: asset-discovery\ndescription: duplicate name\n---\nbody",
    "---\nname: answer-format\nname: asset-discovery\ndescription: title\n---\nbody",
    "---\nname: answer-format\ndescription: title\n---\n  ",
])
def test_malformed_skills_are_not_ready(bundle, invalid):
    path = bundle / ".dsh" / "skills" / "answer-format" / "SKILL.md"
    path.write_text(invalid, encoding="utf-8")
    assert not skill_files_valid(bundle)


def test_windows_newlines_and_unexpected_flat_skills(bundle):
    root = bundle / ".dsh" / "skills"
    path = root / "answer-format" / "SKILL.md"
    path.write_bytes(path.read_text(encoding="utf-8").replace("\n", "\r\n").encode())
    assert skill_files_valid(bundle)
    (root / "other.md").write_bytes(path.read_bytes())
    assert not skill_files_valid(bundle)


def test_missing_skill_degrades_healthy_profile_without_disclosing_paths(bundle, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy")
    monkeypatch.setenv("DSH_HOME", str(bundle / "home"))
    runner = HeadlessHarnessRunner(model_mode="deepseek")

    async def reachable():
        return True

    monkeypatch.setattr(runner, "_mcp_reachable", reachable)
    runner.dsh_bin = runner.dsh_js_entry = bundle / "entry"
    runner.dsh_bin.touch()
    runner.agent_root = bundle
    runner.profile_dir.mkdir(parents=True)
    (runner.profile_dir / "package.json").write_text("{}", encoding="utf-8")
    shutil.copytree(ROOT / "dsh" / "profile", bundle / "dsh" / "profile")
    shutil.copyfile(bundle / "dsh" / "profile" / "headless.patch.yml", runner.profile_dir / "cordis.patch.yml")
    assert asyncio.run(runner.health())["ready"]
    (bundle / ".dsh" / "skills" / "asset-explain" / "SKILL.md").unlink()
    status = asyncio.run(runner.health())
    assert not status["ready"] and not status["skillFilesValid"]
    assert status["profileReady"] and "skill files" in status["reason"]
    assert str(bundle) not in json.dumps(status, ensure_ascii=False)


def test_only_known_skill_names_appear_in_debug_metadata():
    event = {"type": "tool_call", "tool": "skill", "callId": "allowed",
             "input": {"name": "sql-analysis", "private": "secret"}}
    summary = _debug_event_summary(event)
    assert summary["skillName"] == "sql-analysis" and summary["callId"] == "allowed"
    assert "secret" not in json.dumps(summary)
    for bad in ("secret", ["sql-analysis"]):
        event["input"]["name"] = bad
        assert "skillName" not in _debug_event_summary(event)
