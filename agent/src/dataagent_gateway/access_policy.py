"""Local internal-service boundary; no claim of production delegation."""
from __future__ import annotations

import hmac
import os


def environment():
    return os.getenv("DATACONTROL_ENV", "development").strip().lower()


def check_startup():
    if environment() not in {"development", "test"}:
        raise RuntimeError("S0 release gate: Gateway cannot start in staging/production")
    if environment() != "test" and len(os.getenv("DATACONTROL_GATEWAY_SERVICE_TOKEN", "")) < 32:
        raise RuntimeError("Gateway requires a local service credential")


def authorized(token):
    if environment() == "test":
        return True
    expected = os.getenv("DATACONTROL_GATEWAY_SERVICE_TOKEN", "")
    return bool(len(expected) >= 32 and token and hmac.compare_digest(expected.encode(), token.encode()))


def external_models_allowed():
    return environment() == "test" or (environment() == "development" and os.getenv("DATACONTROL_ALLOW_EXTERNAL_TEST") == "1")


def official_deepseek_dev():
    return environment() == "development" and os.getenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV") == "1"


def model_allowed(mode):
    if os.getenv("DATACONTROL_SCOPED_PILOT") == "1":
        return False
    if official_deepseek_dev():
        return mode == "deepseek"
    return mode == "local-deepseek" or (mode in {"deepseek", "free-test"} and external_models_allowed())
