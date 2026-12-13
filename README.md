# canvas-mcp

A read-only MCP server that lets Claude search, read and download files from Canvas LMS (set up for UvA, `canvas.uva.nl`).

**Tools:** `list_courses`, `upcoming`, `find_files`, `read_file` (PDF, PowerPoint, Word, text, with equations), `save_file` (to `~/Downloads/Canvas`), `canvas_get` (any GET endpoint).

## Setup (Mac only)

Open Claude (Code tab) and send it this message:

> Clone https://github.com/Fioga/canvas-mcp to ~/.claude/mcp-servers/canvas and follow its SETUP.md to set up the Canvas connector for me.

Claude does the rest. Your only step: when a small window asks for your Canvas token, make one in Canvas (Account > Settings > New access token) and paste it there. Never paste it into the chat. Then reopen Claude.

To do it by hand instead, follow [SETUP.md](SETUP.md) yourself.

## Notes

- The token lives in your macOS Keychain and is only ever sent to `CANVAS_BASE_URL`; file downloads follow Canvas's redirect without it.
- Another university's Canvas: set `CANVAS_BASE_URL` (see SETUP.md, step 5).
- Search uses a file index at `~/.cache/canvas-mcp/index.json`, shared by all sessions. It refreshes in the background after 10 minutes; ask for `refresh=True` if something was just uploaded.
- Self-check (no Canvas access needed): `uv run --script server.py --selftest`
