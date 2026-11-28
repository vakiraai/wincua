"""Adapter so provider prompts understand MCP observe JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class _El:
    element_id: str
    role: str
    name: str
    auto_id: str = ""


@dataclass
class McpObservation:
    app: dict[str, Any] = field(default_factory=dict)
    uia: list[_El] = field(default_factory=list)
    errors: list[Any] = field(default_factory=list)
    raw_json: dict[str, Any] | None = None


def observation_from_mcp_text(text: str) -> McpObservation:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return McpObservation(app={"note": text[:500]})
    if not isinstance(data, dict):
        return McpObservation(app={"note": str(data)[:500]})
    app: dict[str, Any] = {}
    if data.get("target"):
        app["target"] = data["target"]
    if data.get("app"):
        app.update(data["app"] if isinstance(data["app"], dict) else {"app": data["app"]})
    if data.get("process"):
        app["process"] = data["process"]
    elements = data.get("elements") or []
    uia: list[_El] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        eid = str(el.get("id") or "")
        uia.append(
            _El(
                element_id=eid,
                role=str(el.get("role") or ""),
                name=str(el.get("name") or ""),
                auto_id=eid[5:] if eid.startswith("auto:") else "",
            )
        )
    errs = data.get("errors") or []

    class _Err:
        def __init__(self, d: dict):
            self.code = d.get("code", "?")
            self.message = d.get("message", "")

    return McpObservation(app=app, uia=uia, errors=[_Err(e) if isinstance(e, dict) else e for e in errs], raw_json=data)