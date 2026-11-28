"""Chat turn → MCP tool loop."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from mcp import ClientSession
from wincua_providers.base import PlanStep

from wincua_chat.mcp_session import call_mcp_tool
from wincua_chat.observation import McpObservation, observation_from_mcp_text
from wincua_chat.provider import McpChatProvider


@dataclass
class ChatMessage:
    role: str  # user | assistant | tool | system
    content: str
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatRunResult:
    ok: bool
    messages: list[ChatMessage]
    task_message: str | None = None
    steps: int = 0
    error: str | None = None


MCP_TOOL_NAMES = frozenset({"list_windows", "launch", "observe", "act", "ask_human"})


class McpChatRunner:
    def __init__(
        self,
        *,
        provider: McpChatProvider,
        mcp: ClientSession,
        max_steps: int = 24,
    ) -> None:
        self.provider = provider
        self.mcp = mcp
        self.max_steps = max_steps
        self._history: list[dict[str, Any]] = []
        self._observation: McpObservation = McpObservation(app={"hint": "Call list_windows or launch to begin."})

    @property
    def history(self) -> list[dict[str, Any]]:
        return list(self._history)

    async def run_user_message(self, text: str, *, task: str | None = None) -> ChatRunResult:
        out: list[ChatMessage] = [ChatMessage("user", text)]
        full_task = task or text
        steps = 0
        for _ in range(self.max_steps):
            steps += 1
            plan = await self.provider.plan(task=full_task, observation=self._observation, history=self._history)
            if not plan.available:
                err = plan.error or "model unavailable"
                out.append(ChatMessage("assistant", f"Planner unavailable: {err}", {"kind": "error"}))
                return ChatRunResult(ok=False, messages=out, error=err, steps=steps)
            if plan.text and not plan.steps:
                out.append(ChatMessage("assistant", plan.text.strip()))
                self._history.append({"kind": "assistant", "text": plan.text})
                return ChatRunResult(ok=True, messages=out, steps=steps)
            if not plan.steps:
                out.append(ChatMessage("assistant", "No tool calls; stopped.", {"kind": "error"}))
                return ChatRunResult(ok=False, messages=out, error=plan.error or "empty plan", steps=steps)

            for step in plan.steps:
                done = await self._handle_step(step, out)
                if done is not None:
                    return ChatRunResult(ok=done, messages=out, task_message=step.message, steps=steps)
            if plan.text:
                self._history.append({"kind": "assistant", "text": plan.text})
        out.append(ChatMessage("assistant", f"Stopped after {self.max_steps} tool rounds.", {"kind": "limit"}))
        return ChatRunResult(ok=False, messages=out, error="max_steps", steps=steps)

    async def _handle_step(self, step: PlanStep, out: list[ChatMessage]) -> bool | None:
        if step.kind == "done" or step.name == "task_complete":
            msg = step.message or (step.args or {}).get("message") or "done"
            out.append(ChatMessage("assistant", msg, {"kind": "done"}))
            return True
        if step.kind == "abort":
            msg = step.message or step.args.get("reason") or "aborted"
            out.append(ChatMessage("assistant", msg, {"kind": "abort"}))
            return False
        if step.name == "chat_reply":
            msg = (step.args or {}).get("message") or ""
            out.append(ChatMessage("assistant", msg))
            self._history.append({"kind": "assistant", "text": msg})
            return None
        if step.name in MCP_TOOL_NAMES:
            ok, body = await call_mcp_tool(self.mcp, step.name, dict(step.args or {}))
            out.append(
                ChatMessage(
                    "tool",
                    body[:8000],
                    {"tool": step.name, "ok": ok, "args": step.args},
                )
            )
            self._history.append(
                {
                    "kind": "tool",
                    "turn": len(self._history),
                    "name": step.name,
                    "args": step.args,
                    "result": {"ok": ok, "message": body[:4000]},
                }
            )
            if step.name == "observe":
                self._observation = observation_from_mcp_text(body)
            return None
        out.append(ChatMessage("assistant", f"Unknown tool {step.name!r}; skipping.", {"kind": "warn"}))
        return None