"""One bounded, proxy-free readiness diagnostic for the loopback dev Gateway."""
import json

import httpx


def check():
    try:
        response = httpx.get("http://127.0.0.1:8910/health", timeout=10.0, trust_env=False)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or type(payload.get("ready")) is not bool:
            return {"ready": False, "reason": "Invalid Gateway readiness response"}
        return {"ready": payload["ready"], "reason": payload.get("reason")}
    except (httpx.HTTPError, ValueError) as exc:
        # Do not print arbitrary response bodies, URLs or credentials.
        return {"ready": False, "reason": f"Gateway readiness request failed ({type(exc).__name__})"}


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=True))
