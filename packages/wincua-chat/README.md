# wincua-chat

Local **chat UI** that drives **`wincua-mcp`** with your configured **Ollama** model — the same MCP tool surface Cursor uses, without the Cursor chat agent.

## Requirements

- **Windows 11** interactive desktop (same session as the UI you automate)
- `wincua.toml` with `[provider]` / `[providers.ollama]` (default model: `qwen2.5vl:7b` unless you changed it)
- **Ollama** running with that model pulled
- Apps on the MCP allow-list (`[driver].allow` / `[mcp].allow`)

## Install

`wincua-chat` is **not on PyPI** yet. Install from a clone of this repo (this
branch / once merged, `main`). Do **not** use `pip install wincua[chat]` alone —
that looks for a published wheel and fails with “No matching distribution”.

From the repo root, with your venv active:

```powershell
# same interpreter as the demos (use python -m pip)
python -m pip install -e "packages/wincua-driver[windows]" `
  -e packages/wincua-providers `
  -e packages/wincua-hitl `
  -e packages/wincua-mcp `
  -e packages/wincua-chat `
  -e packages/wincua
```

If you are still on `main` and this package is missing, check out the chat PR branch first:

```powershell
git fetch origin cursor/mcp-chat-ui-17f8
git checkout cursor/mcp-chat-ui-17f8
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
wincua-chat --allow chrome.exe --provider-timeout 240 --max-steps 48
wincua-chat --backend mock   # Linux dev only
wincua-chat --no-browser
```

Browser tasks (e.g. Skyscanner) need **`msedge.exe` and/or `chrome.exe`** on `[driver].allow` in
`wincua.toml` (see `wincua.example.toml`). The UI uses **background jobs** — after you send a
message, keep the chat tab on the URL printed at startup (`127.0.0.1:8770/?token=…`); do not use
an old tab after restarting wincua-chat.

## How it differs from Cursor

| | Cursor agent | wincua-chat |
| --- | --- | --- |
| Planner | Cursor’s model | Your Ollama / `wincua.toml` provider |
| Desktop tools | `wincua-mcp` | Same `wincua-mcp` child |
| HITL | wincua HITL page | Same page (linked from chat sidebar) |

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Assistant: `Failed to fetch` | Stale tab / server restarted — open the **new** `wincua chat UI:` URL from the terminal. Update wincua-chat (poll-based jobs). Live sites need `--provider-timeout 240` and patience on the HITL tab |
| `Planner unavailable` … `out-of-memory` / `failed to allocate buffer` | Host RAM/VRAM too small for `qwen2.5vl:7b`. Free memory (`ollama stop`), or run a lighter **session** model without changing repo defaults: `ollama pull qwen2.5:7b` then `wincua-chat --model qwen2.5:7b --num-ctx 4096` |
| `allow_list_denied` for `notepad` or `chrome` | Add `chrome.exe` / `msedge.exe` to `[driver].allow`; pull latest mcp (bare names match `.exe`) |
| `window_not_found` with full Edge title | Use short target **Skyscanner** after `launch(url=…)`; do not copy the full \"Microsoft Edge\" title (U+200B stripped in matcher) |
| HITL never opens | Check the sidebar link; approve/deny there for risky acts |

## Security

Loopback-only bind, per-session token (`X-Wincua-Token` / `?token=`). Do not expose these ports beyond localhost.