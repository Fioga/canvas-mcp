# canvas-mcp

A read-only MCP server that lets Claude search, read and download files from Canvas LMS. Made at UvA; works with any school's Canvas that lets students make access tokens.

**Tools:** `list_courses`, `upcoming` (deadlines in your own time zone), `find_files` (files and pages), `read_file` (PDF, PowerPoint, Word, text, with equations), `save_file` (to `~/Downloads/Canvas`), `keep_files` (your course library on or off), `canvas_get` (any GET endpoint).

## Setup (Mac only)

Open Claude (Code tab) and send it this message:

> Clone https://github.com/Fioga/canvas-mcp to ~/.claude/mcp-servers/canvas and follow its SETUP.md to set up the Canvas connector for me.

Claude does the rest. You only approve its commands, then make a Canvas token on the page it opens (a few clicks) and paste it into the small window. Never paste the token into the chat.

To do it by hand instead, follow [SETUP.md](SETUP.md) yourself.

## Notes

- The token lives in your macOS Keychain and is only ever sent to `CANVAS_BASE_URL`; file downloads follow Canvas's redirect without it.
- Another university: setup asks for your Canvas address and stores it as `CANVAS_BASE_URL`.
- Search uses an index of every course's files and pages at `~/.cache/canvas-mcp/index-v2.json`, shared by all sessions. It refreshes in the background after 10 minutes; ask for `refresh=True` if something was just uploaded.
- Self-check (no Canvas access needed): `uv run --script server.py --selftest`
- Updates itself: each time Claude starts the connector, it fetches the latest `main` from GitHub in the background and switches to it only if that version passes its own self-check, so a version that fails its checks never reaches anyone (one that passes but breaks on start still would). The new version runs from the next session; the last result is in `~/.cache/canvas-mcp/last-update.txt`. A copy someone edited is left alone. Whatever passes is pushed to everyone's Mac, so only push code you would run yourself, and never force-push `main` (copies stop updating).
- PDF text: a block of lines that repeats on most pages (like the slide-template instructions hidden on every UvA slide) is shown only the first time, which halves what Claude reads for a typical lecture deck. Lines that recur on their own, like answer labels, are kept.
- Each tool call writes one line to the connector's log (Claude desktop: `~/Library/Logs/Claude/mcp-server-canvas.log`): time, tool, arguments, duration and outcome, with link query strings left out.
- Course library: the first time Claude opens a file, it asks whether to keep a copy of every file it opens in `~/Downloads/Canvas/<course name>/`. With it on, files open from there while Canvas reports them unchanged; a newer version replaces the old copy unless you changed it (then both are kept). `save_file` uses the same folders. Ask Claude to turn it on or off any time.
- With the library off, files read are kept in `~/.cache/canvas-mcp/files` instead (up to 300 MB, oldest removed first), so reading the same file again still skips the download.
- Per school: each tool description gets notes for your school's Canvas. Known schools have notes in `SCHOOL_NOTES` in `server.py`, and any school also gets the lists its Canvas hides from students in every course (learned while indexing). Add notes for your school there.
