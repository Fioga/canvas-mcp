# Setting up the Canvas connector (instructions for Claude)

You are setting this up for the person you are talking to, on their own Mac, with their own Canvas account. Do each step, check it, and tell them in plain words what happened. Keep it short: they asked for this to be easy.

**Never accept a Canvas token in the chat.** The token goes only into the dialog in step 5. If they paste one into the chat anyway, tell them to delete it in Canvas (Account > Settings > that token > delete) and make a new one, because the chat keeps a copy.

## 1. Check the Mac
Run `uname -s`. If it is not `Darwin`, stop: this connector only runs on macOS (it keeps the token in the macOS Keychain). Tell them so.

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
If git asks for a login or says the repository was not found, the repository is private: they need a GitHub account, to accept the invite from its owner, and to sign in. If `gh` is missing, `brew install gh` installs it (or download it from https://cli.github.com). Then they run `gh auth login` and follow its steps, and you try again.

## 4. Check that it runs
```bash
UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py --selftest
```
Give it a 5-minute timeout: the first run downloads its libraries. It must end with `selftest ok`.

## 5. Their Canvas token
First ask them to make the token, and wait until they say it is copied: "In Canvas, go to Account > Settings > New access token, name it Claude, and copy the token. Don't paste it here. Tell me when it's copied." Then say a small window will open for it, and run this with a 6-minute timeout:
```bash
UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py --setup
```
It waits up to 5 minutes for them. It prints one line saying what happened; it never prints the token. Pass that line on. If it says cancelled or rejected, help them and run it again.
Their university is not the University of Amsterdam? Put `CANVAS_BASE_URL=https://their-canvas-address` in front of this command and add `-e CANVAS_BASE_URL=https://their-canvas-address` to the command in step 6.

## 6. Add the connector to Claude
If `claude mcp get canvas` already finds it, leave it as it is and go to step 7.
Use absolute paths (replace `~` with their home folder):
```bash
claude mcp add -s user canvas -- UV run --quiet --locked --script ~/.claude/mcp-servers/canvas/server.py
```
If `claude` is not found, add this entry under `"mcpServers"` in `~/.claude.json` yourself, with a backup of the file first and without changing anything else in it:
```json
"canvas": {"type": "stdio", "command": "UV", "args": ["run", "--quiet", "--locked", "--script", "/Users/THEM/.claude/mcp-servers/canvas/server.py"], "env": {}}
```

## 7. Finish
Tell them to quit and reopen Claude (or start a new session), then to ask something like "what's due this week on Canvas?" or "find the week 1 lecture slides". The connector shows up as "canvas".
