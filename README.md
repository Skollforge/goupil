<p align="center"><img src="extension/icone.svg" width="96" alt="Goupil logo"></p>

# Goupil

*Version française : [README.fr.md](README.fr.md)*

**Let Claude Code drive your everyday Firefox**: tabs, page reading, clicks,
typing, screenshots, console and network, with the sessions you are already
signed in to. Modelled on the "Claude in Chrome" extension, with the **same
tool names and parameters**.

*Goupil* is the Old French word for "fox".

> Independent project, not affiliated with Anthropic or Mozilla.
> Version 0.1.0: early, but tested end to end.

## How it works

```
Claude Code ──HTTP (MCP)──► Python bridge ◄──WebSocket── Firefox extension
             127.0.0.1:47615/mcp          127.0.0.1:47615/ws
```

- `pont/goupil.py`: the bridge (*pont* means bridge). A stateless MCP
  "streamable HTTP" server for Claude Code plus a WebSocket server for the
  extension, on one port. It only translates; the logic lives in the extension.
- `extension/`: the Firefox extension (Manifest V2, which Mozilla keeps
  supporting: a persistent background page keeps the WebSocket stable).
  - `background.js`: bridge connection, tabs, screenshots, network log.
  - `content.js`: page reading, `ref_N` references, clicks, typing.
- `nixos/module.nix`: a systemd **user** service for the bridge.
- `tests/`: an end-to-end test that behaves like Claude Code.

## Tools

`tabs_context`, `tabs_create`, `tabs_close`, `navigate`, `computer`
(click, type, key, scroll, screenshot, zoom, hover, drag…), `read_page`,
`find`, `form_input`, `get_page_text`, `javascript_tool`,
`read_console_messages`, `read_network_requests`, `resize_window`.

## Safety

- Claude only touches tabs inside the **"Claude" tab group**. To hand it one
  of your tabs, drag the tab into that group.
- **Kill switch**: click the toolbar icon to pause or resume (badge
  ON / OFF / II).
- Everything stays on **127.0.0.1**. No web page can pretend to be the
  extension or Claude Code (`Origin` and `Host` headers are checked).
  Nothing is sent anywhere else; the network log lives in memory only and
  secrets in URLs are masked.

## Known limits (Firefox vs Chrome)

- Firefox gives extensions no equivalent of Chrome's debugger protocol, so
  clicks and keys are **synthesized events** (not `isTrusted`). This works on
  the vast majority of sites, but popups opened by a click may be blocked,
  CSS `:hover` does not apply and search suggestions may not show. Use
  `form_input` for `<select>` lists.
- `javascript_tool` runs in the extension's isolated world (full DOM access,
  immune to the site's CSP). Page variables are under
  `window.wrappedJSObject`. Code run there does not show up in
  `read_console_messages` / `read_network_requests`, and `fetch` needs an
  absolute URL (`location.origin + "/path"`).
- `<iframe>` contents are not explored (main frame only).
- Pages closed to extensions: `about:` pages, `addons.mozilla.org`…

## Install

### 1. The bridge

**NixOS (flake):**

```nix
# flake.nix
inputs.goupil.url = "github:Skollforge/goupil";

# in your NixOS configuration
imports = [ inputs.goupil.nixosModules.default ];
services.goupil.enable = true;
```

**Elsewhere:** Python 3.10+ with `mcp`, `uvicorn`, `starlette` and
`websockets`, then run `python3 pont/goupil.py` (option `--port`, default
47615).

### 2. Register it in Claude Code

```bash
claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp
```

The tools then appear as `mcp__firefox__*` in new sessions.

### 3. The extension

Release Firefox only installs extensions **signed by Mozilla**. Grab the
signed `.xpi` from the [releases](https://github.com/Skollforge/goupil/releases),
or sign your own build (free, "unlisted" channel) with your AMO API keys:

```bash
nix-shell -p web-ext            # or: npm install --global web-ext
read -rsp "JWT issuer: " WEB_EXT_API_KEY; echo
read -rsp "JWT secret: " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

If you sign your own build, change the `id` in `extension/manifest.json`
first (the add-on ID belongs to one AMO account) and bump `version` before
each new signature.

Quick test without signing: `about:debugging` → "This Firefox" → "Load
Temporary Add-on" → `extension/manifest.json` (gone after a restart).

If you change the bridge port, set the same port in the extension options.

## Tests

```bash
python3 -m http.server 47700 --bind 127.0.0.1 -d tests &   # test page
python3 tests/essai.py                                      # bridge running, badge ON
```

## License

[MIT](LICENSE) © 2026 Skollforge
