"""Exercise the installed dsh skill tool against synthetic, loopback-only peers.

Requires pinned dsh and the built Guard. No credentials, Portal or database.
Run from the checkout with DATACONTROL_ENV=test. Profiles are throwaway.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

from mcp.server.fastmcp import FastMCP
from starlette.responses import StreamingResponse
from starlette.routing import Route
import uvicorn

from dataagent_gateway.resource_limits import child_environment
from dataagent_gateway.runner import _debug_event_summary
from dataagent_gateway.skill_catalog import SKILL_NAMES

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.stub_llm import stream_text, stream_tool, text_of


NAMES = sorted(SKILL_NAMES)
BODIES = [(ROOT / "agent/.dsh/skills" / name / "SKILL.md").read_text(
    encoding="utf-8").split("\n---\n", 1)[-1].strip() for name in NAMES]


async def messages(request):
    body = await request.json()
    tools = body.get("tools", [])
    reply = stream_text("title")
    if tools:
        payload = json.dumps(body["messages"], ensure_ascii=False)
        results = [text_of(block) for msg in body["messages"] for block in msg.get("content", [])
                   if isinstance(block, dict) and block.get("type") == "tool_result"]
        count = len(results)
        if not count and (not any(tool.get("name") == "skill" for tool in tools)
                          or not all(name in payload for name in NAMES)):
            reply = stream_text("Missing skill catalog or tool")
        elif count and (count > len(NAMES) or
                        f'<skill_content name="{NAMES[count - 1]}">' not in results[-1] or
                        BODIES[count - 1] not in results[-1].replace("\r\n", "\n")):
            reply = stream_text("Missing expected skill instructions")
        elif count < len(NAMES):
            reply = stream_tool("skill", {"name": NAMES[count]})
        else:
            reply = stream_text("SKILL_OK")
    return StreamingResponse(reply, media_type="text/event-stream")


def check_profile(name, source, home, url):
    dsh = ROOT / "agent/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js"
    command = ["node", str(dsh), "--profile", name]
    env = child_environment("local-deepseek")
    env.update(DSH_HOME=home, DSH_TELEMETRY_MODE="DISABLED",
               DEEPSEEK_API_KEY="synthetic-skill-probe", DEEPSEEK_BASE_URL=url)
    subprocess.run([*command, "--from-default-profile", "headless", "--dump-config"],
                   cwd=ROOT, env=env, capture_output=True, timeout=90, check=True)
    overlay = (ROOT / "agent/dsh/profile" / source).read_text(encoding="utf-8")
    if overlay.count("http://127.0.0.1:8900/mcp") != 1:
        raise RuntimeError("Unexpected MCP endpoint")
    (Path(home) / "profiles" / name / "cordis.patch.yml").write_text(
        overlay.replace("http://127.0.0.1:8900/mcp", url + "/mcp"), encoding="utf-8")
    run = subprocess.run([*command, "--json"], cwd=ROOT, env=env, capture_output=True,
                         input=b"Synthetic metadata explanation", timeout=90, check=True)
    events = [json.loads(line) for line in run.stdout.splitlines() if line.startswith(b"{")]
    calls = {e["callId"]: _debug_event_summary(e).get("skillName") for e in events
             if e.get("type") == "tool_call" and e.get("tool") == "skill"}
    loaded = {calls[e["callId"]] for e in events
              if e.get("type") == "tool_result" and e.get("callId") in calls
              and e.get("status") in ("completed", "success")}
    returned = any(e.get("type") == "final" and e.get("text") == "SKILL_OK" for e in events)
    if not loaded or loaded != SKILL_NAMES or not returned:
        raise RuntimeError(f"{name} skill checks failed ({len(loaded)} loaded, content verified={returned})")
    print(f"{name}: {len(loaded)} skill tool calls, results and instructions verified (synthetic)")


def main():
    if os.getenv("DATACONTROL_ENV") != "test":
        raise SystemExit("Only available in DATACONTROL_ENV=test")
    with tempfile.TemporaryDirectory(prefix="dc-skill-") as home, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = FastMCP("synthetic", host="127.0.0.1", port=port).streamable_http_app()
        logging.getLogger("mcp").setLevel(logging.WARNING)
        app.routes.insert(0, Route("/v1/messages", messages, methods=["POST"]))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Synthetic server failed to start")
            url = f"http://127.0.0.1:{port}"
            check_profile("dataagent-headless", "headless.patch.yml", home, url)
            check_profile("dataagent-headless-multi", "headless-multi.patch.yml", home, url)
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
