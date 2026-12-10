<p align="center"><img src="extension/icone.svg" width="96" alt="Logo de Goupil"></p>

<h1 align="center">Goupil</h1>

<p align="center">
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Dernière version" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=version"></a>
  <img alt="Signée par Mozilla" src="https://img.shields.io/badge/sign%C3%A9e%20par-Mozilla-ff7139?logo=firefoxbrowser&logoColor=white">
  <img alt="Firefox 140+" src="https://img.shields.io/badge/Firefox-140%2B-blue">
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
  <a href="https://ko-fi.com/skollforge"><img alt="Soutenir sur Ko-fi" src="https://img.shields.io/badge/Ko--fi-soutenir-ff5e5b?logo=kofi&logoColor=white"></a>
</p>

<p align="center"><em>English version: <a href="README.md">README.md</a></em></p>

**Claude Code pilote ton Firefox de tous les jours** : onglets, lecture de
page, clics, saisie, captures d'écran, console et réseau, avec les sessions
déjà connectées. Sur le modèle de l'extension « Claude in Chrome », avec
**les mêmes noms d'outils et les mêmes paramètres**.

*Goupil*, c'est le renard en ancien français.

> Projet indépendant, non affilié à Anthropic ni à Mozilla.

**✅ L'extension est signée par Mozilla.** Chaque version est livrée avec
un `.xpi` signé via addons.mozilla.org (AMO). Firefox l'installe comme
n'importe quelle extension, sans réglage de développeur. Identifiant :
`goupil@skollforge.github.io`.

