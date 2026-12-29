## Apps and online tools (MCP: Notion, Canva, Linear, GitHub, Home Assistant, ...)
Hearth speaks MCP himself now, so every brain (your LAN servers or Claude) can use these tools. Nothing is on until you connect it.
- Say **"what tools can you use?"** for the list, then **"connect Notion"** (or Linear, Canva, Figma, Airtable, ClickUp, Dropbox, ...).
  A sign-in link appears on screen; approve it and the tools are there. The sign-in is kept in `data/mcp-tokens.json` (private).
  The sign-in comes back to `https://hearth.example.com/oauth/mcp` on the hub, or `http://127.0.0.1:4700/oauth/mcp` on the Mac.
- **GitHub, Stripe, Hugging Face** want a token instead. Type it into `config.json` yourself:
  `"mcp": {"servers": {"github": {"token": "<your token>"}}}`, then restart and say "connect GitHub".
- **Home Assistant's own MCP server**: in Home Assistant, Settings → Devices & services → Add integration → **Model Context Protocol Server**.
  Then say "connect Home Assistant tools". It uses the same token as the Home Assistant section. Locks, doors, the garage and the alarm still
  go only through the ask-first control.
- **Your own LAN servers** (anything that speaks MCP over HTTP): `sudo ./deploy/setup.sh connection` asks for a name, the
  address and the token (hidden), tries the server, then saves it (1.29.0). By hand it is
  `"mcp": {"servers": {"myserver": {"url": "http://192.168.1.x:port/mcp", "token": "..."}}}`.
  A server with many tools is not shown to the brain tool by tool: give it `"words"` (a regex; a question with one of them
  brings its tools along) and `"expose"` (the few tools to show directly). `"page"` and `"links_from"` turn links the server
  makes for itself into the address people open. In a family, each person's switch for it is on the Settings page.
- **God's Eye View** (a live 3D globe of flights, ships, satellites, earthquakes, fires; its own project, run on a machine
  of yours): name the connection `gods_eye` and the words, the tools to show and the page come with it.
  "Any earthquakes today?", "what's flying over us?", "show me Springfield on the globe".
- **Find more**: "find me a tool for invoicing" searches the official MCP registry; "install the first one" always asks first
  (a package result runs on this machine through npx or uvx, so Node or uv must be installed for those).
- Anything an MCP tool would send, post, pay for or delete stops and asks "Shall I go ahead?", same as the rest of Hearth.
- Big servers (more than 12 tools) are not all handed to the brain at once; it looks them up when you name the app. Tune with
  `"mcp": {"per_server": 12, "max_exposed": 40}`.

## Missions and the Builder (OpenCode)
- **"Run the fleet on launching a coffee blog"**: three workers (SCOUT research, FORGE a draft, SAGE a critique) on your own brain.
  The report lands in the galaxy under **missions**. Works with nothing extra installed.
- **"Build me a chore chart app"**: a single-file web app. Works without OpenCode (the brain writes it in one go); better with it.
- **"Build me a 3D star map of my notes"**: the full Builder, multi-file, tested in a hidden browser before you see it. Needs OpenCode:
  - Mac: `npm install -g opencode-ai` (Node 22 from `brew install node@22`).
  - Hub VM: `sudo npm install -g opencode-ai` (the installer adds Node), plus `--with-chromium` for the browser test.
- OpenCode runs on your LAN brain (`"missions": {"brain": "network"}`), only inside `data/missions/<id>/`, with no shell and no access to
  other folders. Built apps open at `/mission_app/<id>/index.html`, sandboxed so they can't touch Hearth.
- "How are the missions going?", "stand down".

## Website teardowns (REA)
- **"Reverse engineer igloo dot inc"**: Hearth opens the site in a clean, throwaway browser, REA captures how it is built while he scrolls,
  and your brain writes an evidence-cited note into the galaxy under **teardowns**. Add "and build me my own version" to have the
  Builder make an original app with the same techniques.
- Setup once, in the Hearth folder: `python3 setup_rea.py` (Mac) or `sudo -u hearth-hub python3 setup_rea.py` (hub). It needs Node 22.19+
  and Chrome or Chromium, installs REA (pinned) into `~/.jarvis-tools/rea`, and checks OpenCode.
- Websites only. On the hub the browser runs headless (there is no screen); "this tab" works only on the Mac.
