"""wincua-chat — local web UI that drives wincua-mcp without Cursor."""

__version__ = "0.1.0"

from wincua_chat.server import ChatServer

__all__ = ["ChatServer", "__version__"]