from __future__ import annotations

import json

from backend.app.agent.history import _sanitize_debug


def test_debug_event_sanitizer_drops_prompt_sql_and_tool_payloads_recursively():
    payload = {
        "requestId": "abc123",
        "modelMode": "deepseek",
        "questionSentToHarness": "private user question",
        "effectiveConfigSnapshot": {
            "profile": "dataagent-headless",
            "files": [{"label": "Skill", "content": "private skill content", "sha256": "abc"}],
        },
        "event": {
            "type": "tool_call", "callId": "call-1", "tool": "resolve_metric",
            "input": {"query": "private query", "sql": "SELECT secret"},
        },
        "tool_result": {"status": "completed", "result": {"answer": "private result"}},
        "final": {"text": "private final answer"},
    }
    clean = _sanitize_debug(payload)
    serialized = json.dumps(clean)
    for private_value in (
        "private user question", "private skill content", "private query",
        "SELECT secret", "private result", "private final answer",
    ):
        assert private_value not in serialized
    assert clean["requestId"] == "abc123"
    assert clean["event"]["tool"] == "resolve_metric"
    assert "input" not in clean["event"]
