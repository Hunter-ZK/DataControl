from __future__ import annotations

import os
import json
from pathlib import Path

from agent3.adapters.mcp.authz import static_authz_provider
from agent3.adapters.mcp.tools import MCPToolAdapter
from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_datacontrol_core, build_demo_core


def build_poc_server():
    """Build the local P3 MCP server. Static identity is development-only."""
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

    core = build_demo_core() if os.getenv("AGENT3_DEMO_MODE") == "1" else build_datacontrol_core()
    adapter = MCPToolAdapter(
        core,
        static_authz_provider(
            AuthzContext(
                principal="datacontrol-local",
                roles=("poc",),
                purpose="p3-local",
            )
        ),
    )
    mcp = FastMCP("agent3", host="127.0.0.1", port=8900)
    catalog = json.loads(
        (Path(__file__).resolve().parents[4] / "tool-catalog.json").read_text(encoding="utf-8")
    )
    for tool_name in catalog["tools"]:
        mcp.tool()(getattr(adapter, tool_name))
    return mcp


def main() -> None:
    build_poc_server().run(transport="streamable-http")


if __name__ == "__main__":
    main()
