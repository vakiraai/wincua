"""Keep a persistent MCP client session (stdio child or HTTP)."""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@dataclass
class McpSessionHandle:
    session: ClientSession
    server_name: str
    tool_names: list[str]


def mcp_tool_result_text(result: Any) -> str:
    parts: list[str] = []
    for block in result.content or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
            continue
        if getattr(block, "type", None) == "text" and isinstance(block, dict):
            parts.append(block.get("text", ""))
    return "\n".join(parts).strip() or "(empty tool result)"


def _payload_ok(text: str) -> bool:
    """wincua MCP tools encode success in JSON ``ok``; MCP transport may still be isError=False."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return True
    if isinstance(data, dict) and "ok" in data:
        return bool(data["ok"])
    return True


async def call_mcp_tool(session: ClientSession, name: str, args: dict[str, Any]) -> tuple[bool, str]:
    try:
        result = await session.call_tool(name, args)
    except Exception as exc:
        return False, json.dumps({"ok": False, "error": {"code": "mcp_error", "message": str(exc)}})
    text = mcp_tool_result_text(result)
    if getattr(result, "isError", False):
        return False, text
    return _payload_ok(text), text


def default_stdio_params(config: str | None, *, backend: str, allow: list[str]) -> StdioServerParameters:
    args = ["-m", "wincua_mcp", "--backend", backend]
    if config:
        args.extend(["--config", config])
    for entry in allow:
        args.extend(["--allow", entry])
    env = {**os.environ}
    if config is None:
        env.setdefault("WINCUA_CONFIG", "")
    return StdioServerParameters(
        command=sys.executable,
        args=args,
        env=env,
        cwd=None,
    )


@asynccontextmanager
async def open_mcp_stdio(
    *,
    config: str | None,
    backend: str = "mock",
    allow: list[str] | None = None,
) -> AsyncIterator[McpSessionHandle]:
    params = default_stdio_params(config, backend=backend, allow=allow or ["calc.exe"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            tools = (await session.list_tools()).tools
            yield McpSessionHandle(
                session=session,
                server_name=init.serverInfo.name if init.serverInfo else "wincua",
                tool_names=[t.name for t in tools],
            )