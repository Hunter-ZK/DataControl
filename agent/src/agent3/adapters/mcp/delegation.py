"""Trusted host verifies a run capability via the Portal service endpoint."""
from __future__ import annotations

import os
import httpx

from agent3.metadata.service_auth import portal_headers
from agent3.contracts.authz import AuthzContext, require_standard_context


class DelegationDenied(PermissionError):
    pass


class ExecutionCapacityUnavailable(DelegationDenied):
    pass


async def inspect_run(token, *, action="check", body=None):
    if action not in {"check", "activate", "heartbeat"}:
        raise DelegationDenied("Invalid grant action")
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise DelegationDenied("Missing run capability")
    base = os.getenv("DATACONTROL_PORTAL_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
    headers = portal_headers(base)
    if not headers:
        raise DelegationDenied("Portal service identity not configured")
    try:
        async with httpx.AsyncClient(timeout=5.0, trust_env=False, follow_redirects=False,
                                     headers={**headers, "X-DataControl-Run": token}) as client:
            response = await client.post(base + "/internal/run-grants/" + action, json=body)
            if response.status_code == 429:
                raise ExecutionCapacityUnavailable("Agent execution capacity unavailable")
            response.raise_for_status()
            identity = response.json()["data"]
        if (not isinstance(identity, dict) or not str(identity.get("principal", "")).startswith("user:")
                or not identity.get("runId") or identity.get("purpose") not in {"one_shot", "conversation", "business"}):
            raise DelegationDenied("Invalid run identity")
        # Reject scoped identities before reducing the host response to a
        # general-purpose MCP reader. Never strip a scope and reuse the token.
        try:
            require_standard_context(AuthzContext(identity["principal"], attributes=identity))
        except PermissionError:
            raise DelegationDenied("Invalid run identity") from None
        return identity
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise DelegationDenied("Run capability denied") from exc


def authz_from_identity(identity):
    # Tool authorization is deliberately less privileged than the human role.
    return AuthzContext(principal=identity["principal"], roles=("metadata_reader",),
                        session_id=identity["runId"], purpose=identity["purpose"],
                        attributes={"knowledgeRevision": str(identity.get("knowledgeRevision", ""))})
