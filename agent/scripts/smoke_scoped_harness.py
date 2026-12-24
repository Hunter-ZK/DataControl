"""Pinned dsh + Guard + FastMCP integration. No model credentials or Internet."""
import logging
from pathlib import Path
import sys

from starlette.responses import StreamingResponse

from dataagent_gateway.scoped import CATALOG, run

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.stub_llm import stream_text, stream_tool, text_of


def exercise(tool):
    name = tool.replace("_", "-")
    marker = "verified-" + tool
    count = 0

    def current():
        nonlocal count
        count += 1
        return {"tool": tool, "state": "ready", "evidence": [marker]}

    async def messages(request):
        body = await request.json()
        tools = {t["name"] for t in body.get("tools", [])}
        blocks = [text_of(block) for msg in body["messages"] for block in msg.get("content", [])
                  if isinstance(block, dict) and block.get("type") == "tool_result"]
        reply = stream_text("stop")
        if tools:
            if not blocks and "skill" in tools:
                reply = stream_tool("skill", {"name": name})
            elif len(blocks) == 1 and f'<skill_content name="{name}">' in blocks[0] and tool in blocks[0]:
                actual = next(t for t in tools if t.endswith("__" + tool))
                reply = stream_tool(actual, {})
            elif len(blocks) == 2 and marker in blocks[-1]:
                reply = stream_text("evidence")
        return StreamingResponse(reply, media_type="text/event-stream")

    selected = run(tool, current, test_messages=messages)
    if selected != "evidence" or count != 1:
        raise RuntimeError("Tool was not invoked exactly once")
    print("Verified", tool, flush=True)


if __name__ == "__main__":
    logging.getLogger("mcp").setLevel(logging.WARNING)
    for entry in sorted(CATALOG):
        exercise(entry)
