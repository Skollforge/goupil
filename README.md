<p align="center"><img src="extension/icone.svg" width="96" alt="Goupil logo"></p>

<h1 align="center">Goupil</h1>

<p align="center">
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=release"></a>
  <img alt="Signed by Mozilla" src="https://img.shields.io/badge/signed%20by-Mozilla-ff7139?logo=firefoxbrowser&logoColor=white">
  <img alt="Firefox 140+" src="https://img.shields.io/badge/Firefox-140%2B-blue">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
  <a href="https://ko-fi.com/skollforge"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-ff5e5b?logo=kofi&logoColor=white"></a>
</p>

<p align="center"><em>Version française : <a href="README.fr.md">README.fr.md</a></em></p>

**Let Claude Code drive your everyday Firefox**: tabs, page reading, clicks,
typing, screenshots, console and network, with the sessions you are already
signed in to. Modelled on the "Claude in Chrome" extension, with the **same
tool names and parameters**.

*Goupil* is the Old French word for "fox".

> Independent project, not affiliated with Anthropic or Mozilla.

**✅ The extension is signed by Mozilla.** Every release ships a `.xpi`
signed through addons.mozilla.org (AMO). Regular Firefox installs it like
any other add-on, no developer settings needed. Add-on ID:
`goupil@skollforge.github.io`.

