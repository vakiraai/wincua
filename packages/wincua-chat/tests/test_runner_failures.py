import asyncio
import json
from types import SimpleNamespace

from wincua_providers.base import PlanStep, ProviderResult

from wincua_chat.runner import McpChatRunner


class FakeProvider:
    name = "fake"

    def __init__(self, plans: list[ProviderResult]) -> None:
        self._plans = list(plans)

    async def plan(self, **_kw):
        if not self._plans:
            return ProviderResult(steps=[], error="empty")
        return self._plans.pop(0)


class FakeMcp:
    def __init__(self, bodies: list[str]) -> None:
        self.bodies = list(bodies)
        self.calls: list[tuple[str, dict]] = []

    async def call_tool(self, name: str, args: dict):
        self.calls.append((name, args))
        body = self.bodies.pop(0) if self.bodies else json.dumps({"ok": True})
        return SimpleNamespace(isError=False, content=[SimpleNamespace(text=body)])


def test_launch_app_gets_exe_suffix():
    deny = json.dumps(
        {"ok": False, "error": {"code": "allow_list_denied", "message": "denied"}}
    )
    mcp = FakeMcp([deny, deny, deny])
    plans = [
        ProviderResult(steps=[PlanStep(kind="tool", name="launch", args={"app": "notepad"})]),
        ProviderResult(steps=[PlanStep(kind="tool", name="launch", args={"app": "notepad"})]),
        ProviderResult(steps=[PlanStep(kind="tool", name="launch", args={"app": "notepad"})]),
    ]
    runner = McpChatRunner(provider=FakeProvider(plans), mcp=mcp, max_same_failure=3)
    result = asyncio.run(runner.run_user_message("open notepad"))
    assert result.ok is False
    assert mcp.calls[0][1]["app"] == "notepad.exe"
    assert "identical failures" in result.messages[-1].content


def test_task_complete_ends_run():
    mcp = FakeMcp([])
    plans = [
        ProviderResult(
            steps=[PlanStep(kind="tool", name="task_complete", args={"message": "typed I am aditya"})]
        )
    ]
    runner = McpChatRunner(provider=FakeProvider(plans), mcp=mcp)
    result = asyncio.run(runner.run_user_message("done?"))
    assert result.ok is True
    assert "aditya" in result.messages[-1].content