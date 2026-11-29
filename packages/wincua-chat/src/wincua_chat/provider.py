"""Ollama provider wired to dynamic MCP tool schemas."""

from __future__ import annotations

from typing import Any, Sequence

from wincua_providers.base import PlanStep, ProviderResult
from wincua_providers.ollama import OllamaProvider

from wincua_chat.mcp_tools import allowed_tool_names, plan_steps_from_text


class McpChatProvider(OllamaProvider):
    """Ollama planner whose tool list is populated from ``list_tools()`` on the MCP server."""

    def __init__(self, *args: Any, tool_specs: list[dict[str, Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.tools = list(tool_specs or [])
        self._allowed = allowed_tool_names(self.tools)

    def _steps_from_text(self, text: str | None) -> list[PlanStep]:
        return plan_steps_from_text(text or "", self._allowed)

    async def plan(
        self,
        *,
        task: str,
        observation: Any | None = None,
        history: Sequence[Any] | None = None,
    ) -> ProviderResult:
        result = await super().plan(task=task, observation=observation, history=history)
        if result.error and result.text and not result.steps:
            steps = self._steps_from_text(result.text)
            if steps:
                return ProviderResult(steps=steps, raw=result.raw, text=result.text, provider=result.provider)
        return result