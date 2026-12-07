from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def import_security(*, environment: str | None, secret: str | None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("DATACONTROL_ENV", None)
    env.pop("DATACONTROL_AUTH_SECRET", None)
    if environment is not None:
        env["DATACONTROL_ENV"] = environment
    if secret is not None:
        env["DATACONTROL_AUTH_SECRET"] = secret
    return subprocess.run(
        [sys.executable, "-c", "from backend.app.core.security import AUTH_SECRET; assert AUTH_SECRET"],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )


def test_development_keeps_local_default_secret():
    result = import_security(environment="development", secret=None)
    assert result.returncode == 0, result.stderr


def test_production_requires_explicit_secret():
    result = import_security(environment="production", secret=None)
    assert result.returncode != 0
    assert "DATACONTROL_AUTH_SECRET is required" in result.stderr


def test_production_rejects_short_or_known_development_secret():
    for secret in ("short-secret", "datacontrol-dev-secret-change-me"):
        result = import_security(environment="production", secret=secret)
        assert result.returncode != 0
        assert "at least 32 UTF-8 bytes" in result.stderr


def test_production_accepts_a_unique_32_byte_secret():
    result = import_security(environment="production", secret=secrets.token_urlsafe(48))
    assert result.returncode == 0, result.stderr


def test_unknown_environment_fails_closed():
    result = import_security(environment="prod-ish", secret="A" * 48)
    assert result.returncode != 0
    assert "DATACONTROL_ENV must be one of" in result.stderr
