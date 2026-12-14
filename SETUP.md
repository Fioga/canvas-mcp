# Setting up the Canvas connector (instructions for Claude)

You are setting this up for the person you are talking to, on their own Mac, with their own Canvas account.

**Do everything yourself.** Run every command here yourself; never ask them to type a command. Before starting, tell them in two lines what will happen and that their only job is a few clicks and one paste. Keep updates short.

**The only things they do:**
- approve your commands when Claude asks for permission;
- the Canvas token: a few clicks on a page that opens for them, and one paste into a small window (step 5);
- only if needed: click Install when macOS offers developer tools (step 3);
- at the end, quit and reopen the Claude app.

**Never accept a Canvas token in the chat.** The token goes only into the window in step 5. If they paste one into the chat anyway, tell them to delete that token in Canvas (Account > Settings, the trash icon next to it) and make a new one in step 5, because the chat keeps a copy.

## 1. Check the Mac, and ask for their Canvas address
Run `uname -s`. If it is not `Darwin`, stop: this connector only runs on macOS (it keeps the token in the macOS Keychain). Tell them so.
Ask one question: "Which web address do you open Canvas at?" (for example `canvas.uva.nl`, `canvas.vu.nl`, `yourschool.instructure.com`). Call it `CANVAS`, written as `https://` plus the address with no path, e.g. `https://canvas.vu.nl`. For the University of Amsterdam it is `https://canvas.uva.nl`, the default.

## 2. uv
Run `command -v uv || ls ~/.local/bin/uv`. If neither finds it, install it (the official installer from astral.sh, the makers of uv):
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
Then use the full path it prints, normally `~/.local/bin/uv`. Call that path `UV` below.

## 3. The code
Run `git --version`. If macOS offers to install the developer tools instead, tell them to click Install, wait for it to finish, then continue.
It belongs in `~/.claude/mcp-servers/canvas`. If you are reading this file from there, it is already in place. Otherwise:
```bash
git clone https://github.com/Fioga/canvas-mcp ~/.claude/mcp-servers/canvas
```
If it is already there, update it with `git -C ~/.claude/mcp-servers/canvas pull` instead.
The repository is public, so no GitHub account or sign-in is needed. If the clone fails, check the internet connection and try once more.

## 4. Check that it runs
```bash
UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py --selftest
```
Give it a 5-minute timeout: the first run downloads its libraries. It must end with `selftest ok`.

## 5. Their Canvas token
Tell them: "Your Canvas settings will open in the browser, with a small window on top. Follow the 3 steps in the window: click + New Access Token, name it Claude, click Generate Token, then copy the token and paste it into the window." Then run this with a 6-minute timeout:
```bash
CANVAS_BASE_URL=CANVAS UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py --setup
```
The window waits up to 5 minutes. The command prints one line saying what happened and never prints the token. Pass that line on. If it says cancelled or rejected, help them and run it again. If they're asked to sign in to Canvas first, that's fine: they sign in, then carry on in the window.
If the page has no "New Access Token" button, their school has turned tokens off for students. Then this connector can't work for them: tell them so, and stop.
If it says Canvas couldn't be reached, check `CANVAS` with them.

## 6. Add the connector to Claude
If `claude mcp get canvas` already finds it, leave it as it is and go on to the desktop chat part below.
Use absolute paths (replace `~` with their home folder):
```bash
claude mcp add -s user canvas -e CANVAS_BASE_URL=CANVAS -- UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py
```
If `claude` is not found, add this entry under `"mcpServers"` in `~/.claude.json` yourself, with a backup of the file first and without changing anything else in it:
```json
"canvas": {"type": "stdio", "command": "UV", "args": ["run", "--quiet", "--locked", "--script", "/Users/THEM/.claude/mcp-servers/canvas/server.py"], "env": {"CANVAS_BASE_URL": "CANVAS"}}
```

Then add it to the desktop chat too (the regular Claude chat, which reads its own config file). Run this as it is, with `UV` and `CANVAS` filled in; it keeps a backup and changes nothing else in the file:
```bash
/usr/bin/python3 - UV CANVAS <<'EOF'
import json, os, shutil, sys
uv, base = sys.argv[1], sys.argv[2]
if not (os.path.isabs(uv) and os.path.isfile(uv)):  # the app starts it without a shell: no ~, no PATH lookup
    sys.exit(f"UV must be the full path to uv, like /Users/name/.local/bin/uv (got {uv}). Nothing changed.")
p = os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json")
d = {}
if os.path.exists(p):
    with open(p) as f:
        d = json.load(f)
servers = d.setdefault("mcpServers", {})
if "canvas" in servers:
    print("already in the desktop chat: left as it is")
    sys.exit()
if os.path.exists(p):
    shutil.copy2(p, p + ".bak")
servers["canvas"] = {"command": uv, "env": {"CANVAS_BASE_URL": base}, "args": ["run", "--quiet", "--locked", "--script",
                     os.path.expanduser("~/.claude/mcp-servers/canvas/server.py")]}
os.makedirs(os.path.dirname(p), exist_ok=True)
with open(os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:  # it may hold other keys
    json.dump(d, f, indent=2)
os.replace(p + ".tmp", p)
print("added to the desktop chat")
EOF
```
If it fails (for example the file isn't valid JSON), don't edit the file by hand: tell them the desktop chat part didn't work, and that the Code tab still does.

## 7. Finish
Tell them it's done. It works in a new Code session, and in the regular desktop chat after they quit the Claude app (Cmd+Q, which also ends this session) and open it again. Then they can ask something like "what's due this week on Canvas?" or "find the week 1 lecture slides". The connector shows up as "canvas". Say the quit-and-reopen part last, after the three things below.
Then tell them these three things, in plain words:
- It updates itself from one GitHub account (github.com/Fioga/canvas-mcp). To stop that and keep the current version: `git -C ~/.claude/mcp-servers/canvas remote remove origin`.
- The Canvas token works like their password for Canvas: the connector only reads, but anyone holding the token could do more. If they ever want to stop, deleting the token in Canvas (Account > Settings) cuts it off at once.
- How to remove it completely is at the end of README.md in that folder; you can do it for them on request.
