"""Fast local checks before each run. Setup also tests the pinned dsh provider."""
from __future__ import annotations

import json
from pathlib import Path
import re

import yaml


def _catalog() -> frozenset[str]:
    try:
        names = json.loads((Path(__file__).resolve().parents[2] / "skill-catalog.json")
                           .read_text(encoding="utf-8"))["skills"]
        if (isinstance(names, list) and names and
                all(isinstance(n, str) and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", n)
                    for n in names) and len(set(names)) == len(names)):
            return frozenset(names)
    except (KeyError, ValueError, OSError, TypeError):
        pass
    return frozenset()


SKILL_NAMES = _catalog()


def skill_files_valid(agent_root: Path) -> bool:
    """Verify the closed bundle layout and DataControl's two-field YAML header.

    No file count, debug snapshot or YAML parse proves a model invocation.
    A flat .md file is also discoverable by dsh, so reject unlisted entries.
    """
    try:
        base = agent_root.resolve(strict=True)
        directory = base / ".dsh" / "skills"
        if not SKILL_NAMES or directory.resolve(strict=True) != directory:
            return False
        if {path.name for path in directory.iterdir()} != SKILL_NAMES:
            return False
        for name in SKILL_NAMES:
            path = directory / name / "SKILL.md"
            if path.resolve(strict=True) != path or not path.is_file():
                return False
            with path.open(encoding="utf-8") as stream:
                if stream.readline() != "---\n":
                    return False
                name_line, description = stream.readline(), stream.readline()
                if (name_line != f"name: {name}\n" or not description.startswith("description: ")
                        or stream.readline() != "---\n" or not stream.read().strip()):
                    return False
                meta = yaml.safe_load(name_line + description)
                value = meta["description"]
                if not isinstance(value, str) or not value.strip():
                    return False
        return True
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return False
