"""Internal Portal read service identity; no end-user delegation yet."""
from __future__ import annotations

import os
from urllib.parse import urlsplit


def portal_headers(base_url):
    token = os.getenv("DATACONTROL_PORTAL_SERVICE_TOKEN")
    if not token:
        return {}
    url = urlsplit(base_url)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or url.username or url.password or url.query or url.fragment):
        raise ValueError("Internal Portal credential may only be sent to loopback")
    return {"X-DataControl-Service": token}
