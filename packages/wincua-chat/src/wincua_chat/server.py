"""Loopback chat UI + JSON API (stdlib HTTP, like wincua-hitl)."""

from __future__ import annotations

import asyncio
import hmac
import json
import secrets
import sys
import threading
import webbrowser
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from mcp import ClientSession
from wincua_hitl.ask_human import set_default_ui
from wincua_hitl.local_ui import LocalUI
from wincua_hitl.settings import is_loopback_host

from wincua_chat.jobs import JobStore, effective_driver_allow
from wincua_chat.mcp_session import default_stdio_params
from wincua_chat.mcp_tools import mcp_list_to_specs
from wincua_chat.prompting import MCP_CHAT_SYSTEM
from wincua_chat.provider import McpChatProvider
from wincua_chat.runner import McpChatRunner

MAX_BODY = 256 * 1024
_STATIC = {
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css"),
}
_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def _resolve_ollama_provider(cfg: Any, name: str) -> Any:
    prov = cfg.build_provider(name)
    while hasattr(prov, "providers"):
        inner = prov.providers
        if not inner:
            break
        prov = inner[0]
    return prov


@dataclass
class ChatServer:
    host: str = "127.0.0.1"
    port: int = 8770
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    open_browser: bool = True
    config: str | None = None
    backend: str = "windows"
    allow: list[str] = field(default_factory=list)
    provider_name: str = "ollama"
    model: str | None = None  # override [providers.ollama].model for this session only
    num_ctx: int | None = None
    max_steps: int = 36
    chat_timeout_s: float = 1800.0
    provider_timeout_s: float | None = None

    def __post_init__(self) -> None:
        if not is_loopback_host(self.host):
            raise ValueError("Chat UI only binds to loopback")
        self.host = "127.0.0.1" if self.host.lower() == "localhost" else self.host.strip("[]")
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="wincua-chat-async", daemon=True)
        self._http: ThreadingHTTPServer | None = None
        self._runner: McpChatRunner | None = None
        self._messages: list[dict[str, Any]] = []
        self._provider_label = ""
        self._hitl_url = ""
        self._mcp_tool_names: list[str] = []
        self._ready = threading.Event()
        self._shutdown = asyncio.Event()
        self._chat_lock = asyncio.Lock()
        self._stdio_cm = None
        self._session_cm = None
        self._mcp_session: ClientSession | None = None
        self._jobs = JobStore()
        self._allow_list: list[str] = []

    @property
    def session_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}/?token={self.token}"

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._async_main())
        except Exception as exc:
            print(f"wincua-chat: async loop failed: {exc}", file=sys.stderr)
        finally:
            self._loop.close()

    async def _async_main(self) -> None:
        from wincua.config import load_config

        cfg = load_config(self.config)
        allow = effective_driver_allow(cfg, list(self.allow))
        self._allow_list = allow
        ui = LocalUI(open_browser=False, port=8765, title="wincua")
        await ui.start()
        set_default_ui(ui)
        self._hitl_url = ui.session_url

        config_path = str(cfg.path) if cfg.path else None
        params = default_stdio_params(config_path, backend=self.backend, allow=allow)
        from mcp.client.stdio import stdio_client

        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                specs = mcp_list_to_specs(tools)
                self._mcp_tool_names = [t.name for t in tools]
                self._mcp_session = session
                base = _resolve_ollama_provider(cfg, self.provider_name)
                # Prefer config / CLI; default 4096 for chat (UIA text only) to reduce OOM risk.
                # Do not hard-require 8192 — that inflated VRAM/RAM for qwen2.5vl on small hosts.
                cfg_ctx = getattr(base, "num_ctx", None)
                num_ctx = self.num_ctx if self.num_ctx is not None else (cfg_ctx if cfg_ctx else 4096)
                model = self.model or getattr(base, "model", None)
                timeout_s = self.provider_timeout_s if self.provider_timeout_s is not None else getattr(
                    base, "timeout_s", 180.0
                )
                chat_prov = McpChatProvider(
                    model=model,
                    base_url=getattr(base, "base_url", None),
                    tool_specs=specs,
                    system_prompt=MCP_CHAT_SYSTEM,
                    send_screenshot=False,
                    num_ctx=num_ctx,
                    temperature=0.0,
                    timeout_s=float(timeout_s),
                )
                self._provider_label = chat_prov.describe()
                self._runner = McpChatRunner(
                    provider=chat_prov, mcp=session, max_steps=self.max_steps
                )
                self._ready.set()
                await self._shutdown.wait()

    def start_http(self) -> str:
        self._thread.start()
        if not self._ready.wait(timeout=120):
            raise RuntimeError("wincua-chat: MCP session did not start in time")
        handler = _make_handler(self)
        server = ThreadingHTTPServer((self.host, self.port), handler)
        self._http = server
        self.port = server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
        print(f"wincua chat UI: {self.session_url}", file=sys.stderr)
        print(f"wincua HITL UI: {self._hitl_url}", file=sys.stderr)
        if self.open_browser:
            try:
                webbrowser.open(self.session_url)
            except Exception:
                pass
        return self.session_url

    def stop(self) -> None:
        if self._http:
            self._http.shutdown()
        self._loop.call_soon_threadsafe(self._shutdown.set)
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _check_token(self, handler: BaseHTTPRequestHandler) -> bool:
        tok = handler.headers.get("X-Wincua-Token") or ""
        q = handler.path.split("?", 1)
        if len(q) > 1:
            from urllib.parse import parse_qs

            qs = parse_qs(q[1])
            tok = tok or (qs.get("token", [""])[0])
        return bool(tok) and hmac.compare_digest(tok, self.token)

    def state_dict(self) -> dict[str, Any]:
        return {
            "provider": self._provider_label,
            "mcp_tools": self._mcp_tool_names,
            "hitl_url": self._hitl_url,
            "backend": self.backend,
            "allow": self._allow_list,
            "messages": self._messages,
        }

    def start_chat_job(self, message: str) -> str:
        job = self._jobs.create(message)

        async def _work() -> None:
            assert self._runner is not None
            try:
                async with self._chat_lock:
                    result = await self._runner.run_user_message(
                        message, message_sink=job.messages
                    )
                for row in job.messages:
                    if row not in self._messages:
                        self._messages.append(row)
                self._jobs.finish(
                    job.id,
                    ok=result.ok,
                    error=result.error,
                    steps=result.steps,
                )
            except Exception as exc:
                self._jobs.append_message(
                    job.id,
                    {"role": "assistant", "content": str(exc), "meta": {"kind": "error"}},
                )
                self._jobs.finish(job.id, ok=False, error=str(exc), steps=0)

        asyncio.run_coroutine_threadsafe(_work(), self._loop)
        return job.id

    def run_coro(self, coro: Any, timeout: float | None = None) -> Any:
        lim = timeout if timeout is not None else self.chat_timeout_s
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=lim)


