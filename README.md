<p align="center"><img src="extension/icone.svg" width="96" alt="Goupil logo"></p>

<h1 align="center">Goupil</h1>

<p align="center"><strong>Claude drives your everyday Firefox.</strong></p>

<p align="center">
  <a href="https://addons.mozilla.org/firefox/addon/goupil@skollforge.github.io/"><img alt="Firefox Add-ons" src="https://img.shields.io/amo/v/goupil@skollforge.github.io?label=Firefox%20Add-ons&logo=firefoxbrowser&logoColor=white&color=ff7139"></a>
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=release"></a>
  <img alt="Firefox 140+" src="https://img.shields.io/badge/Firefox-140%2B-blue">
  <img alt="Linux" src="https://img.shields.io/badge/Linux-supported-success?logo=linux&logoColor=white">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
  <a href="https://ko-fi.com/skollforge"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-ff5e5b?logo=kofi&logoColor=white"></a>
</p>

<p align="center"><em>Version française : <a href="README.fr.md">README.fr.md</a></em></p>

Goupil is a Firefox extension that lets **Claude Code** (Anthropic's
assistant) use your Firefox: open tabs, read pages, click, fill in forms,
take screenshots, read the console and the network. With **the sessions you
are already signed in to**, inside a clearly separated "Claude" tab group.
The tools have the **same names and parameters** as those of the official
"Claude in Chrome" extension.

*Goupil* is the Old French word for "fox".

> Independent project, not affiliated with Anthropic or Mozilla.

---

## Contents

