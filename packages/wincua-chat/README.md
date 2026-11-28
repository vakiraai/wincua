# wincua-chat

Local **chat UI** that drives **`wincua-mcp`** with your configured **Ollama** model — the same MCP tool surface Cursor uses, without the Cursor chat agent.

## Requirements

- **Windows 11** interactive desktop (same session as the UI you automate)
- `wincua.toml` with `[provider]` / `[providers.ollama]` (default model: `qwen2.5vl:7b` unless you changed it)
- **Ollama** running with that model pulled
- Apps on the MCP allow-list (`[driver].allow` / `[mcp].allow`)

## Install

```powershell
pip install -e "packages/wincua-mcp"
pip install -e "packages/wincua-chat"
# or:
pip install -e "packages/wincua[windows,mcp,chat]"
```

## Run

```powershell
copy wincua.example.toml wincua.toml
ollama pull qwen2.5vl:7b
wincua-chat
```

Opens:

- **Chat UI** — `http://127.0.0.1:8770/?token=…` (planner + MCP tool loop)
- **HITL UI** — `http://127.0.0.1:8765/?token=…` (for `ask_human` and risky `act` confirmations from MCP)

The process spawns a **stdio child** `wincua-mcp` (same as Cursor’s MCP config) and keeps it open for the session.

### Options

```text
wincua-chat --config wincua.toml --port 8770 --provider ollama --allow calc --allow msedge.exe
wincua-chat --backend mock   # Linux dev only
wincua-chat --no-browser
```

## How it differs from Cursor

| | Cursor agent | wincua-chat |
| --- | --- | --- |
| Planner | Cursor’s model | Your Ollama / `wincua.toml` provider |
| Desktop tools | `wincua-mcp` | Same `wincua-mcp` child |
| HITL | wincua HITL page | Same page (linked from chat sidebar) |

## Security

Loopback-only bind, per-session token (`X-Wincua-Token` / `?token=`). Do not expose these ports beyond localhost.