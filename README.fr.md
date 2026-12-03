<p align="center"><img src="extension/icone.svg" width="96" alt="Logo de Goupil"></p>

<h1 align="center">Goupil</h1>

<p align="center">
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Dernière version" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=version"></a>
  <img alt="Signée par Mozilla" src="https://img.shields.io/badge/sign%C3%A9e%20par-Mozilla-ff7139?logo=firefoxbrowser&logoColor=white">
  <img alt="Firefox 139+" src="https://img.shields.io/badge/Firefox-139%2B-blue">
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
</p>

<p align="center"><em>English version: <a href="README.md">README.md</a></em></p>

**Claude Code pilote ton Firefox de tous les jours** : onglets, lecture de
page, clics, saisie, captures d'écran, console et réseau, avec les sessions
déjà connectées. Sur le modèle de l'extension « Claude in Chrome », avec
**les mêmes noms d'outils et les mêmes paramètres**.

*Goupil*, c'est le renard en ancien français.

> Projet indépendant, non affilié à Anthropic ni à Mozilla.
> Version 0.1.0 : jeune, mais testée de bout en bout.

**✅ L'extension est signée par Mozilla.** Chaque version est livrée avec
un `.xpi` signé via addons.mozilla.org (AMO, canal « unlisted » : validation
automatique par Mozilla, puis signature ; l'extension n'apparaît pas dans
le catalogue AMO). Firefox l'installe comme n'importe quelle extension,
sans réglage de développeur. Identifiant : `goupil@skollforge.github.io`.

## Démarrage rapide

