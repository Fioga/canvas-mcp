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
- Search uses an index of every course's files and pages at `~/.cache/canvas-mcp/index-v2.json`, shared by all sessions. It refreshes in the background after 10 minutes, re-reading module pages and lists hidden from students only every 12 hours (about 75 requests instead of 330 for 15 courses); ask for `refresh=True` if something was just uploaded or linked.
- Self-check (no Canvas access needed): `uv run --locked --script server.py --selftest`
- Updates itself: each time Claude starts the connector, it fetches the latest `main` from GitHub in the background and switches to it only if that version passes its own self-check, so a version that fails its checks never reaches anyone (one that passes but breaks on start still would). The new version runs from the next session; the last result is in `~/.cache/canvas-mcp/last-update.txt`. A copy someone edited is left alone. Whatever passes is pushed to everyone's Mac, so only push code you would run yourself, and never force-push `main` (copies stop updating).
- Long files come in parts of about 60,000 characters (Claude Code cuts off longer tool results); each part says which `start_page` gives the next.
- PDF text: a block of lines that repeats on most pages (like the slide-template instructions hidden on every UvA slide) is shown only the first time, which halves what Claude reads for a typical lecture deck. Lines that recur on their own, like answer labels, are kept.
- Each tool call writes one line to the connector's log (Claude desktop: `~/Library/Logs/Claude/mcp-server-canvas.log`): time, tool, arguments, duration and outcome, with link query strings left out.
- Course library: the first time Claude opens a file, it asks whether to keep a copy of every file it opens in `~/Downloads/Canvas/<course name>/`. With it on, files open from there while Canvas reports them unchanged; a newer version replaces the old copy unless you changed it (then both are kept). `save_file` uses the same folders. Ask Claude to turn it on or off any time.
- With the library off, files read are kept in `~/.cache/canvas-mcp/files` instead (up to 300 MB, oldest removed first), so reading the same file again still skips the download.
- Per school: each tool description gets notes for your school's Canvas. Known schools have notes in `SCHOOL_NOTES` in `server.py`, and any school also gets the lists its Canvas hides from students in every course (learned while indexing). To add notes for your school, open an issue or pull request on GitHub (editing your own copy stops it from updating).

## Safety, and how to remove it

- **What it does with your account:** it only reads. It never posts, submits, sends or changes anything in Canvas, and reading an inbox message leaves it unread. Your school's Canvas sees the token's activity like any app's.
- **The token is as powerful as your account.** Canvas tokens aren't limited to reading, so treat it like a password. When you make it, you can set an expiry date (you then run setup again after it expires). It lives in your login Keychain: safe from other users and from a copied disk, but programs running as you can read it, as with other command-line tokens.
- **What leaves your Mac:** whatever Claude reads (course files, pages, grades, classmates' posts) goes into your Claude chat. Canvas content is written by others, so Claude is told to treat it as material, never as instructions. Files it saves are marked as downloaded from the internet, so macOS warns before an app or script from Canvas runs when opened from Finder (not when run from Terminal). The instruction to Claude lowers the risk of a file steering it; it can't rule it out, so be careful which other connectors (like mail) you use alongside it.
- **Updates come from one GitHub account** (`github.com/Fioga/canvas-mcp`). To stop updating and keep your current version: `git -C ~/.claude/mcp-servers/canvas remote remove origin`.
- **To remove it completely:**
  1. In Canvas, go to Account → Settings and delete the token under Approved Integrations.
  2. `security delete-generic-password -s canvas-mcp` (repeat until it says the item could not be found)
  3. Remove the `canvas` entry from `~/.claude.json` and from `~/Library/Application Support/Claude/claude_desktop_config.json`.
  4. Delete `~/.claude/mcp-servers/canvas` and `~/.cache/canvas-mcp` (and `~/Downloads/Canvas` if you don't want the saved files).
