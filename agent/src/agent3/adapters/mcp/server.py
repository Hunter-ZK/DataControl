from __future__ import annotations

import os
import json
from pathlib import Path

from agent3.adapters.mcp.authz import static_authz_provider
from agent3.adapters.mcp.tools import MCPToolAdapter
from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_datacontrol_core, build_demo_core


def build_poc_server():
    """Static identity is only retained in explicit synthetic test mode."""
    if os.getenv("DATACONTROL_ENV", "development").strip().lower() not in {"development", "test"}:
        raise RuntimeError("S0 release gate: static MCP identity forbidden in staging/production")
    if os.getenv("AGENT3_MCP_POC_MODE") != "1":
        raise RuntimeError(
            "Static MCP identity is PoC-only. Set AGENT3_MCP_POC_MODE=1 for local P3 verification."
        )
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("Install datacontrol-agent[mcp] to run the MCP transport") from exc

    test_mode = os.getenv("DATACONTROL_ENV", "development").strip().lower() == "test"
    core = build_demo_core() if os.getenv("AGENT3_DEMO_MODE") == "1" else build_datacontrol_core()
    if test_mode:
        provider = static_authz_provider(AuthzContext(principal="synthetic-test", roles=("poc",), purpose="test"))
    else:
        from agent3.adapters.mcp.request_auth import request_authz
        provider = request_authz
    adapter = MCPToolAdapter(core, provider)
    # Stateless mode ensures the SDK creates tool handling in the current HTTP
    # request context; never reuse identity from another MCP session.
    mcp = FastMCP("agent3", host="127.0.0.1", port=8900,
                  stateless_http=not test_mode, json_response=not test_mode)
    catalog = json.loads(
        (Path(__file__).resolve().parents[4] / "tool-catalog.json").read_text(encoding="utf-8")
    )
    for tool_name in catalog["tools"]:
        if not test_mode and tool_name == "submit_ddl":
            continue
        mcp.tool()(getattr(adapter, tool_name))
    return mcp


def main() -> None:
    server = build_poc_server()
    if os.getenv("DATACONTROL_ENV", "development").strip().lower() == "test":
        server.run(transport="streamable-http")
        return
    import uvicorn
    from agent3.adapters.mcp.request_auth import RunGrantMiddleware
    uvicorn.run(RunGrantMiddleware(server.streamable_http_app()), host="127.0.0.1", port=8900,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
