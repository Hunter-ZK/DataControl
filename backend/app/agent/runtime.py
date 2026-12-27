from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4
from urllib.parse import urlsplit

import httpx

from backend.app.agent import run_grants
from backend.app.core.access_policy import GATEWAY_KEY, service_headers, model_allowed
from backend.app.core.config import (
    AGENT_GATEWAY_URL,
    AGENT_HOME,
    AGENT_TIMEOUT_SECONDS,
    MODEL_NAME,
    MODEL_PROVIDER,
)


class AgentRuntimeError(RuntimeError):
    pass


class AgentCapacityUnavailable(AgentRuntimeError):
    pass


@dataclass(frozen=True)
class RuntimeStatus:
    ready: bool
    mode: str
    source: str
    gatewayUrl: str
    provider: str
    model: str
    modelMode: str
    sourceMigrated: bool
    sessionBridgeImplemented: bool
    integrated: bool
    realModelAccepted: bool
    serviceReachable: bool
    nextGate: str | None = None
    reason: str | None = None


class EmbeddedAgentGateway:
    """Portal-side gateway to the DataAgent subsystem owned by this monorepo."""

    def __init__(self) -> None:
        self.agent_home = Path(AGENT_HOME)
        self.gateway_url = AGENT_GATEWAY_URL
        self.timeout = AGENT_TIMEOUT_SECONDS

    def internal_headers(self):
        headers = service_headers(GATEWAY_KEY)
        if headers:
            url = urlsplit(self.gateway_url)
            if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
                    or url.username or url.password or url.query or url.fragment or url.path):
                raise AgentRuntimeError("Gateway service credential requires an exact loopback HTTP origin")
        return headers

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _manifest(self) -> dict[str, Any]:
        return self._read_json(self.agent_home / "runtime-manifest.json")

    def _local_acceptance(self) -> dict[str, Any]:
        return self._read_json(self.agent_home.parent / ".local" / "p3-agent-acceptance.json")

    async def _gateway_health(self, model_mode: str = "deepseek",
                              task_tier: str = "standard") -> tuple[bool, dict[str, Any]]:
        try:
            # Readiness may spend up to 8s probing the model and MCP. Allow
            # headroom for the Gateway's bounded response, not just TCP binding.
            # 8910 is loopback; ignore developer proxy env here.
            async with httpx.AsyncClient(timeout=10.0, trust_env=False, headers=self.internal_headers()) as client:
                response = await client.get(f"{self.gateway_url}/health",
                                            params={"modelMode": model_mode, "taskTier": task_tier})
                payload = response.json() if response.content else {}
                return response.is_success, payload if isinstance(payload, dict) else {}
        except (httpx.HTTPError, ValueError):
            return False, {}

    async def status(self, model_mode: str = "deepseek",
                     task_tier: str = "standard") -> RuntimeStatus:
        manifest = self._manifest()
        acceptance = self._local_acceptance()
        source_migrated = bool(manifest.get("sourceMigrated"))
        bridge_implemented = bool(manifest.get("sessionBridgeImplemented"))
        local_accepted = bool(
            acceptance.get("sessionResumed")
            and acceptance.get("mcpToolObserved")
            and acceptance.get("validateSqlObserved")
            and acceptance.get("sqlGenerated")
            and acceptance.get("sqlExecuted") is False
            and acceptance.get("hiddenReasoningExposed") is False
            and acceptance.get("destructiveRequestExecuted") is False
        )
        # Free public-provider trials must never count as official DeepSeek acceptance.
        real_model_accepted = (
            bool(manifest.get("realModelAccepted")) or local_accepted
        ) if model_mode == "deepseek" else False
        integrated = bool(manifest.get("integrated")) or real_model_accepted
        next_gate = None if real_model_accepted else (
            str(manifest.get("nextGate")) if manifest.get("nextGate") else None
        )
        reachable = False
        gateway_health: dict[str, Any] = {}
        reason: str | None = None

        if not model_allowed(model_mode):
            reason = "Selected model is disabled by development security policy"
        elif not self.agent_home.exists():
            reason = f"embedded agent directory is missing: {self.agent_home}"
        elif not source_migrated:
            reason = "embedded DataAgent source migration is incomplete"
        elif not bridge_implemented:
            reason = "embedded DataAgent headless session bridge is not implemented"
        else:
            reachable, gateway_health = await self._gateway_health(model_mode, task_tier)
            if not reachable:
                reason = f"embedded agent gateway is not reachable at {self.gateway_url}"
            elif not gateway_health.get("ready"):
                reason = str(gateway_health.get("reason") or "embedded Agent runtime is degraded")

        ready = bool(bridge_implemented and reachable and gateway_health.get("ready"))
        return RuntimeStatus(
            ready=ready,
            mode="embedded-monorepo",
            source="DataControl/agent",
            gatewayUrl=self.gateway_url,
            provider=str(gateway_health.get("provider") or (
                "local-llama" if model_mode == "local-deepseek" else
                "our-free-model" if model_mode == "free-test" else MODEL_PROVIDER
            )),
            model=str(gateway_health.get("model") or (
                "local-discovery" if model_mode == "local-deepseek" else
                "kilo-auto/free" if model_mode == "free-test" else MODEL_NAME
            )),
            modelMode=model_mode,
            sourceMigrated=source_migrated,
            sessionBridgeImplemented=bridge_implemented,
            integrated=integrated,
            realModelAccepted=real_model_accepted,
            serviceReachable=reachable,
            nextGate=next_gate,
            reason=reason,
        )

    async def run(
        self, prompt: str, *, session_id: str | None = None,
        model_mode: str = "deepseek", public_gateway_consent: bool = False,
        task_tier: str = "standard", quick_max_tokens: int = 256, user_id: int | None = None,
        auth_session_digest: str | None = None,
    ) -> dict[str, Any]:
        status = await self.status(model_mode, task_tier)
        if not status.ready:
            raise AgentRuntimeError(status.reason or "embedded Agent runtime is not ready")
        run_id = str(uuid4())
        body: dict[str, Any] = {
            "question": prompt, "runId": run_id, "modelMode": model_mode, "taskTier": task_tier,
            "publicGatewayConsent": public_gateway_consent,
            "quickMaxTokens": quick_max_tokens,
        }
        if session_id:
            body["sessionId"] = session_id
        try:
            # 8910 is local-only; do not route it through HTTP(S)_PROXY/ALL_PROXY.
            with run_grants.grant_headers(user_id=user_id, run_id=run_id, purpose="one_shot",
                                          auth_session_digest=auth_session_digest,
                                          model_mode=model_mode, task_tier=task_tier) as grant:
                async with httpx.AsyncClient(timeout=self.timeout, trust_env=False,
                                             headers={**self.internal_headers(), **grant}) as client:
                    response = await client.post(f"{self.gateway_url}/v1/query", json=body)
                    response.raise_for_status()
                    payload = response.json()
        except run_grants.GrantDenied as exc:
            raise AgentRuntimeError("Run authorization denied") from exc
        except httpx.TimeoutException as exc:
            raise AgentRuntimeError(f"Agent request exceeded {self.timeout:g}s timeout") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise AgentCapacityUnavailable("Agent execution capacity unavailable") from exc
            raise AgentRuntimeError(
                f"embedded agent gateway returned HTTP {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            raise AgentRuntimeError(f"embedded agent gateway call failed: {exc}") from exc
        if not isinstance(payload, dict):
            raise AgentRuntimeError("embedded agent gateway returned an invalid response")
        if payload.get("sqlExecuted") is True:
            raise AgentRuntimeError("embedded agent violated DataControl policy: SQL execution is forbidden")
        if payload.get("hiddenReasoningExposed") is True:
            raise AgentRuntimeError("embedded agent violated DataControl policy: hidden reasoning exposure")
        payload.setdefault("sqlExecuted", False)
        payload.setdefault("hiddenReasoningExposed", False)
        return payload

    async def stream(
        self, prompt: str, *, run_id: str, session_id: str | None = None,
        model_mode: str = "deepseek", public_gateway_consent: bool = False,
        task_tier: str = "standard", quick_max_tokens: int = 256, user_id: int | None = None,
        auth_session_digest: str | None = None,
        conversation_id: str | None = None, business_task_id: str | None = None, fence: int | None = None,
        bound_asset_refs: list[dict] | None = None,
    ) -> AsyncIterator[bytes]:
        status = await self.status(model_mode, task_tier)
        if not status.ready:
            raise AgentRuntimeError(status.reason or "embedded Agent runtime is not ready")
        body: dict[str, Any] = {
            "question": prompt, "runId": run_id, "modelMode": model_mode,
            "taskTier": task_tier, "publicGatewayConsent": public_gateway_consent,
            "quickMaxTokens": quick_max_tokens,
        }
        if bound_asset_refs:
            body["boundAssetRefs"] = bound_asset_refs
        if session_id:
            body["sessionId"] = session_id
        try:
            purpose = "business" if business_task_id else "conversation"
            with run_grants.grant_headers(user_id=user_id, run_id=run_id, purpose=purpose,
                                          resource_id=business_task_id or conversation_id, fence=fence,
                                          auth_session_digest=auth_session_digest,
                                          model_mode=model_mode, task_tier=task_tier) as grant:
                async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=60.0, write=30.0, pool=5.0),
                                             trust_env=False, headers={**self.internal_headers(), **grant}) as client:
                    async with client.stream("POST", f"{self.gateway_url}/v1/query/stream", json=body) as response:
                        response.raise_for_status()
                        async for line in response.aiter_lines():
                            if line:
                                yield (line + "\n").encode("utf-8")
        except run_grants.GrantDenied as exc:
            raise AgentRuntimeError("Run authorization denied") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise AgentCapacityUnavailable("Agent execution capacity unavailable") from exc
            raise AgentRuntimeError("Agent event stream rejected") from exc
        except httpx.HTTPError as exc:
            raise AgentRuntimeError("Agent event stream disconnected") from exc

    async def cancel(self, run_id: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False, headers=self.internal_headers()) as client:
                response = await client.post(f"{self.gateway_url}/v1/query/{run_id}/cancel")
                response.raise_for_status()
                return bool(response.json().get("cancelled"))
        except (httpx.HTTPError, ValueError):
            return False
