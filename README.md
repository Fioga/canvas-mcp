# canvas-mcp

A read-only MCP server that lets Claude search, read and download files from Canvas LMS. Made at UvA; works with any school's Canvas that lets students make access tokens.

**Tools:** `list_courses`, `upcoming`, `find_files`, `read_file` (PDF, PowerPoint, Word, text, with equations), `save_file` (to `~/Downloads/Canvas`), `canvas_get` (any GET endpoint).

## Setup (Mac only)

Open Claude (Code tab) and send it this message:

> Clone https://github.com/Fioga/canvas-mcp to ~/.claude/mcp-servers/canvas and follow its SETUP.md to set up the Canvas connector for me.

Claude does the rest. You only approve its commands, then make a Canvas token on the page it opens (a few clicks) and paste it into the small window. Never paste the token into the chat.

To do it by hand instead, follow [SETUP.md](SETUP.md) yourself.

## Notes

- The token lives in your macOS Keychain and is only ever sent to `CANVAS_BASE_URL`; file downloads follow Canvas's redirect without it.
- Another university: setup asks for your Canvas address and stores it as `CANVAS_BASE_URL`.
- Search uses a file index at `~/.cache/canvas-mcp/index.json`, shared by all sessions. It refreshes in the background after 10 minutes; ask for `refresh=True` if something was just uploaded.
- Self-check (no Canvas access needed): `uv run --script server.py --selftest`
- Updates itself: each time Claude starts the connector, it fetches the latest `main` from GitHub in the background and switches to it only if that version passes its own self-check, so a version that fails its checks never reaches anyone (one that passes but breaks on start still would). The new version runs from the next session; the last result is in `~/.cache/canvas-mcp/last-update.txt`. A copy someone edited is left alone. Whatever passes is pushed to everyone's Mac, so only push code you would run yourself, and never force-push `main` (copies stop updating).
- Files read with `read_file` are kept in `~/.cache/canvas-mcp/files` (up to 300 MB, oldest removed first), so reading the same file again skips the download unless Canvas reports it changed.
