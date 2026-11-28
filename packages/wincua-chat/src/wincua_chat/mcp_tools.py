"""Convert MCP tool schemas and parse model JSON with dynamic tool names."""

from __future__ import annotations

import json
from typing import Any

from wincua_providers.tools import (
    _BATCH_KEYS,
    _NEST_KEYS,
    _TOOL_KEYS,
    _core,
    _decode_all,
    _repaired,
    parse_arguments,
    to_plan_step,
)

from wincua_chat.prompting import CHAT_VIRTUAL_TOOLS


def mcp_list_to_specs(tools: list[Any]) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for t in tools:
        schema = getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
        specs.append(
            {
                "name": t.name,
                "description": (t.description or "").strip() or f"MCP tool {t.name}",
                "parameters": schema,
            }
        )
    return specs + list(CHAT_VIRTUAL_TOOLS)


def allowed_tool_names(specs: list[dict[str, Any]]) -> frozenset[str]:
    return frozenset(s["name"] for s in specs)


def _call_name(item: dict[str, Any], allowed: frozenset[str]) -> str | None:
    fn = item.get("function")
    if isinstance(fn, dict):
        name = fn.get("name")
        if isinstance(name, str) and name in allowed:
            return name
    for key in _TOOL_KEYS:
        val = item.get(key)
        if isinstance(val, str) and val in allowed:
            return val
    val = item.get("name")
    if isinstance(val, str) and val in allowed:
        return val
    return None


def parse_json_tool_calls_for(text: str, allowed: frozenset[str]) -> list[tuple[str, dict[str, Any]]]:
    if not text or not text.strip():
        return []
    calls: list[tuple[str, dict[str, Any]]] = []
    for value in _decode_all(text):
        calls.extend(_calls_from_value_for(value, allowed))
    if calls:
        return calls
    repaired = _repaired(text)
    if repaired is not None:
        return _calls_from_value_for(repaired, allowed)
    core = _core(text)
    if core:
        try:
            return _calls_from_value_for(json.loads(core), allowed)
        except json.JSONDecodeError:
            pass
    return []


def _calls_from_value_for(data: Any, allowed: frozenset[str]) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(data, dict) and _call_name(data, allowed) is None:
        batch = next((data[k] for k in _BATCH_KEYS if isinstance(data.get(k), list)), None)
        if batch is not None:
            data = batch
    items = data if isinstance(data, list) else [data]
    calls: list[tuple[str, dict[str, Any]]] = []
    for item in items:
        if isinstance(item, list):
            calls.extend(_calls_from_value_for(item, allowed))
            continue
        if not isinstance(item, dict):
            continue
        name = _call_name(item, allowed)
        if name is None:
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else None
        if fn is not None:
            args: Any = fn.get("arguments")
        else:
            args = next((item[k] for k in _NEST_KEYS if k in item), {})
            rest = {k: v for k, v in item.items() if k not in _NEST_KEYS and k not in ("function", "name", "tool")}
            if isinstance(args, dict):
                args = {**args, **rest}
            elif rest:
                args = rest
        calls.append((name, parse_arguments(args)))
    return calls


def plan_steps_from_text(text: str, allowed: frozenset[str]) -> list:
    return [to_plan_step(name, args) for name, args in parse_json_tool_calls_for(text, allowed)]