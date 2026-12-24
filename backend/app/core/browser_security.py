"""Separate loopback and scoped HTTPS staging policies."""
from urllib.parse import urlsplit

from backend.app.core import access_policy

COOKIE = "dc_session"
ADMIN_COOKIE = "dc_admin_session"
ADMIN_PATH = "/api/v1/admin"


def is_admin_path(path):
    return path == ADMIN_PATH or path.startswith(ADMIN_PATH + "/") or path == "/api/v1/activity/audit"


def cookie_name(path):
    return ADMIN_COOKIE if is_admin_path(path) else COOKIE

CLIENT_HEADER = "X-DataControl-Client"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
LOCAL_PORTS = {8000, 5173, 5174}


def trusted_origin(request):
    origin = request.headers.get("origin")
    if not origin:
        return False
    if access_policy.ENV == "staging":
        from backend.app.core import portal_runtime
        admin = is_admin_path(request.url.path)
        return origin == portal_runtime.origin(admin) and portal_runtime.allow_request(request, admin)
    try:
        url = urlsplit(origin)
        return (url.scheme in {"http", "https"} and url.hostname in {"127.0.0.1", "localhost", "::1"}
                and url.port in ({5174} if is_admin_path(request.url.path) else LOCAL_PORTS - {5174})
                and not url.username and not url.password
                and not url.path and not url.query and not url.fragment
                and origin == f"{request.url.scheme}://{request.headers.get('host', '')}")
    except ValueError:
        return False


def browser_write_allowed(request):
    return (request.headers.get(CLIENT_HEADER) == "browser" and trusted_origin(request))