1. Lance le pont ([détails](#1-le-pont)).
2. Enregistre-le dans Claude Code :
   `claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp`
3. Télécharge le fichier signé
   [`goupil-0.1.0.xpi`](https://github.com/Skollforge/goupil/releases/download/v0.1.0/goupil-0.1.0.xpi),
   ouvre-le avec Firefox (ou glisse-le sur une fenêtre Firefox) et clique
   sur **Ajouter**.
4. Demande à Claude Code de faire quelque chose dans Firefox. 🦊

## Fonctionnement

```
Claude Code ──HTTP (MCP)──► pont Python ◄──WebSocket── extension Firefox
             127.0.0.1:47615/mcp        127.0.0.1:47615/ws
```

- `pont/goupil.py` : le pont. Serveur MCP « streamable HTTP » sans état
  pour Claude Code et serveur WebSocket pour l'extension, sur un seul port.
  Il ne fait que traduire ; toute l'intelligence est dans l'extension.
- `extension/` : l'extension Firefox (Manifest V2, que Mozilla garde : page
  de fond permanente = connexion WebSocket stable).
  - `background.js` : connexion au pont, onglets, captures, journal réseau.
  - `content.js` : lecture de la page, références `ref_N`, clics, saisie.
- `nixos/module.nix` : service systemd **utilisateur** pour le pont.
- `tests/` : test de bout en bout qui se comporte comme Claude Code.

## Outils

`tabs_context`, `tabs_create`, `tabs_close`, `navigate`, `computer`
(clic, saisie, touches, défilement, capture, zoom, survol, glisser…),
`read_page`, `find`, `form_input`, `get_page_text`, `javascript_tool`,
`read_console_messages`, `read_network_requests`, `resize_window`.

## Sécurité

- Claude ne touche **qu'aux onglets du groupe « Claude »**. Pour lui confier
  un de tes onglets, glisse-le dans ce groupe.
- **Interrupteur** : un clic sur l'icône met en pause ou relance (badge
  ON / OFF / II).
- Tout reste sur **127.0.0.1**. Aucune page web ne peut se faire passer pour
  l'extension ni pour Claude Code (contrôle des en-têtes `Origin` et `Host`).
  Rien n'est envoyé ailleurs ; le journal réseau reste en mémoire et les
  secrets visibles dans les URL sont masqués.

### Modèle de menace (à lire)

Goupil confie à Claude Code ton **navigateur connecté à tes comptes**.
C'est comme prêter ton clavier :

- Le pont n'a **pas de mot de passe** : tout programme qui tourne sur ton
  ordinateur peut joindre `127.0.0.1:47615` et piloter Firefox. Sur une
  machine personnelle à un seul utilisateur, ça ajoute peu (un tel
  programme peut déjà lire ton profil Firefox), mais **ne l'utilise pas sur
  une machine partagée entre plusieurs utilisateurs**.
- Une autre extension Firefox pourrait aussi se connecter au pont à la
  place de Goupil. N'installe que des extensions de confiance.
- Les pages visitées peuvent contenir du texte conçu pour tromper un agent
  IA (*injection de prompt*). Garde un œil sur ce que fait Claude, garde le
  groupe « Claude » petit et sers-toi du bouton pause.
- Un secret partagé entre le pont et l'extension est prévu dans une
  prochaine version.

## Limites connues (Firefox face à Chrome)

- Firefox n'offre pas aux extensions l'équivalent du protocole de débogage
  de Chrome : clics et touches sont des **évènements simulés** (non
  `isTrusted`). Ça marche sur l'immense majorité des sites, mais les
  pop-up ouvertes par un clic peuvent être bloquées, `:hover` (CSS) ne
  s'applique pas et les suggestions de recherche peuvent ne pas s'afficher.
  Pour les listes `<select>`, utiliser `form_input`.
- `javascript_tool` s'exécute dans le monde isolé de l'extension (accès
  complet au DOM, immunisé contre la CSP des sites). Les variables de la page
  sont dans `window.wrappedJSObject`. Ce code n'apparaît pas dans
  `read_console_messages` / `read_network_requests`, et `fetch` y demande une
  URL complète (`location.origin + "/chemin"`).
- Les `<iframe>` ne sont pas explorées (cadre principal seulement).
- Pages interdites aux extensions : `about:`, `addons.mozilla.org`…

## Installation

### 1. Le pont

**NixOS (flake) :**

```nix
# flake.nix
inputs.goupil.url = "github:Skollforge/goupil";

# dans la configuration NixOS
imports = [ inputs.goupil.nixosModules.default ];
services.goupil.enable = true;
```

**Ailleurs :** Python 3.10+ avec `mcp`, `uvicorn`, `starlette` et
`websockets`, puis `python3 pont/goupil.py` (option `--port`, 47615 par
défaut).

### 2. L'enregistrer dans Claude Code

```bash
claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp
```

Les outils apparaissent alors sous le nom `mcp__firefox__*` dans les
nouvelles sessions.

### 3. L'extension

Firefox « release » n'installe que les extensions **signées par Mozilla**,
et celles de Goupil le sont. Prends le `.xpi` signé dans les
[releases](https://github.com/Skollforge/goupil/releases), ouvre-le avec
Firefox et clique sur **Ajouter**. Sous NixOS, tu peux aussi l'installer de
façon déclarative avec la politique `ExtensionSettings`
(`installation_mode = "force_installed"`, `install_url` vers le fichier de
la release).

Pour vérifier un fichier téléchargé : c'est une archive zip qui contient
`META-INF/cose.sig` et `META-INF/mozilla.rsa` (la signature de Mozilla), et
Firefox le refuse si un seul octet a été modifié.

Tu peux aussi signer ta propre version (gratuit, canal « unlisted ») avec
tes clés d'API AMO :

```bash
nix-shell -p web-ext            # ou : npm install --global web-ext
read -rsp "Émetteur JWT : " WEB_EXT_API_KEY; echo     # -s : saisie masquée
read -rsp "Secret JWT : " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

Pour signer ta propre version, change d'abord l'`id` dans
`extension/manifest.json` (un identifiant appartient à un seul compte AMO)
et augmente `version` avant chaque nouvelle signature.

Test sans signature : `about:debugging` → « Ce Firefox » → « Charger un
module temporaire » → `extension/manifest.json` (disparaît au redémarrage).

Si tu changes le port du pont, mets le même dans les options de l'extension.

## Tests

```bash
python3 -m http.server 47700 --bind 127.0.0.1 -d tests &   # page de test
python3 tests/essai.py                                      # pont lancé, badge ON
```

## Licence

[MIT](LICENSE) © 2026 Skollforge