**🔐 Verrouillé depuis la 0.2.0** : seul Claude Code (avec son jeton) peut
parler au pont, et le pont et l'extension se prouvent mutuellement leur
identité avant toute chose. Voir [Sécurité](#sécurité).

## À propos : ce qui marche aujourd'hui

| Plateforme | État |
|---|---|
| **Linux** + Claude Code | ✅ fonctionne |
| Claude Desktop (tout système) | ⏳ arrive en 0.3 |
| Windows, macOS | ⚠️ non testés |
| Firefox installé en Flatpak | ⚠️ pas encore pris en charge |
| Firefox pour Android | ❌ non pris en charge |

- Claude ne pilote Firefox **que lorsqu'il est ouvert**.
- **Pourquoi pas Android ?** Firefox pour Android n'a ni native messaging ni
  groupes d'onglets, sur lesquels Goupil s'appuie pour rester verrouillé. Le
  faire marcher obligerait à ouvrir des failles de sécurité : on ne le fera pas.
- **Confidentialité** : Goupil ne collecte rien, pas même les rapports de
  plantage, et n'envoie rien au projet. La seule chose qui quitte ton
  ordinateur, c'est ce que Claude lit dans une page : elle part chez le
  fournisseur de l'IA par ton propre client Claude, exactement comme si tu
  l'y avais collée toi-même.

## Démarrage rapide

1. Lance le pont ([détails](#1-le-pont)). Au premier démarrage, il crée ses
   deux secrets dans `~/.config/goupil/`.
2. Enregistre-le dans Claude Code, avec son jeton :
   ```bash
   claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp \
     --header "Authorization: Bearer $(goupil jeton)"
   ```
3. Télécharge le `.xpi` signé de la
   [dernière version](https://github.com/Skollforge/goupil/releases/latest),
   ouvre-le avec Firefox (ou glisse-le sur une fenêtre Firefox) et clique
   sur **Ajouter**.
4. Appaire l'extension, **une seule fois** : lance `goupil appairer`, colle
   la clé affichée dans les options de Goupil (onglet *Paramètres*), clique
   sur **Appairer**. Le badge passe à **ON**.
5. Demande à Claude Code de faire quelque chose dans Firefox. 🦊

## Fonctionnement

```
Claude Code ──HTTP (MCP) + jeton──► pont Python ◄──WebSocket + preuve mutuelle── extension Firefox
               127.0.0.1:47615/mcp                127.0.0.1:47615/ws
```

- `pont/goupil.py` : le pont et la commande `goupil`. Un serveur MCP
  « streamable HTTP » sans état pour Claude Code et un serveur WebSocket
  pour l'extension, sur un seul port. Il ne fait que traduire ; la logique
  est dans l'extension. Compatible avec le SDK Python MCP 1.x et 2.x.
- `extension/` : l'extension Firefox (Manifest V2, que Mozilla continue de
  prendre en charge : une page de fond permanente garde le WebSocket stable).
  - `background.js` : connexion et authentification avec le pont, onglets,
    captures, journal réseau, sites interdits.
  - `content.js` : lecture de page, références `ref_N`, clics, saisie.
  - `options.html` : onglets *Paramètres*, *À propos*, *Infos*.
- `nixos/module.nix` : un service systemd **utilisateur** durci pour le pont.
- `tests/` : tests de bout en bout qui se comportent comme Claude Code, plus
  une fausse extension et un faux pont qui doivent être éconduits.

### La commande `goupil`

| Commande | Effet |
|---|---|
| `goupil` | lance le pont (ce que fait le service) |
| `goupil appairer` | affiche la clé à coller dans l'extension |
| `goupil jeton` | affiche le jeton de Claude Code |
| `goupil etat` | le pont tourne-t-il ? l'extension est-elle connectée ? |
| `goupil renouveler jeton` / `cle` | remplace un secret (en cas de fuite) |

## Outils

`tabs_context`, `tabs_create`, `tabs_close`, `navigate`, `computer`
(clic, saisie, touches, défilement, capture, zoom, survol, glisser…),
`read_page`, `find`, `form_input`, `get_page_text`, `read_console_messages`,
`read_network_requests`, `resize_window`.

Contrairement à Claude in Chrome, il n'y a **pas de `javascript_tool`** :
exécuter du code venu de l'extérieur, c'est exactement ce que voudrait un
attaquant (lire les cookies, par exemple), et Mozilla l'interdit. Tout ce
que fait Goupil est écrit dans l'extension elle-même.

## Sécurité

- **Claude Code ↔ pont** : `/mcp` exige `Authorization: Bearer <jeton>`
  (256 bits aléatoires dans `~/.config/goupil/jeton`, lisible par toi
  seul). Sans lui : `403`. Les autres programmes, les applis Flatpak (elles
  partagent le réseau de l'ordinateur), les autres comptes et les conteneurs
  sont éconduits.
- **Pont ↔ extension** : à chaque connexion, chacun prouve à l'autre qu'il
  connaît la clé d'appairage (`~/.config/goupil/cle-extension`) par un
  défi-réponse HMAC-SHA256, avec des nombres aléatoires neufs à chaque fois.
  **La clé ne circule jamais.** Une fausse extension est rejetée par le
  pont ; un faux pont (un programme qui prend le port quand le vrai est
  arrêté) est ignoré par l'extension, dont le badge passe au rouge **!!**.
- **Groupe d'onglets « Claude » uniquement** : Claude ne touche qu'aux
  onglets de ce groupe. Pour lui confier un de tes onglets, glisse-le dedans.
- **Sites interdits** (options) : une liste de domaines où Goupil ne lit
  rien et ne fait rien (banque, impôts, gestionnaire de mots de passe…).
- **Mots de passe** : Goupil n'écrit jamais dans un champ de mot de passe
  et n'en montre que `••••`.
- **Pages web uniquement** : `navigate` accepte les adresses `http(s)://`,
  jamais `javascript:`, `file:`, `data:`…
- **Interrupteur** : un clic sur l'icône met en pause ou relance.
- Tout reste sur **127.0.0.1** ; rien n'est envoyé ailleurs. Le journal
  réseau reste en mémoire et les secrets visibles dans les URL sont masqués.

### Ce contre quoi il ne protège pas

- Un programme malveillant **qui tourne déjà sous ton compte, hors bac à
  sable**, peut lire les secrets de ton dossier personnel… mais il peut déjà
  lire directement ton profil Firefox. Goupil n'aggrave pas la situation.
- Les pages visitées peuvent contenir du texte conçu pour tromper un agent
  IA (*injection de prompt*). Garde un œil sur ce que fait Claude, garde le
  groupe « Claude » petit, sers-toi des sites interdits et du bouton pause.

## Limites connues (Firefox face à Chrome)

- Firefox n'offre pas aux extensions l'équivalent du protocole de débogage
  de Chrome : clics et touches sont des **évènements simulés** (pas
  `isTrusted`). Ça marche sur la grande majorité des sites, mais une fenêtre
  ouverte par un clic peut être bloquée, le style CSS `:hover` ne s'applique
  pas et les suggestions de recherche peuvent ne pas s'afficher. Utilise
  `form_input` pour les listes `<select>`.
- Le contenu des `<iframe>` n'est pas exploré (cadre principal seulement).
- Pages fermées aux extensions : pages `about:`, `addons.mozilla.org`…

## Installation

### 1. Le pont

**NixOS (flake) :**

```nix
# flake.nix
inputs.goupil.url = "github:Skollforge/goupil";

# dans ta configuration NixOS
imports = [ inputs.goupil.nixosModules.default ];
services.goupil.enable = true;   # met aussi la commande `goupil` dans le PATH
```

**Ailleurs :** Python 3.10+ avec `mcp` (1.x ou 2.x), `uvicorn`, `starlette`
et `websockets`, puis `python3 pont/goupil.py` (option `--port`, 47615 par
défaut).

### 2. L'enregistrer dans Claude Code

```bash
claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp \
  --header "Authorization: Bearer $(goupil jeton)"
```

Les outils apparaissent ensuite sous la forme `mcp__firefox__*` dans les
nouvelles sessions. Après un `goupil renouveler jeton`, retire l'entrée
(`claude mcp remove firefox`) et ajoute-la de nouveau.

### 3. L'extension

Prends le `.xpi` signé dans les
[releases](https://github.com/Skollforge/goupil/releases), ouvre-le avec
Firefox et clique sur **Ajouter**. Sous NixOS, tu peux aussi l'installer de
façon déclarative avec la politique `ExtensionSettings`
(`installation_mode = "force_installed"`, `install_url` vers le fichier de
la release).

Pour vérifier un fichier téléchargé : c'est une archive zip qui contient
`META-INF/cose.sig` et `META-INF/mozilla.rsa` (la signature de Mozilla), et
Firefox le refuse si un seul octet a été modifié.

Puis appaire-la **une seule fois** : `goupil appairer`, colle la clé dans
les options, **Appairer**.

Si tu changes le port du pont, mets le même dans les options de l'extension.

### Signer ta propre version

Gratuit, avec tes clés d'API AMO :

```bash
nix-shell -p web-ext            # ou : npm install --global web-ext
read -rsp "Émetteur JWT : " WEB_EXT_API_KEY; echo     # -s : saisie masquée
read -rsp "Secret JWT : " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

Change d'abord l'`id` dans `extension/manifest.json` (un identifiant
appartient à un seul compte AMO) et augmente `version` avant chaque
nouvelle signature.

## Tests

Tout tourne dans un environnement jetable (secrets temporaires, port de
test, Firefox sans écran avec un profil neuf) : ton installation réelle
n'est pas touchée.

```bash
nix develop -c tests/lancer.sh
```

## Soutenir

Goupil est gratuit. S'il te fait gagner du temps, tu peux m'offrir un café
sur **[Ko-fi](https://ko-fi.com/skollforge)** ☕ : c'est ce qui fait vivre
ces projets.

## Licence

[MIT](LICENSE) © 2026 Skollforge
