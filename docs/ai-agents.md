# Drive TouchDesigner with Claude

Derivative has an official MCP server, [TDMCP](https://github.com/TouchDesigner/TDMCP) (beta).
It lets Claude Code, Codex, Cursor and others build and edit your network live.
It works on Linux too, with two settings to change.

## What you need

- TouchDesigner 2025.33230 or newer
- The `proton11` runner: `touchdesigner install --runner proton11`. Not tested on Soda yet, tell us if you try.
- An agent on the Linux side, like Claude Code. Nothing to install in Wine.

## Setup

1. Download `tdmcp.tox` from the [releases](https://github.com/TouchDesigner/TDMCP/releases) and
   drag it into your project. Or load it from the Textport:

   ```python
   op('/').loadTox('Z:/home/you/Downloads/tdmcp.tox')
   ```

2. On the **Tune** page, turn on **Inline Images**.
3. On the **MCP** page, turn on **Active**.
4. Still on the MCP page, keep **Install Scope** on **Local** and pulse **Install Skills**.
5. Open a terminal in your project folder and run the **Add MCP** command. For Claude Code:

   ```bash
   claude mcp add --transport http --scope local touchdesigner http://127.0.0.1:13316/mcp
   ```

6. Sign in. Your browser opens, then click **Allow full control** in TouchDesigner:

   ```bash
   claude mcp login touchdesigner
   ```

Then start `claude` in the same folder and try: *"Create a noise TOP, blur it, end with a null and show me the result."*

## Why these settings

- **Inline Images**: without it, the agent gets a `C:/users/steamuser/...` path for its captures and
  can't open them.
- **Local scope for skills**: user scope installs them in the Wine home, where your agent never looks.

## Good to know

- The agent can run Python in TouchDesigner, and Wine sees your whole disk as `Z:`. So it can reach
  your files. Work on a copy if the project matters.
- "getaddrinfo failed" on Install Skills: just pulse it again.

## Tested

TDMCP 1.1.64, TouchDesigner 2025.33230, `proton11`, RTX 3070, KWin on Wayland.

I followed this page from start to finish: `.tox` dragged from Dolphin, skills installed, sign-in
through Firefox, then Claude Code built the example above and saw the result. All 26 tools work too.
