"""Provision installation-local service credentials for dev launchers.

stdout is consumed by the launcher; do not display or commit this file.
Production uses a different identity architecture and remains blocked.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.core.access_policy import SERVICE_FILE, PORTAL_KEY, GATEWAY_KEY, check_startup


def provision():
    check_startup()
    SERVICE_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not SERVICE_FILE.exists():
        values = {key: secrets.token_urlsafe(48) for key in (PORTAL_KEY, GATEWAY_KEY)}
        try:
            fd = os.open(SERVICE_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(values, handle)
        except FileExistsError:
            pass
    values = json.loads(SERVICE_FILE.read_text(encoding="utf-8"))
    if any(not isinstance(values.get(key), str) or len(values[key]) < 32
           for key in (PORTAL_KEY, GATEWAY_KEY)) or values[PORTAL_KEY] == values[GATEWAY_KEY]:
        raise RuntimeError("Invalid local service credentials")
    if os.name != "nt":
        SERVICE_FILE.chmod(0o600)
        SERVICE_FILE.parent.chmod(0o700)
    return values


if __name__ == "__main__":
    print(json.dumps(provision()))
