# canvas-mcp

A read-only MCP server that lets Claude search, read and download files from Canvas LMS (set up for UvA, `canvas.uva.nl`).

**Tools:** `list_courses`, `upcoming`, `find_files`, `read_file` (PDF, PowerPoint, Word, text, with equations), `save_file` (to `~/Downloads/Canvas`), `canvas_get` (any GET endpoint).

## Setup on a new Mac

1. Install [uv](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. Clone this repo to `~/.claude/mcp-servers/canvas`.
3. Make a Canvas access token (Canvas → Account → Settings → New access token) and store it in the Keychain. The command prompts for it, so it never lands in your shell history:
   ```bash
   security add-generic-password -U -s canvas-mcp -a canvas -w
   ```
4. Add the server to `~/.claude.json` under `mcpServers` (use your own home path):
   ```json
   "canvas": {
     "type": "stdio",
     "command": "/Users/YOU/.local/bin/uv",
     "args": ["run", "--quiet", "--locked", "--script", "/Users/YOU/.claude/mcp-servers/canvas/server.py"]
   }
   ```
   For another university's Canvas, add `"env": {"CANVAS_BASE_URL": "https://canvas.example.edu"}`.
5. Restart Claude (or reconnect the connector).

## Notes

- The token is only ever sent to `CANVAS_BASE_URL`; file downloads follow Canvas's redirect without it.
- Search uses a file index at `~/.cache/canvas-mcp/index.json`, shared by all sessions. It refreshes in the background after 10 minutes; ask for `refresh=True` if something was just uploaded.
- Self-check (no Canvas access needed): `uv run --script server.py --selftest`