**🔐 Locked down since 0.2.0**: only Claude Code (with its token) can talk
to the bridge, and the bridge and the extension prove to each other who they
are before anything happens. See [Security](#security).

## About: what works today

| Platform | State |
|---|---|
| **Linux** + Claude Code | ✅ works |
| Claude Desktop (any OS) | ⏳ coming in 0.3 |
| Windows, macOS | ⚠️ untested |
| Firefox installed as a Flatpak | ⚠️ not supported yet |
| Firefox for Android | ❌ not supported |

- Claude only drives Firefox **while it is open**.
- **Why no Android?** Firefox for Android has neither native messaging nor
  tab groups, which Goupil relies on to stay locked down. Making it work
  would mean opening security holes, so we won't.
- **Privacy**: Goupil collects nothing, not even crash reports, and sends
  nothing to the project. The only thing that leaves your computer is what
  Claude reads in a page, which goes to the AI provider through your own
  Claude client, exactly as if you had pasted it there yourself.

## Quick start

1. Run the bridge ([details](#1-the-bridge)). On first start it creates its
   two secrets in `~/.config/goupil/`.
2. Register it in Claude Code, with its token:
   ```bash
   claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp \
     --header "Authorization: Bearer $(goupil jeton)"
   ```
3. Download the signed `.xpi` from the
   [latest release](https://github.com/Skollforge/goupil/releases/latest),
   open it with Firefox (or drag it onto a Firefox window) and click **Add**.
4. Pair the extension, **once**: run `goupil appairer`, copy the key it
   prints into Goupil's options (*Settings* tab), click **Pair**. The badge
   turns **ON**.
5. Ask Claude Code to do something in Firefox. 🦊

## How it works

```
Claude Code ──HTTP (MCP) + token──► Python bridge ◄──WebSocket + mutual proof── Firefox extension
                127.0.0.1:47615/mcp                 127.0.0.1:47615/ws
```

- `pont/goupil.py`: the bridge (*pont* means bridge) and the `goupil`
  command. A stateless MCP "streamable HTTP" server for Claude Code plus a
  WebSocket server for the extension, on one port. It only translates; the
  logic lives in the extension. Works with the MCP Python SDK 1.x and 2.x.
- `extension/`: the Firefox extension (Manifest V2, which Mozilla keeps
  supporting: a persistent background page keeps the WebSocket stable).
  - `background.js`: bridge connection and authentication, tabs,
    screenshots, network log, blocked sites.
  - `content.js`: page reading, `ref_N` references, clicks, typing.
  - `options.html`: *Settings*, *About*, *Info* tabs.
- `nixos/module.nix`: a hardened systemd **user** service for the bridge.
- `tests/`: end-to-end tests that behave like Claude Code, plus a fake
  extension and a fake bridge that must be turned away.

### The `goupil` command

| Command | What it does |
|---|---|
| `goupil` | runs the bridge (what the service does) |
| `goupil appairer` | prints the pairing key to paste into the extension |
| `goupil jeton` | prints Claude Code's token |
| `goupil etat` | is the bridge running? is the extension connected? |
| `goupil renouveler jeton` / `cle` | replaces a secret (if it leaked) |

## Tools

`tabs_context`, `tabs_create`, `tabs_close`, `navigate`, `computer`
(click, type, key, scroll, screenshot, zoom, hover, drag…), `read_page`,
`find`, `form_input`, `get_page_text`, `read_console_messages`,
`read_network_requests`, `resize_window`.

Unlike Claude in Chrome there is **no `javascript_tool`**: running code
received from outside is exactly what an attacker would want (reading
cookies, for instance), and Mozilla forbids it. Everything Goupil does is
written in the extension itself.

## Security

- **Claude Code ↔ bridge**: `/mcp` requires `Authorization: Bearer <token>`
  (256 random bits in `~/.config/goupil/jeton`, readable by you only).
  Without it: `403`. Other programs, Flatpak apps (they share the host's
  network), other users and containers are turned away.
- **Bridge ↔ extension**: on every connection, both prove they know the
  pairing key (`~/.config/goupil/cle-extension`) with an HMAC-SHA256
  challenge-response, with fresh random numbers each time. **The key never
  travels.** A fake extension is rejected by the bridge; a fake bridge (a
  program grabbing the port while the real one is stopped) is ignored by
  the extension, whose badge turns red **!!**.
- **"Claude" tab group only**: Claude only touches tabs in that group. To
  hand it one of your tabs, drag the tab into the group.
- **Blocked sites** (options): a list of domains where Goupil reads nothing
  and does nothing (your bank, taxes, password manager…).
- **Passwords**: Goupil never types into a password field and only shows
  `••••` for their values.
- **Web pages only**: `navigate` accepts `http(s)://` addresses, never
  `javascript:`, `file:`, `data:`…
- **Kill switch**: click the toolbar icon to pause or resume.
- Everything stays on **127.0.0.1**; nothing is sent anywhere else. The
  network log lives in memory only and secrets in URLs are masked.

### What it does not protect against

- A malicious program **already running under your account, outside any
  sandbox**, can read the secrets in your home folder… but it can already
  read your Firefox profile directly. Goupil does not make that worse.
- Web pages can contain text meant to trick an AI agent (*prompt
  injection*). Keep an eye on what Claude does, keep the "Claude" group
  small, use blocked sites and the pause button.

## Known limits (Firefox vs Chrome)

- Firefox gives extensions no equivalent of Chrome's debugger protocol, so
  clicks and keys are **synthesized events** (not `isTrusted`). This works on
  the vast majority of sites, but popups opened by a click may be blocked,
  CSS `:hover` does not apply and search suggestions may not show. Use
  `form_input` for `<select>` lists.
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
services.goupil.enable = true;   # also puts the `goupil` command in your PATH
```

**Elsewhere:** Python 3.10+ with `mcp` (1.x or 2.x), `uvicorn`, `starlette`
and `websockets`, then run `python3 pont/goupil.py` (option `--port`,
default 47615).

### 2. Register it in Claude Code

```bash
claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp \
  --header "Authorization: Bearer $(goupil jeton)"
```

The tools then appear as `mcp__firefox__*` in new sessions. If you run
`goupil renouveler jeton`, remove the entry (`claude mcp remove firefox`)
and add it again.

### 3. The extension

Grab the signed `.xpi` from the
[releases](https://github.com/Skollforge/goupil/releases), open it with
Firefox and click **Add**. On NixOS you can also install it declaratively
with the `ExtensionSettings` policy (`installation_mode = "force_installed"`,
`install_url` pointing to the release asset).

To check a downloaded file: it is a zip archive containing
`META-INF/cose.sig` and `META-INF/mozilla.rsa` (Mozilla's signature), and
Firefox refuses it if a single byte was changed.

Then pair it **once**: `goupil appairer`, paste the key in the options,
**Pair**.

If you change the bridge port, set the same port in the extension options.

### Signing your own build

Free, with your AMO API keys:

```bash
nix-shell -p web-ext            # or: npm install --global web-ext
read -rsp "JWT issuer: " WEB_EXT_API_KEY; echo
read -rsp "JWT secret: " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

Change the `id` in `extension/manifest.json` first (an add-on ID belongs to
one AMO account) and bump `version` before each new signature.

## Tests

Everything runs in a throwaway setup (temporary secrets, test port,
headless Firefox with a fresh profile): your real installation is not
touched.

```bash
nix develop -c tests/lancer.sh
```

## Support

Goupil is free. If it saves you time, you can buy me a coffee on
**[Ko-fi](https://ko-fi.com/skollforge)** ☕ — it is what keeps these
projects going.

## License

[MIT](LICENSE) © 2026 Skollforge
