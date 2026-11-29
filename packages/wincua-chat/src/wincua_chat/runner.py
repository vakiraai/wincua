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


def _planner_hint(err: str) -> str | None:
    low = (err or "").lower()
    if any(s in low for s in ("out-of-memory", "failed to allocate", "oom", "memory")):
        return (
            "Ollama ran out of memory loading the model (common with qwen2.5vl:7b on small GPUs/RAM).\n"
            "Workarounds (default model unchanged unless you choose):\n"
            "  1) Free RAM/VRAM (close browsers / other Ollama models: ollama stop)\n"
            "  2) Restart chat with a lighter text model for this session:\n"
            "       ollama pull qwen2.5:7b\n"
            "       wincua-chat --model qwen2.5:7b --num-ctx 4096\n"
            "  3) Or set [providers.ollama] model / num_ctx in your local wincua.toml"
        )
    if "not pulled" in low or "404" in low:
        return "Pull the model first, e.g. ollama pull qwen2.5vl:7b"
    if "unreachable" in low or "connection" in low:
        return "Start Ollama (ollama serve / tray app), then retry."
    return None


def _error_fingerprint(name: str | None, args: dict[str, Any] | None, body: str) -> str:
    code = ""
    try:
        data = json.loads(body)
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            code = str(err.get("code") or "")
    except json.JSONDecodeError:
        pass
    args = args or {}
    key_args = {k: args[k] for k in sorted(args) if k in {"app", "url", "action", "element_id", "keys", "text"}}
    return f"{name}|{code}|{json.dumps(key_args, sort_keys=True)}"


