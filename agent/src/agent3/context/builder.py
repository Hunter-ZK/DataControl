"""Request-scoped snapshot adapted from Agent3.0 QueryContextBuilder.

The builder does not retrieve, plan or generate SQL. Canonical serialization
freezes nested evidence. The digest is a content identifier, not approval or
a persisted metadata version.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any


@dataclass(frozen=True, slots=True)
class TaskContext:
    content_json: str
    context_id: str

    def to_dict(self) -> dict[str, Any]:
        return {**json.loads(self.content_json), "contextId": self.context_id}


class ContextBuilder:
    @staticmethod
    def build(payload: dict[str, Any]) -> TaskContext:
        content = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False)
        return TaskContext(content, sha256(content.encode("utf-8")).hexdigest())