- [What works today](#what-works-today)
- [Install in 3 steps](#install-in-3-steps)
- [Am I at risk of being hacked?](#am-i-at-risk-of-being-hacked)
- [What Goupil installs on your computer](#what-goupil-installs-on-your-computer)
- [Manual install](#manual-install) (GPG verification, pipx, NixOS)
- [How it works under the hood](#how-it-works-under-the-hood)
- [Security in detail](#security-in-detail)
- [Tools](#tools) · [Known limits](#known-limits)
- [Troubleshooting](#troubleshooting) · [Uninstall](#uninstall)
- [Privacy](#privacy)
- [Development](#development) · [Support](#support) · [License and credits](#license-and-credits)

---

## What works today

| Platform | State |
|---|---|
| **Linux** + Claude Code | ✅ works (regular Firefox) |
| Firefox as a Snap (Ubuntu) | ✅ tested (Ubuntu 26.04, Firefox 162): direct route through the system, after one click on "Allow" in its window |
| Firefox ESR (Debian) | ✅ tested (Debian 13, Firefox ESR 153): direct route |
| Firefox as a Flatpak | ✅ works, through the local loopback (pairing by code, see below) |
| LibreWolf, Floorp, Zen, Waterfox | ⚠️ supported (the bridge is declared to each one where Goupil is installed), not tested yet |
| Claude Desktop (Linux, app or Flatpak) | ⚠️ registered automatically (chat and Code tab), not tested yet |
| **Windows 10/11** + Claude Code or Claude Desktop | 🧪 experimental (0.6): tested by simulation, not yet on a real machine |
| Firefox for Android | ❌ never: see below |

- Claude only drives Firefox **while Firefox is open**.
- **Why not Android?** Firefox for Android has neither *native messaging*
  nor tab groups, two building blocks Goupil's security relies on. Making
  it work would mean opening security holes: we won't do it.
- Windows: you need **Python 3.8 or newer** from
  [python.org](https://www.python.org/downloads/windows/) (or
  `winget install 9NQ7512CXL7T` then `py install 3`). The Microsoft Store
  Python does not work: it stores its writes in a private copy of the
  registry, which Firefox never sees (the installer refuses it and says so).
- Linux: you need **Python 3.8 or newer**, already present on every mainstream
  Linux distribution (Ubuntu, Fedora, Mint, Debian…).

## Coming next

- [x] Linux
- [ ] Windows
- [ ] macOS
- [ ] Translations
- [ ] Fill the « Claude » group yourself: create it by hand, add many tabs at once, keep it open when empty

## Install in 3 steps

1. **Install the extension** from
   [Firefox Add-ons](https://addons.mozilla.org/firefox/addon/goupil@skollforge.github.io/).
   Its options open by themselves.
2. In the **Settings** tab, click **"Copy the prompt"**, paste it into
   **Claude Code** (or the Code tab of Claude Desktop) and let it work. It downloads the bridge, **checks its
   fingerprint**, then installs it.
3. A small Goupil window opens in Firefox: click **"Allow"**, then accept
   **page reading** when Firefox asks (see [Privacy](#privacy)). Restart
   Claude (or type `/mcp`). The icon's badge turns **ON**. 🦊

**Firefox as a Snap (Ubuntu)?** Before Goupil's window, a **system** window
asks whether Firefox may start "goupil": click **"Allow"** with the mouse
(the Enter key refuses, and the system remembers that refusal; to undo it:
`installer --effacer-refus`, typed by you).

That's it: no administrator password, no key to copy by hand.

**Firefox as a Flatpak (or a Snap the system refused)?** It cannot start the bridge itself, so
Goupil goes through the *local loopback* (127.0.0.1, reachable only from
your own computer): Claude opens a door, the extension knocks on it. The
first time, Claude shows you a 6-digit code: type it in the Firefox window
with an orange **"Firefox · Goupil"** banner. Firefox then shows its own
code: give it to Claude. Nothing to compare by eye. Check that the window
really is a Firefox window (`moz-extension://…` address at the top): a
program imitating it is the only way left to get in between. To see the prompt **before** copying it, expand "See the prompt
before copying it" in the options: it is three ordinary commands, which you
can also [type yourself](#manual-install).

## Am I at risk of being hacked?

The short answer: **Goupil opens no door to the Internet.** Here is what you
need to know, without jargon.

**What is protected**

- 🏠 **Everything stays at home.** Goupil talks to no server of ours
  (there isn't one). Its only outgoing request: when the extension is
  updated and expects a newer bridge, the bridge downloads that exact
  version from GitHub (`raw.githubusercontent.com`, which then sees your IP
  address), checks its fingerprint and replaces itself. You can turn this
  off in the options (“Update the bridge by itself”). Nothing listens on your network:
  a hacker on the Internet or on the café Wi-Fi has nothing to knock on
  (the local loopback, used for a Flatpak or Snap Firefox, is only
  reachable from your own computer).
- 🔑 **Nobody can pretend to be Goupil.** Firefox itself starts the bridge,
  and only for the Goupil extension. A fake program cannot slip in between.
  On the local loopback, the two codes you type do the same job.
- ✋ **Nothing happens without your consent.** The first time a Claude
  client wants to use Firefox, a window asks you "Allow / Refuse". You can
  take that access back at any time in the options.
- 🗂️ **Claude stays in its corner.** It only acts on tabs in the "Claude"
  group. Your other tabs, it doesn't see them. By default its tabs open in
  your window, **in the background**, group collapsed: it never takes the
  tab you are looking at nor the focus (adjustable in the options: separate
  window, minimized or visible). Downside: you see less of what it does;
  expand the group to watch.
- 🚫 **Your sensitive sites stay out of reach.** Add your bank, your taxes,
  your password manager to the *blocked sites*: Goupil reads nothing and
  does nothing there.
- 🔒 **Never any password.** Goupil refuses to type into a password field
  and never shows what is in one.
- ⏸️ **One click to stop everything.** A click on the icon pauses Goupil.
  (During a pairing, it brings the pairing window back instead: refuse
  there, or tick "Paused" in the options.)
- ✅ **Checked code.** The extension is reviewed and signed by Mozilla. The
  bridge is open source, and its fingerprint is engraved in the extension:
  a modified version is refused at install time.

**What nobody can protect you from**

- 🦠 **A virus already installed on your computer.** If it runs under your
  account, it can already read your whole Firefox profile, with or without
  Goupil. Goupil doesn't make things worse, but it doesn't fix them either.
- 🎭 **Pages booby-trapped to fool an AI** (*prompt injection*). A page can
  contain hidden text that tries to give orders to Claude. Keep an eye on
  what Claude does, put your sensitive sites in the blocked sites, and use
  the pause when in doubt.

## What Goupil installs on your computer

In full transparency, here is **everything** the prompt has Claude Code do,
and nothing else:

| What | Where | Why |
|---|---|---|
| `goupil.py`, the bridge (a single Python file, ~1,000 lines, open source) | `~/.local/share/goupil/` | relays Claude's requests to Firefox |
| `goupil-hote`, a 2-line launcher | `~/.local/share/goupil/` | lets Firefox start the bridge |
| `goupil-mcp`, a launcher of a few lines | `~/.local/share/goupil/` | the command given to every Claude (inside a Flatpak, it starts the bridge on the host) |
| `goupil.json`, the declaration to Firefox | `~/.mozilla/native-messaging-hosts/` and `~/.config/mozilla/native-messaging-hosts/` (Waterfox: `~/.waterfox/…`, LibreWolf: `~/.librewolf/…`), only for the browsers where Goupil is installed | tells Firefox: "the Goupil extension, and it alone, may start this program" |
| a `firefox` entry in Claude Code | `~/.claude.json` (via `claude mcp add`, the system's or Claude Desktop's) | tells Claude Code how to reach the bridge |
| a `firefox` entry in Claude Desktop | `claude_desktop_config.json` (only the `firefox` entry is added, nothing else is touched) | same, for the Claude Desktop chat |
| `autorisation`, a random secret | `~/.config/goupil/` (readable by you only) | created when you click "Allow" |
| `boucle`, the pairing secret | `~/.config/goupil/` (readable by you only) | Flatpak/Snap Firefox only, after pairing |

- The bridge is downloaded from **this GitHub repository**, at the tag of
  your extension's version. Claude Code checks its **SHA-256 fingerprint**,
  engraved in the Mozilla-signed extension, **before** running it.
- The bridge uses **only Python's standard library**: no dependency to
  download, no `pip install`.
- No `sudo`, no service running all the time: the bridge only lives while
  Firefox is open (with a Flatpak or Snap Firefox: while Claude Code runs).
- `python3 ~/.local/share/goupil/goupil.py desinstaller` removes everything
  (see [Uninstall](#uninstall)).

### On Windows

Everything lives in **a single folder**, `%LOCALAPPDATA%\Goupil\`: `goupil.py`,
`goupil-hote.bat` (Firefox's launcher, 3 lines), `goupil.json` (the
declaration), the secrets (`autorisation`, `boucle`) and `prise.json` (the port
and key of the current launch, deleted when Firefox closes). Outside of it:

- one registry key, `HKEY_CURRENT_USER\Software\Mozilla\NativeMessagingHosts\goupil`,
  pointing to `goupil.json` (no administrator rights);
- a `firefox` entry in Claude Code (`%USERPROFILE%\.claude.json`) and in each
  Claude Desktop found: `python.exe` + `goupil.py mcp`.

Since Python has no "Unix socket" on Windows, Claude and the bridge talk over
`127.0.0.1`, on a port picked at random each time Firefox starts, with a fresh
key stored in `prise.json`: each side proves to the other that it knows it
before anything else. A program that cannot read that file (another Windows
account) can neither pose as Claude nor make an approval window appear.
If Firefox cannot start the bridge (Microsoft Store Firefox, for instance),
Goupil falls back to the local loopback with pairing codes, as on Linux.

## Manual install

For those who prefer to do everything by hand, or to check before running.

### With the file and its GPG signature

```bash
mkdir -p ~/.local/share/goupil && cd ~/.local/share/goupil
curl -fsSLO https://github.com/Skollforge/goupil/releases/latest/download/goupil.py
curl -fsSLO https://github.com/Skollforge/goupil/releases/latest/download/goupil.py.asc
```

Check the signature with Skollforge's GPG key (file `skollforge.asc` in
this repository; compare its fingerprint:
`CE7C 65E5 7940 1FA0 F2C3  808E 9336 E2F4 D99A 4A91`):

```bash
curl -fsSL https://raw.githubusercontent.com/Skollforge/goupil/main/skollforge.asc | gpg --import
gpg --verify goupil.py.asc goupil.py
```

Then:

```bash
python3 ~/.local/share/goupil/goupil.py installer
```

Click "Allow" in Firefox, restart Claude Code. Without Claude Code (another
MCP client), add `--sans-claude`: the command to declare in your client is
printed.

### With pipx (or uv)

```bash
pipx install git+https://github.com/Skollforge/goupil
goupil installer
```

(`uv tool install git+https://github.com/Skollforge/goupil` works too.)

### NixOS

```nix
# flake.nix
inputs.goupil.url = "github:Skollforge/goupil";

# NixOS configuration (Firefox managed by NixOS: programs.firefox.enable = true)
imports = [ inputs.goupil.nixosModules.default ];
services.goupil.enable = true;   # "goupil" command + declaration to Firefox
```

Then, once: `claude mcp add --scope user firefox -- goupil mcp`.

### Windows (PowerShell)

Replace `<sha256>` with the fingerprint shown under **Troubleshooting** in the
extension's options:

```powershell
$d = Join-Path $env:LOCALAPPDATA 'Goupil'; New-Item -ItemType Directory -Force $d | Out-Null
curl.exe -fsSL -o "$d\goupil.py.new" https://raw.githubusercontent.com/Skollforge/goupil/v0.6.0/pont/goupil.py
(Get-FileHash -Algorithm SHA256 "$d\goupil.py.new").Hash -eq '<sha256>'   # must print True
py -3 "$d\goupil.py.new" installer
```

In an ordinary PowerShell window (not as administrator, not from a Microsoft
Store app), with Python from python.org.

## How it works under the hood

```
Claude Code ──stdio (MCP)──► goupil.py mcp ──Unix socket──► goupil.py hôte ◄──native messaging── Firefox (Goupil)
                               started by Claude Code       $XDG_RUNTIME_DIR/        started by Firefox
                                                            goupil/pont.sock
```

- **Native messaging.** The extension calls
  `runtime.connectNative("goupil")`. Firefox reads
  `~/.mozilla/native-messaging-hosts/goupil.json` (or the XDG copy, read
  first from Firefox 164 on), checks that the extension is listed in
  `allowed_extensions`, then starts `goupil-hote` and talks to it over its
  standard input and output (JSON messages prefixed with their 32-bit
  length). The bridge lives **as long as the connection**: pause, closing
  Firefox or stopping the extension, and Firefox stops it.
- **Firefox Snap (Ubuntu).** The Snap does not start the host itself: it
  goes through the `xdg-desktop-portal` portal ("WebExtensions"), which
  reads the manifest in `~/.mozilla/native-messaging-hosts/` **on the host
  machine** and starts the bridge **outside the sandbox**. The first time,
  the system asks the user and remembers the answer (`webextensions` table
  of the permission store); `goupil.py etat` reports a refusal,
  `installer --effacer-refus` clears it, and only on request.
- **Claude clients in a Flatpak.** The `goupil-mcp` launcher detects the
  sandbox (`/.flatpak-info`): if it may start a program on the host
  (`flatpak-spawn --host`), the bridge runs there, next to Firefox;
  otherwise it runs inside the sandbox and uses the local loopback.
- **Private Unix socket.** The host opens `$XDG_RUNTIME_DIR/goupil/pont.sock`
  (folder `700`, socket `600`, in-memory folder wiped at logout).
  Fallback: `/tmp/goupil-<uid>/`, with an owner check.
  No TCP port on this path. A second Firefox (another profile) finds the
  socket taken and says so (badge **2×**).
- **Local loopback (fallback).** When Firefox cannot start the host
  (Flatpak, Snap), the `goupil.py mcp` started by Claude listens on
  `127.0.0.1:47610` (fallbacks 47611 to 47613; never `0.0.0.0`) and the
  extension connects to it over WebSocket from its background page. A web
  page is refused (`Origin` must be `moz-extension://`). First time: X25519
  key exchange with a commitment (Claude commits to its key before seeing
  Firefox's) and two 6-digit codes derived from the exchange. The user
  **types** Claude's code in Firefox (Firefox then knows it talks to the
  real Claude), then gives Firefox's code to Claude, through the
  `goupil_appairer` tool (Claude then knows a human saw the real Firefox
  window). Three attempts on each side; only then is the shared secret saved
  (`~/.config/goupil/boucle`, `600`, and the extension's storage). After
  that: HMAC challenge-response both ways, bound to the port number (a relay
  on another port is caught), and nothing is accepted from a door that does
  not prove the secret. A man in the middle gets different codes on each
  side (one chance in a million per attempt).
  Limits: the messages after the challenge are not encrypted (reading them
  takes root on this computer), and a program can take the ports to block
  the loopback (denial of service, not takeover).
- **MCP over stdio.** Claude Code starts `goupil.py mcp`, a hand-written
  "stdio" MCP server (standard library only). It speaks **both
  generations** of the protocol: the modern one (2026-07-28, stateless,
  `server/discover` and version in `_meta`) and the older one
  (`initialize`, up to 2025-11-25). Each `tools/call` opens a connection to
  the socket, presents the authorization, then relays the action.
- **Authorization.** Without a valid authorization, the host asks the
  extension to open the "Allow / Refuse" window (2 minutes, closing =
  refusing). Accepted: the host creates `~/.config/goupil/autorisation`
  (256 random bits, `600`), which the relay then presents on every
  connection (constant-time comparison). "Remove Claude's access", in the
  options, deletes it.
- **Allowlist.** The host only relays the 12 known tools. The extension
  only runs code written in `background.js` and `content.js`: no code
  received from outside is ever executed.
- **Fingerprint.** `outils/empreinte.sh` engraves the SHA-256 fingerprint
  of `pont/goupil.py` into `extension/empreinte.js`. The prompt contains
  it, and the tests check that it is up to date. It also carries the
  bridge version the extension expects; if the installed bridge has another
  version, the badge turns **MAJ** (update needed). From 0.6.0 on, an
  older bridge updates itself: it only accepts a newer version, from a
  published tag of this repository, with exactly the fingerprint pinned in
  the Mozilla-signed extension, and never touches a file it did not
  install (symbolic link, Nix or package, folder shared with other
  accounts). The extension can move on without the bridge changing (0.3.1
  used bridge 0.3.0).

## Security in detail

| Threat | Defence |
|---|---|
| An attacker on the network (Internet, public Wi-Fi) | nothing listens on the network: native messaging, or the local loopback 127.0.0.1 (unreachable from another machine) |
| A local program on the loopback port (another app, a Flatpak app) | pairing by two typed codes (X25519) then mutual challenge-response bound to the port: without the secret, it can neither give orders nor pose as Firefox, even by relaying |
| A web page trying to reach the bridge | no HTTP service; loopback: `Origin` other than `moz-extension://` refused (403); a page has access neither to Unix sockets nor to native messaging |
| A fake bridge pretending to be Goupil | Firefox only starts the declared program, and only for the id `goupil@skollforge.github.io` |
| A fake `goupil.py` (hacked repository, tampered download) | SHA-256 fingerprint engraved in the Mozilla-signed extension, checked before launch; GPG-signed release |
| Another Unix account, a container, a Flatpak app | socket in `$XDG_RUNTIME_DIR` (`700`): invisible to them, unless explicitly permitted |
| A program sending arbitrary orders to the bridge | authorization required; only the 12 known tools get through |
| Claude wandering off into your other tabs | "Claude" group only; blocked sites; `navigate` limited to `http(s)://` |
| Typing or reading passwords | refused (`form_input`, `type`, `key`); content shown as `••••` |
| Running arbitrary code in pages | no `javascript_tool` (Mozilla forbids it, and it is exactly what an attacker would want) |
| Secrets in addresses (login tokens, OAuth codes, magic links) | sensitive parameters (`token`, `code`, `session`, `state`…) masked, after `#` too, in every address shown to Claude; network log in memory only, nothing logged for a blocked site |

**Out of reach**: malicious software already running under your account
(it can already read your Firefox profile) and prompt injection (see above).

**Why the secrets are files, not in the system keyring (KWallet, GNOME
Keyring).** It looks safer, but it would not be:

- a keyring does not separate the programs of one user: once it is unlocked
  (usually at login), any program running under your account can read it
  (KWallet's per-app prompt trusts the name the app gives itself)
  ([Secret Service specification](https://specifications.freedesktop.org/secret-service/latest-single/),
  [KDE](https://discuss.kde.org/t/kwallet-security-model-access-control-and-isolation/44925));
- the other copy of the pairing secret lives in the extension's storage, and
  a Firefox extension has no access to the system keyring;
- a program that can read `~/.config/goupil/` can also read your Firefox
  profile (cookies, open sessions), which is worth far more than this secret;
- it would tie Goupil to one desktop, and `goupil.py` uses Python's standard
  library only.

What protects these secrets: `600` permissions (you only) and, if your disk
is encrypted, protection against a stolen computer. Limits: a Flatpak app
granted access to your home folder can read them (and your Firefox profile
with it), and backups of `~/.config` carry them too.

## Tools

| Tool | Role |
|---|---|
| `tabs_context` | lists the tabs in the "Claude" group (creates it if needed) |
| `tabs_create` / `tabs_close` | opens / closes a tab in the group |
| `navigate` | goes to an `http(s)://` address, or `back` / `forward` |
| `computer` | click, double and triple click, right click, typing, keys, scrolling, dragging, hovering, screenshot, zoom, wait |
| `read_page` | the page's accessibility tree, with `ref_N` references |
| `find` | finds elements described in plain language |
| `form_input` | fills in a field, a checkbox, a list |
| `get_page_text` | main text of the page |
| `read_console_messages` | console messages |
| `read_network_requests` | the tab's network requests |
| `resize_window` | resizes the window (only a window holding nothing but Claude's tabs: never yours) |

## Known limits

- Firefox gives extensions no equivalent of Chrome's debugging protocol:
  clicks and keys are **simulated events** (not `isTrusted`). This works on
  the vast majority of sites, but a popup opened by a click may be blocked,
  CSS `:hover` does not apply and search suggestions may not show. Use
  `form_input` for `<select>` lists.
- `<iframe>` contents are not explored (main frame only).
- Pages closed to extensions: `about:` pages, `addons.mozilla.org`…
- Only one Firefox at a time can be driven.

## Troubleshooting

```bash
python3 ~/.local/share/goupil/goupil.py etat
```

shows, line by line, what is in place and what is missing.

| Badge | Meaning | What to do |
|---|---|---|
| **ON** | ready | nothing 🦊 |
| **OFF** | Firefox could not start the bridge | do the install, or restart Firefox right after |
| **II** | paused | click the icon |
| **?** | Claude is here through the local loopback, pairing needed (or in progress) | ask Claude for a Firefox action; during a pairing, a click brings its window back |
| **MAJ** | update needed: the bridge is older than the extension expects | from 0.6.0 it updates itself (at once with a regular Firefox, at the next Claude start with Flatpak/Snap); otherwise copy the prompt from the options into Claude Code again |
| **2×** | another Firefox is already using the bridge | close the other Firefox |

- **Claude Code doesn't see the tools**: open a new session, or type
  `/mcp`. Check with `claude mcp get firefox`.
- **Nothing opens for "Allow"**: restart Firefox, then run
  `python3 ~/.local/share/goupil/goupil.py installer` again.

## Uninstall

```bash
python3 ~/.local/share/goupil/goupil.py desinstaller
```

removes the bridge, the declarations to Firefox, the Claude Code entry and
the secrets in `~/.config/goupil/` (`autorisation`, `boucle`, and those of
older versions), and with a Snap Firefox the system's answer to "may Firefox
start goupil?". Only the extension remains, to be removed in Firefox
(`about:addons`).

On Windows (PowerShell): `py "$env:LOCALAPPDATA\Goupil\goupil.py" desinstaller`
removes the `Goupil` folder, the registry key and the Claude entries.

## Privacy

- The project collects **nothing**: no statistics, no crash reports, no data
  sent to the project. There is no Goupil server.
- The bridge keeps **no log** on disk.
- **Page reading is optional.** Nothing is announced at install time:
  Firefox asks for **website content** and **browsing activity** when you
  connect Claude, with one click in its own question. This data goes to the
  bridge, then to your Claude client, never to the project. Without it,
  Claude can do nothing in Firefox. Withdraw it at any time: Add-ons →
  Goupil → Permissions and data (the options page shows whether it is
  granted).
- Apart from downloading the bridge from GitHub (at install time, then for
  each new version the extension expects, if “Update the bridge by itself”
  is checked: GitHub then sees your IP address), the only thing that leaves your computer is what **Claude reads** in
  a page (text, screenshots): it goes to the AI provider **through your own
  Claude client**, exactly as if you had pasted it there yourself.
- Claude Code keeps in its session history (`~/.claude/projects/`)
  everything Claude reads or types through Goupil: page text, addresses,
  screenshots (about 30 days by default, adjustable with
  `cleanupPeriodDays`).

## Development

Tests run in a throwaway environment: temporary home, headless Firefox with
a fresh profile. Your real installation is not touched.

```bash
nix develop -c tests/lancer.sh
# without Nix: python3, firefox and web-ext in the PATH, then tests/lancer.sh
```

After any change to `pont/goupil.py`: `outils/empreinte.sh`
(the tests remind you if needed).

### Signing your own build

Free, with your AMO API keys:

```bash
nix-shell -p web-ext            # or: npm install --global web-ext
read -rsp "JWT issuer: " WEB_EXT_API_KEY; echo
read -rsp "JWT secret: " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

First change the `id` in `extension/manifest.json` (an ID belongs to a
single AMO account), as well as `ID_EXTENSION` in `pont/goupil.py`.

## Support

Goupil is free. If it saves you time, you can buy me a coffee on
**[Ko-fi](https://ko-fi.com/skollforge)** ☕: it is what keeps these
projects going.

## License and credits

[MIT](LICENSE) © 2026 Skollforge

- Developed by Claude Opus 5.5, Anthropic · under the supervision of
  Skollforge · © Skollforge — vibe coding 2026\*
- 95% vibe coding.
- **Reviewed by**: 6 AI reviewers Claude Opus 5.5, Anthropic (quality, performance,
  security, privileges, privacy, personal data) · Qwen3-Coder, Alibaba, run
  locally · tools Bandit, Ruff, ShellCheck, Semgrep, gitleaks — full review
  of v0.5.1, 12/12/2026: 2 critical or important issues found, 2 fixed.

\* *AI-assisted development, under the supervision of a human who steers,
tests and validates.*