class McpChatRunner:
    def __init__(
        self,
        *,
        provider: McpChatProvider,
        mcp: ClientSession,
        max_steps: int = 36,
        max_same_failure: int = 3,
    ) -> None:
        self.provider = provider
        self.mcp = mcp
        self.max_steps = max_steps
        self.max_same_failure = max_same_failure
        self._history: list[dict[str, Any]] = []
        self._observation: McpObservation = McpObservation(app={"hint": "Call list_windows or launch to begin."})
        self._fail_fp: str | None = None
        self._fail_count = 0

    @property
    def history(self) -> list[dict[str, Any]]:
        return list(self._history)

    async def run_user_message(
        self,
        text: str,
        *,
        task: str | None = None,
        message_sink: list[dict[str, Any]] | None = None,
    ) -> ChatRunResult:
        def _emit(m: ChatMessage) -> None:
            if message_sink is not None:
                message_sink.append({"role": m.role, "content": m.content, "meta": m.meta})

        out: list[ChatMessage] = [ChatMessage("user", text)]
        _emit(out[-1])
        full_task = task or text
        steps = 0
        for _ in range(self.max_steps):
            steps += 1
            plan = await self.provider.plan(task=full_task, observation=self._observation, history=self._history)
            if not plan.available:
                err = plan.error or "model unavailable"
                hint = _planner_hint(err)
                msg = f"Planner unavailable: {err}"
                if hint:
                    msg = f"{msg}\n\n{hint}"
                out.append(ChatMessage("assistant", msg, {"kind": "error"}))
                _emit(out[-1])
                return ChatRunResult(ok=False, messages=out, error=err, steps=steps)
            if plan.text and not plan.steps:
                out.append(ChatMessage("assistant", plan.text.strip()))
                _emit(out[-1])
                self._history.append({"kind": "model_text", "turn": steps, "text": plan.text})
                return ChatRunResult(ok=True, messages=out, steps=steps)
            if not plan.steps:
                out.append(ChatMessage("assistant", "No tool calls; stopped.", {"kind": "error"}))
                _emit(out[-1])
                return ChatRunResult(ok=False, messages=out, error=plan.error or "empty plan", steps=steps)

            for step in plan.steps:
                done = await self._handle_step(step, out, turn=steps, emit=_emit)
                if done is not None:
                    return ChatRunResult(ok=done, messages=out, task_message=step.message, steps=steps)
            if plan.text:
                self._history.append({"kind": "model_text", "turn": steps, "text": plan.text})
        out.append(ChatMessage("assistant", f"Stopped after {self.max_steps} tool rounds.", {"kind": "limit"}))
        _emit(out[-1])
        return ChatRunResult(ok=False, messages=out, error="max_steps", steps=steps)

    async def _handle_step(
        self,
        step: PlanStep,
        out: list[ChatMessage],
        *,
        turn: int,
        emit: Any = None,
    ) -> bool | None:
        def _e(m: ChatMessage) -> None:
            if emit:
                emit(m)

        if step.kind == "done" or step.name == "task_complete":
            msg = step.message or (step.args or {}).get("message") or "done"
            out.append(ChatMessage("assistant", msg, {"kind": "done"}))
            _e(out[-1])
            return True
        if step.kind == "abort":
            msg = step.message or step.args.get("reason") or "aborted"
            out.append(ChatMessage("assistant", msg, {"kind": "abort"}))
            _e(out[-1])
            return False
        if step.name == "chat_reply":
            msg = (step.args or {}).get("message") or ""
            out.append(ChatMessage("assistant", msg))
            _e(out[-1])
            self._history.append({"kind": "model_text", "turn": turn, "text": msg})
            return None
        if step.name in MCP_TOOL_NAMES:
            args = dict(step.args or {})
            # Models often omit .exe; MCP allow-list historically required the basename with .exe.
            if step.name == "launch" and isinstance(args.get("app"), str):
                app = args["app"].strip()
                if app and not app.lower().endswith((".exe", ".bat", ".cmd")) and ":" not in app:
                    if app.lower() not in {"calculator", "calc", "edge", "chrome", "msedge"}:
                        args["app"] = f"{app}.exe"
            if step.name == "launch" and args.get("url") and not args.get("title"):
                from urllib.parse import urlparse

                raw = str(args["url"])
                try:
                    host = (urlparse(raw if "://" in raw else f"https://{raw}").hostname or "").lower()
                    host = host.removeprefix("www.")
                    if host:
                        label = host.split(".")[0]
                        if label:
                            args["title"] = label.capitalize()
                except Exception:
                    pass
            ok, body = await call_mcp_tool(self.mcp, step.name, args)
            out.append(
                ChatMessage(
                    "tool",
                    body[:8000],
                    {"tool": step.name, "ok": ok, "args": args},
                )
            )
            _e(out[-1])
            self._history.append(
                {
                    "kind": "tool",
                    "turn": turn,
                    "name": step.name,
                    "args": args,
                    "result": {"ok": ok, "message": body[:4000]},
                }
            )
            if step.name == "observe":
                self._observation = observation_from_mcp_text(body)
            if ok and step.name == "launch":
                try:
                    data = json.loads(body)
                    if isinstance(data, dict) and data.get("ok"):
                        short = data.get("page") or data.get("target")
                        info = data.get("info") if isinstance(data.get("info"), dict) else {}
                        short = short or info.get("page") or info.get("bound_target")
                        if short:
                            self._observation = McpObservation(
                                app={
                                    "target": short,
                                    "hint": (
                                        f"Browser bound — observe/act with target={short!r} only "
                                        "(not the full Microsoft Edge title)."
                                    ),
                                }
                            )
                except json.JSONDecodeError:
                    pass
            if not ok:
                try:
                    data = json.loads(body)
                    err = data.get("error") if isinstance(data, dict) else None
                    if isinstance(err, dict) and err.get("code") == "window_not_found":
                        det = err.get("details") if isinstance(err.get("details"), dict) else {}
                        allowed = det.get("allowed_windows") or err.get("allowed_windows") or []
                        self._observation = McpObservation(
                            app={
                                "hint": (
                                    "window_not_found — run list_windows, then use a SHORT target "
                                    f"like 'Skyscanner'. Currently allowed: {allowed}"
                                ),
                            }
                        )
                except json.JSONDecodeError:
                    pass
                fp = _error_fingerprint(step.name, args, body)
                if fp == self._fail_fp:
                    self._fail_count += 1
                else:
                    self._fail_fp = fp
                    self._fail_count = 1
                if self._fail_count >= self.max_same_failure:
                    msg = (
                        f"Stopped after {self._fail_count} identical failures "
                        f"({step.name}). Last result:\n{body[:1500]}"
                    )
                    out.append(ChatMessage("assistant", msg, {"kind": "error"}))
                    _e(out[-1])
                    return False
            else:
                self._fail_fp = None
                self._fail_count = 0
            return None
        out.append(ChatMessage("assistant", f"Unknown tool {step.name!r}; skipping.", {"kind": "warn"}))
        _e(out[-1])
        return None