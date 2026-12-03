<p align="center"><img src="extension/icone.svg" width="96" alt="Goupil logo"></p>

<h1 align="center">Goupil</h1>

<p align="center">
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=release"></a>
  <img alt="Signed by Mozilla" src="https://img.shields.io/badge/signed%20by-Mozilla-ff7139?logo=firefoxbrowser&logoColor=white">
  <img alt="Firefox 139+" src="https://img.shields.io/badge/Firefox-139%2B-blue">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center"><em>Version française : <a href="README.fr.md">README.fr.md</a></em></p>

**Let Claude Code drive your everyday Firefox**: tabs, page reading, clicks,
typing, screenshots, console and network, with the sessions you are already
signed in to. Modelled on the "Claude in Chrome" extension, with the **same
tool names and parameters**.

*Goupil* is the Old French word for "fox".

> Independent project, not affiliated with Anthropic or Mozilla.
> Version 0.1.0: early, but tested end to end.

**✅ The extension is signed by Mozilla.** Every release ships a `.xpi`
signed through addons.mozilla.org (AMO, "unlisted" channel: Mozilla's
automated validation, then signature; the add-on is not listed in the AMO
catalogue). Regular Firefox installs it like any other add-on, no
developer settings needed. Add-on ID: `goupil@skollforge.github.io`.

## Quick start

1. Run the bridge ([details](#1-the-bridge)).
2. Register it in Claude Code:
   `claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp`
3. Download the signed
   [`goupil-0.1.0.xpi`](https://github.com/Skollforge/goupil/releases/download/v0.1.0/goupil-0.1.0.xpi),
   open it with Firefox (or drag it onto a Firefox window) and click **Add**.
4. Ask Claude Code to do something in Firefox. 🦊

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

### Threat model (read this)

Goupil hands Claude Code your **signed-in browser**. Treat it like giving
someone your keyboard:

- The bridge has **no password**: any program running on your computer can
  reach `127.0.0.1:47615` and drive Firefox. On a personal single-user
  machine this adds little (such a program can already read your Firefox
  profile), but **do not run it on a shared multi-user machine**.
- Another Firefox extension could also connect to the bridge in place of
  Goupil. Only install extensions you trust.
- Web pages you visit can contain text meant to trick an AI agent
  (*prompt injection*). Keep an eye on what Claude does, keep the
  "Claude" group small, and use the pause button.
- A shared secret between the bridge and the extension is planned for a
  future version.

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

Release Firefox only installs extensions **signed by Mozilla**, and
Goupil's are. Grab the signed `.xpi` from the
[releases](https://github.com/Skollforge/goupil/releases), open it with
Firefox and click **Add**. On NixOS you can also install it declaratively
with the `ExtensionSettings` policy (`installation_mode = "force_installed"`,
`install_url` pointing to the release asset).

To check a downloaded file: it is a zip archive containing
`META-INF/cose.sig` and `META-INF/mozilla.rsa` (Mozilla's signature), and
Firefox refuses it if a single byte was changed.

You can also sign your own build (free, "unlisted" channel) with your AMO
API keys:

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