def _make_handler(server: ChatServer):
    class Handler(BaseHTTPRequestHandler):
        server_version = "wincua-chat/0.1"

        def log_message(self, *_args: Any) -> None:
            return

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
            return is_loopback_host(host or "127.0.0.1")

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", _CSP)
            self.end_headers()
            self.wfile.write(data)

        def _send_bytes(self, status: int, data: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", _CSP)
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:
            if not self._host_ok():
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Wincua-Token")
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()

        def do_GET(self) -> None:
            if not self._host_ok():
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            path = self.path.split("?", 1)[0]
            if path in _STATIC:
                name, ctype = _STATIC[path]
                data = resources.files("wincua_chat.static").joinpath(name).read_bytes()
                self._send_bytes(HTTPStatus.OK, data, ctype)
                return
            if path in ("/", "/index.html"):
                data = resources.files("wincua_chat.static").joinpath("index.html").read_bytes()
                self._send_bytes(HTTPStatus.OK, data, "text/html; charset=utf-8")
                return
            if path == "/api/state":
                if not server._check_token(self):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "token required"})
                    return
                self._send_json(HTTPStatus.OK, server.state_dict())
                return
            if path.startswith("/api/jobs/"):
                if not server._check_token(self):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "token required"})
                    return
                job_id = path.split("/api/jobs/", 1)[1].strip("/")
                job = server._jobs.get(job_id)
                if job is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "job not found"})
                    return
                from urllib.parse import parse_qs

                qs = parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
                since = int((qs.get("since") or ["0"])[0])
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "job_id": job.id,
                        "status": job.status,
                        "ok": job.ok,
                        "error": job.error,
                        "steps": job.steps,
                        "messages": job.messages[since:],
                        "total": len(job.messages),
                    },
                )
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            if not self._host_ok():
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            if self.path.split("?", 1)[0] != "/api/chat":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if not server._check_token(self):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "token required"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid json"})
                return
            message = (payload.get("message") or "").strip()
            if not message:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "message required"})
                return

            job_id = server.start_chat_job(message)
            self._send_json(HTTPStatus.ACCEPTED, {"job_id": job_id, "status": "running"})

    return Handler