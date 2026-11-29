"""wincua-chat — local web UI that drives wincua-mcp without Cursor."""

__version__ = "0.1.0"

__all__ = ["ChatServer", "__version__"]


def __getattr__(name: str):
    if name == "ChatServer":
        from wincua_chat.server import ChatServer

        return ChatServer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")