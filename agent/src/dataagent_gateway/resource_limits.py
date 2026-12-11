"""Local Harness resource boundary. OS containment is still an S2 release blocker."""
from __future__ import annotations

import os

# Do not inherit API/signing/service tokens, database URLs, Node injection
# options, arbitrary cloud credentials or proxy configuration in local mode.
_OS_KEYS = frozenset({
    "PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT",
    "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TZ", "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
})
_EXTERNAL_KEYS = frozenset({
    "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "HTTP_PROXY", "HTTPS_PROXY",
    "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
})


def child_environment(mode, *, environ=None):
    source = os.environ if environ is None else environ
    allowed = _OS_KEYS | (_EXTERNAL_KEYS if mode != "local-deepseek" else frozenset())
    env = {k: v for k, v in source.items() if k.upper() in allowed}
    if mode == "deepseek" and source.get("DATACONTROL_OFFICIAL_DEEPSEEK_DEV") == "1":
        env = {k: v for k, v in env.items() if k.upper() != "DEEPSEEK_BASE_URL"}
    if mode == "local-deepseek":
        env["DATACONTROL_LOCAL_MODEL_API_KEY"] = "local-no-key-required"
    return env


MAX_TRACE_BYTES = 8 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
MAX_ACTIVITY_EVENTS = 512


class OutputLimitExceeded(RuntimeError):
    pass


async def bounded_read(stream, limit):
    chunks = []
    size = 0
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > limit:
            raise OutputLimitExceeded("Harness output exceeded resource budget")
        chunks.append(chunk)
