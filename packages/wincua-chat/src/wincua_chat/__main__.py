"""Console script: ``wincua-chat``."""

from __future__ import annotations

import argparse
import signal
import sys
import time

from wincua_chat import __version__
from wincua_chat.server import ChatServer


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wincua-chat",
        description=(
            "Local chat UI that plans with Ollama and calls wincua-mcp tools — "
            "same MCP surface as Cursor, without the Cursor agent."
        ),
    )
    p.add_argument("--config", help="Path to wincua.toml")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--backend", choices=["windows", "mock", "null"], default="windows")
    p.add_argument("--allow", action="append", default=[], metavar="EXE")
    p.add_argument("--provider", default="ollama", help="Provider name from wincua.toml (default: ollama)")
    p.add_argument(
        "--model",
        default=None,
        help="Override Ollama model for this session only (does not change wincua.toml defaults)",
    )
    p.add_argument(
        "--num-ctx",
        type=int,
        default=None,
        help="Override Ollama num_ctx for this session (default: config or 4096)",
    )
    p.add_argument("--max-steps", type=int, default=36, help="Max planner rounds per chat message")
    p.add_argument(
        "--provider-timeout",
        type=float,
        default=None,
        help="Ollama HTTP timeout seconds (default: wincua.toml or 180)",
    )
    p.add_argument(
        "--chat-timeout",
        type=float,
        default=1800.0,
        help="Max seconds for one background chat job (default 30 min)",
    )
    p.add_argument("--version", action="version", version=f"wincua-chat {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if sys.platform != "win32" and args.backend == "windows":
        print(
            "wincua-chat: --backend windows requires Win11; using mock for this host.",
            file=sys.stderr,
        )
        args.backend = "mock"

    server = ChatServer(
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        config=args.config,
        backend=args.backend,
        allow=args.allow,
        provider_name=args.provider,
        model=args.model,
        num_ctx=args.num_ctx,
        max_steps=args.max_steps,
        provider_timeout_s=args.provider_timeout,
        chat_timeout_s=args.chat_timeout,
    )

    def _stop(*_sig: object) -> None:
        server.stop()
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    try:
        server.start_http()
    except Exception as exc:
        print(f"wincua-chat: {exc}", file=sys.stderr)
        return 2
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.stop()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())