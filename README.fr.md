<p align="center"><img src="extension/icone.svg" width="96" alt="Logo de Goupil"></p>

<h1 align="center">Goupil</h1>

<p align="center"><strong>Claude pilote ton Firefox de tous les jours.</strong></p>

<p align="center">
  <a href="https://addons.mozilla.org/firefox/addon/goupil@skollforge.github.io/"><img alt="Firefox Add-ons" src="https://img.shields.io/amo/v/goupil@skollforge.github.io?label=Firefox%20Add-ons&logo=firefoxbrowser&logoColor=white&color=ff7139"></a>
  <a href="https://github.com/Skollforge/goupil/releases/latest"><img alt="Dernière version" src="https://img.shields.io/github/v/release/Skollforge/goupil?label=version"></a>
  <img alt="Firefox 140+" src="https://img.shields.io/badge/Firefox-140%2B-blue">
  <img alt="Linux" src="https://img.shields.io/badge/Linux-pris%20en%20charge-success?logo=linux&logoColor=white">
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
  <a href="https://ko-fi.com/skollforge"><img alt="Soutenir sur Ko-fi" src="https://img.shields.io/badge/Ko--fi-soutenir-ff5e5b?logo=kofi&logoColor=white"></a>
</p>

<p align="center"><em>English version: <a href="README.md">README.md</a></em></p>

Goupil est une extension Firefox qui laisse **Claude Code** (l'assistant
d'Anthropic) utiliser ton Firefox : ouvrir des onglets, lire des pages,
cliquer, remplir des formulaires, prendre des captures d'écran, lire la
console et le réseau. Avec **tes sessions déjà connectées**, dans un groupe
d'onglets « Claude » bien délimité. Les outils portent les **mêmes noms et
paramètres** que ceux de l'extension officielle « Claude in Chrome ».

*Goupil*, c'est le vieux mot français pour « renard ».

> Projet indépendant, non affilié à Anthropic ni à Mozilla.

---

## Sommaire

- [Ce qui marche aujourd'hui](#ce-qui-marche-aujourdhui)
- [Installation en 3 gestes](#installation-en-3-gestes)
- [Est-ce que je risque de me faire pirater ?](#est-ce-que-je-risque-de-me-faire-pirater-)
- [Ce que Goupil installe sur ton ordinateur](#ce-que-goupil-installe-sur-ton-ordinateur)
- [Installation manuelle](#installation-manuelle) (vérification GPG, pipx, NixOS)
- [Fonctionnement technique](#fonctionnement-technique)
- [Sécurité en détail](#sécurité-en-détail)
- [Outils](#outils) · [Limites connues](#limites-connues)
- [Dépannage](#dépannage) · [Désinstaller](#désinstaller)
- [Confidentialité](#confidentialité)
- [Développement](#développement) · [Soutenir](#soutenir) · [Licence et crédits](#licence-et-crédits)

---

## Ce qui marche aujourd'hui

| Plateforme | État |
|---|---|
| **Linux** + Claude Code | ✅ fonctionne (Firefox classique) |
| Firefox en Snap (Ubuntu) | ✅ testé (Ubuntu 26.04, Firefox 162) : trajet direct par le système, après un clic « Autoriser » dans sa fenêtre |
| Firefox ESR (Debian) | ✅ testé (Debian 13, Firefox ESR 153) : trajet direct |
| Firefox en Flatpak | ✅ fonctionne, par la boucle locale (appairage par code, voir plus bas) |
| LibreWolf, Floorp, Zen, Waterfox | ⚠️ pris en charge (le pont est déclaré à chacune où Goupil est installé), pas encore testés |
| Claude Desktop (Linux, appli ou Flatpak) | ⚠️ enregistré automatiquement (conversation et onglet Code), pas encore testé |
| **Windows 10/11** + Claude Code ou Claude Desktop | 🧪 expérimental (0.6) : testé par simulation, pas encore sur une vraie machine |
| Firefox pour Android | ❌ jamais : voir ci-dessous |

- Claude ne pilote Firefox **que lorsque Firefox est ouvert**.
- **Pourquoi pas Android ?** Firefox pour Android n'a ni *native messaging*
  ni groupes d'onglets, deux briques sur lesquelles repose la sécurité de
  Goupil. Le faire marcher obligerait à ouvrir des failles : on ne le fera pas.
- Windows : il faut **Python 3.8 ou plus récent** de
  [python.org](https://www.python.org/downloads/windows/) (ou
  `winget install 9NQ7512CXL7T` puis `py install 3`). Le Python du Microsoft
  Store ne convient pas : il range ses écritures dans une copie privée du
  registre, que Firefox ne voit jamais (l'installation le refuse et le dit).
- Linux : il faut **Python 3.8 ou plus récent**, déjà présent sur toutes les
  distributions Linux grand public (Ubuntu, Fedora, Mint, Debian…).

## La suite

- [x] Linux
- [ ] Windows
- [ ] macOS
- [ ] Traductions
- [ ] Remplir soi-même le groupe « Claude » : le créer à la main, y ajouter plein d'onglets d'un coup, le garder ouvert quand il est vide

## Installation en 3 gestes

1. **Installe l'extension** depuis
   [Firefox Add-ons](https://addons.mozilla.org/firefox/addon/goupil@skollforge.github.io/).
   Ses options s'ouvrent toutes seules.
2. Dans l'onglet **Paramètres**, clique **« Copier le prompt »**, colle-le
   dans **Claude Code** (ou l'onglet Code de Claude Desktop) et laisse-le faire. Il télécharge le pont, **vérifie
   son empreinte**, puis l'installe.
3. Une petite fenêtre Goupil s'ouvre dans Firefox : clique **« Autoriser »**,
   puis accepte la **lecture des pages** quand Firefox la demande (voir
   [Confidentialité](#confidentialité)). Relance Claude (ou tape `/mcp`). Le badge de l'icône passe à **ON**. 🦊

**Firefox en Snap (Ubuntu) ?** Avant la fenêtre de Goupil, une fenêtre du
**système** demande si Firefox peut lancer « goupil » : clique
**« Autoriser »** à la souris (la touche Entrée refuse, et le système retient
ce refus ; pour revenir dessus : `installer --effacer-refus`, à taper toi-même).

C'est tout : pas de mot de passe administrateur, pas de clé à recopier.

**Firefox en Flatpak (ou Snap dont le système a refusé) ?** Il ne peut pas lancer le pont lui-même :
Goupil passe alors par la *boucle locale* (127.0.0.1, joignable seulement
depuis ton propre ordinateur). Claude ouvre une porte, l'extension vient y
frapper. La première fois, Claude t'affiche un code à 6 chiffres : tape-le
dans la fenêtre de Firefox à bandeau orange **« Firefox · Goupil »**.
Firefox affiche alors son propre code : donne-le à Claude. Rien à comparer
à l'œil. Vérifie que la fenêtre est bien une fenêtre de Firefox (adresse
`moz-extension://…` en haut) : un programme qui l'imiterait est le seul
moyen qui reste de s'interposer. Pour voir le prompt **avant** de le copier, déplie « Voir le
prompt » dans les options : ce sont trois commandes ordinaires, que tu peux
aussi [taper toi-même](#installation-manuelle).

## Est-ce que je risque de me faire pirater ?

La réponse courte : **Goupil n'ouvre aucune porte vers Internet.** Voici ce
qu'il faut savoir, sans jargon.

**Ce qui est protégé**

- 🏠 **Tout reste chez toi.** Goupil ne parle à aucun serveur à nous (il
  n'y en a pas). Sa seule requête sortante : quand l'extension est mise à
  jour et attend un pont plus récent, le pont télécharge cette version-là
  sur GitHub (`raw.githubusercontent.com`, qui voit alors ton adresse IP),
  vérifie son empreinte et se remplace. Désactivable dans les options
  (« Mettre à jour le pont tout seul »). Rien n'écoute sur ton
  réseau : un pirate sur Internet ou sur le Wi-Fi du café n'a rien à quoi
  frapper (la boucle locale, utilisée pour un Firefox en Flatpak ou en Snap,
  n'est joignable que depuis ton propre ordinateur).
- 🔑 **Personne ne peut se faire passer pour Goupil.** C'est Firefox
  lui-même qui lance le pont, et seulement pour l'extension Goupil. Un faux
  programme ne peut pas s'interposer. Par la boucle locale, ce sont les deux
  codes que tu tapes qui jouent ce rôle.
- ✋ **Rien ne se fait sans ton accord.** La première fois qu'un client Claude
  veut se servir de Firefox, une fenêtre te demande « Autoriser / Refuser ».
  Tu peux retirer cet accès à tout moment dans les options.
- 🗂️ **Claude reste dans son coin.** Il n'agit que sur les onglets du groupe
  « Claude ». Tes autres onglets, il ne les voit pas. Par défaut, ses
  onglets s'ouvrent dans ta fenêtre, **en arrière-plan**, groupe replié :
  il ne te vole jamais l'onglet affiché ni le focus (réglable dans les
  options : fenêtre à part, réduite ou visible). Revers : tu vois moins ce
  qu'il fait ; déplie le groupe pour regarder.
- 🚫 **Tes sites sensibles restent hors de portée.** Ajoute ta banque, tes
  impôts, ton gestionnaire de mots de passe aux *sites interdits* : Goupil
  n'y lit rien et n'y fait rien.
- 🔒 **Jamais de mot de passe.** Goupil refuse d'écrire dans un champ de mot
  de passe et n'en montre jamais le contenu.
- ⏸️ **Un clic pour tout arrêter.** Un clic sur l'icône met Goupil en pause.
  (Pendant un appairage, il ramène plutôt sa fenêtre : refuse-le là, ou
  coche « En pause » dans les options.)
- ✅ **Du code vérifié.** L'extension est relue et signée par Mozilla. Le pont
  est open source, et son empreinte est gravée dans l'extension : une version
  modifiée est refusée à l'installation.

**Ce contre quoi personne ne peut te protéger**

- 🦠 **Un virus déjà installé sur ton ordinateur.** S'il tourne sous ton
  compte, il peut déjà lire ton profil Firefox tout entier, avec ou sans
  Goupil. Goupil n'aggrave pas la situation, mais il ne la répare pas non
  plus.
- 🎭 **Les pages piégées pour tromper une IA** (*injection de prompt*). Une
  page peut contenir du texte caché qui essaie de donner des ordres à
  Claude. Garde un œil sur ce que fait Claude, mets tes sites sensibles dans
  les sites interdits, et utilise la pause en cas de doute.

## Ce que Goupil installe sur ton ordinateur

En toute transparence, voici **tout** ce que le prompt fait faire à Claude
Code, et rien d'autre :

| Quoi | Où | Pourquoi |
|---|---|---|
| `goupil.py`, le pont (un seul fichier Python, ~1 000 lignes, open source) | `~/.local/share/goupil/` | relaie les demandes de Claude vers Firefox |
| `goupil-hote`, un lanceur de 2 lignes | `~/.local/share/goupil/` | permet à Firefox de lancer le pont |
| `goupil-mcp`, un lanceur de quelques lignes | `~/.local/share/goupil/` | la commande donnée à chaque Claude (dans un Flatpak, il lance le pont sur le système) |
| `goupil.json`, la déclaration à Firefox | `~/.mozilla/native-messaging-hosts/` et `~/.config/mozilla/native-messaging-hosts/` (Waterfox : `~/.waterfox/…`, LibreWolf : `~/.librewolf/…`), seulement pour les navigateurs où Goupil est installé | dit à Firefox : « l'extension Goupil, et elle seule, peut lancer ce programme » |
| une entrée `firefox` dans Claude Code | `~/.claude.json` (via `claude mcp add`, celle du système ou celle de Claude Desktop) | dit à Claude Code comment joindre le pont |
| une entrée `firefox` dans Claude Desktop | `claude_desktop_config.json` (seule l'entrée `firefox` est ajoutée, le reste n'est pas touché) | pareil, pour la conversation de Claude Desktop |
| `autorisation`, un secret aléatoire | `~/.config/goupil/` (lisible par toi seul) | créé quand tu cliques « Autoriser » |
| `boucle`, le secret de l'appairage | `~/.config/goupil/` (lisible par toi seul) | Firefox en Flatpak/Snap seulement, après l'appairage |

- Le pont est téléchargé depuis **ce dépôt GitHub**, à l'étiquette de la
  version de ton extension. Claude Code vérifie son **empreinte SHA-256**,
  gravée dans l'extension signée par Mozilla, **avant** de le lancer.
- Le pont n'utilise **que la bibliothèque standard de Python** : aucune
  dépendance à télécharger, aucun `pip install`.
- Pas de `sudo`, pas de service qui tourne en permanence : le pont ne vit
  que pendant que Firefox est ouvert (Firefox en Flatpak ou en Snap :
  pendant que Claude Code tourne).
- `python3 ~/.local/share/goupil/goupil.py desinstaller` retire tout
  (voir [Désinstaller](#désinstaller)).

### Sous Windows

Tout vit dans **un seul dossier**, `%LOCALAPPDATA%\Goupil\` : `goupil.py`,
`goupil-hote.bat` (le lanceur de Firefox, 3 lignes), `goupil.json` (la
déclaration), les secrets (`autorisation`, `boucle`) et `prise.json` (le port
et la clé du lancement en cours, effacé quand Firefox se ferme). En dehors :

- une clé du registre, `HKEY_CURRENT_USER\Software\Mozilla\NativeMessagingHosts\goupil`,
  qui désigne `goupil.json` (pas de droits administrateur) ;
- une entrée `firefox` dans Claude Code (`%USERPROFILE%\.claude.json`) et dans
  chaque Claude Desktop trouvé : `python.exe` + `goupil.py mcp`.

Python n'ayant pas de « socket Unix » sous Windows, Claude et le pont se
parlent sur `127.0.0.1`, sur un port tiré au hasard à chaque lancement de
Firefox, avec une clé neuve rangée dans `prise.json` : chacun prouve à l'autre
qu'il la connaît avant tout échange. Un programme qui ne peut pas lire ce
fichier (un autre compte Windows) ne peut ni se faire passer pour Claude, ni
faire apparaître une fenêtre d'accord. Si Firefox ne peut pas lancer le pont
(Firefox du Microsoft Store, par exemple), Goupil passe par la boucle locale et
ses codes d'appairage, comme sous Linux.

## Installation manuelle

Pour qui préfère tout faire à la main, ou vérifier avant de lancer.

### Avec le fichier et sa signature GPG

```bash
mkdir -p ~/.local/share/goupil && cd ~/.local/share/goupil
curl -fsSLO https://github.com/Skollforge/goupil/releases/latest/download/goupil.py
curl -fsSLO https://github.com/Skollforge/goupil/releases/latest/download/goupil.py.asc
```

Vérifie la signature avec la clé GPG de Skollforge (fichier `skollforge.asc`
de ce dépôt ; compare son empreinte :
`CE7C 65E5 7940 1FA0 F2C3  808E 9336 E2F4 D99A 4A91`) :

```bash
curl -fsSL https://raw.githubusercontent.com/Skollforge/goupil/main/skollforge.asc | gpg --import
gpg --verify goupil.py.asc goupil.py
```

Puis :

```bash
python3 ~/.local/share/goupil/goupil.py installer
```

Clique « Autoriser » dans Firefox, relance Claude Code. Sans Claude Code
(autre client MCP), ajoute `--sans-claude` : la commande à déclarer dans ton
client s'affiche.

### Avec pipx (ou uv)

```bash
pipx install git+https://github.com/Skollforge/goupil
goupil installer
```

(`uv tool install git+https://github.com/Skollforge/goupil` marche aussi.)

### NixOS

```nix
# flake.nix
inputs.goupil.url = "github:Skollforge/goupil";

# configuration NixOS (Firefox géré par NixOS : programs.firefox.enable = true)
imports = [ inputs.goupil.nixosModules.default ];
services.goupil.enable = true;   # commande « goupil » + déclaration à Firefox
```

Puis, une fois : `claude mcp add --scope user firefox -- goupil mcp`.

### Windows (PowerShell)

Remplace `<sha256>` par l'empreinte affichée sous **Dépannage** dans les
options de l'extension :

```powershell
$d = Join-Path $env:LOCALAPPDATA 'Goupil'; New-Item -ItemType Directory -Force $d | Out-Null
curl.exe -fsSL -o "$d\goupil.py.new" https://raw.githubusercontent.com/Skollforge/goupil/v0.6.0/pont/goupil.py
(Get-FileHash -Algorithm SHA256 "$d\goupil.py.new").Hash -eq '<sha256>'   # doit afficher True
py -3 "$d\goupil.py.new" installer
```

Dans un PowerShell ordinaire (pas en administrateur, pas depuis une appli du
Microsoft Store), avec le Python de python.org.

## Fonctionnement technique

```
Claude Code ──stdio (MCP)──► goupil.py mcp ──socket Unix──► goupil.py hôte ◄──native messaging── Firefox (Goupil)
                               lancé par Claude Code        $XDG_RUNTIME_DIR/        lancé par Firefox
                                                            goupil/pont.sock
```

- **Native messaging.** L'extension appelle
  `runtime.connectNative("goupil")`. Firefox lit
  `~/.mozilla/native-messaging-hosts/goupil.json` (ou la copie XDG, lue en
  priorité à partir de Firefox 164), vérifie que l'extension figure dans
  `allowed_extensions`, puis lance `goupil-hote` et lui parle par son entrée
  et sa sortie standard (messages JSON précédés de leur longueur sur
  32 bits). Le pont vit **aussi longtemps que la liaison** : pause, fermeture
  de Firefox ou arrêt de l'extension, et Firefox l'arrête.
- **Firefox Snap (Ubuntu).** Le Snap ne lance pas l'hôte lui-même : il
  passe par le portail `xdg-desktop-portal` (« WebExtensions »), qui lit le
  manifeste dans `~/.mozilla/native-messaging-hosts/` **sur la machine** et
  lance le pont **hors du bac à sable**. La première fois, le système
  demande l'accord de l'utilisateur et retient sa réponse (table
  `webextensions` du magasin de permissions) ; `goupil.py etat` signale un
  refus, `installer --effacer-refus` l'efface, et seulement sur demande.
- **Clients Claude en Flatpak.** Le lanceur `goupil-mcp` détecte le bac à
  sable (`/.flatpak-info`) : s'il a le droit de lancer un programme sur le
  système (`flatpak-spawn --host`), le pont y tourne, à côté de Firefox ;
  sinon il tourne dans le bac à sable et passe par la boucle locale.
- **Socket Unix privé.** L'hôte ouvre `$XDG_RUNTIME_DIR/goupil/pont.sock`
  (dossier `700`, socket `600`, dossier en mémoire vidé à la déconnexion).
  Repli : `/tmp/goupil-<uid>/`, avec vérification du propriétaire.
  Aucun port TCP sur ce trajet. Un second Firefox (autre profil) trouve la
  prise occupée et l'indique (badge **2×**).
- **Boucle locale (secours).** Quand Firefox ne peut pas lancer l'hôte
  (Flatpak, Snap), le `goupil.py mcp` lancé par Claude écoute sur
  `127.0.0.1:47610` (repli 47611 à 47613 ; jamais `0.0.0.0`) et l'extension
  s'y branche en WebSocket depuis sa page de fond. Une page web est refusée
  (`Origin` doit être `moz-extension://`). La première fois : échange de
  clés X25519 avec engagement (Claude s'engage sur sa clé avant de voir celle
  de Firefox) et deux codes à 6 chiffres tirés de l'échange. L'utilisateur
  **tape** le code de Claude dans Firefox (Firefox sait alors qu'il parle au
  vrai Claude), puis donne celui de Firefox à Claude, par l'outil
  `goupil_appairer` (Claude sait alors qu'un humain a vu la vraie fenêtre de
  Firefox). Trois essais de chaque côté ; ce n'est qu'alors que le secret
  commun est enregistré (`~/.config/goupil/boucle`, `600`, et le stockage de
  l'extension). Ensuite : défi-réponse HMAC dans les deux sens, lié au numéro
  du port (un relais posé sur un autre port est démasqué), et rien n'est
  accepté d'une porte qui ne prouve pas le secret. Un intermédiaire obtient
  des codes différents de chaque côté (une chance sur un million par essai).
  Limites : les messages après le défi ne sont pas chiffrés (les lire
  demande d'être root sur cet ordinateur), et un programme peut prendre les
  ports pour bloquer la boucle (déni de service, pas prise de contrôle).
- **MCP en stdio.** Claude Code lance `goupil.py mcp`, un serveur MCP
  « stdio » écrit à la main (bibliothèque standard seule). Il parle les
  **deux générations** du protocole : la moderne (2026-07-28, sans état,
  `server/discover` et version dans `_meta`) et l'ancienne (`initialize`,
  jusqu'à 2025-11-25). Chaque `tools/call` ouvre une connexion à la prise,
  se présente avec l'autorisation, puis relaie l'action.
- **Autorisation.** Sans autorisation valable, l'hôte demande à l'extension
  d'ouvrir la fenêtre « Autoriser / Refuser » (2 minutes, fermer = refuser).
  Accepté : l'hôte crée `~/.config/goupil/autorisation` (256 bits aléatoires,
  `600`), que le relais présente ensuite à chaque connexion (comparaison en
  temps constant). « Retirer l'accès de Claude », dans les options, l'efface.
- **Liste blanche.** L'hôte ne relaie que les 12 outils connus. L'extension
  n'exécute que du code écrit dans `background.js` et `content.js` : aucun
  code reçu de l'extérieur n'est jamais exécuté.
- **Empreinte.** `outils/empreinte.sh` grave l'empreinte SHA-256 de
  `pont/goupil.py` dans `extension/empreinte.js`. Le prompt la contient, et
  les tests vérifient qu'elle est à jour. Elle porte aussi la version du
  pont attendue ; si le pont installé est d'une autre version, le badge
  passe à **MAJ**. À partir de la 0.6.0, un pont plus ancien se met à jour
  tout seul : seulement vers une version plus récente, prise sur une
  étiquette publiée de ce dépôt, avec exactement l'empreinte épinglée dans
  l'extension signée par Mozilla, et jamais dans un fichier qu'il n'a pas
  installé (lien symbolique, Nix ou paquet, dossier partagé avec d'autres
  comptes). L'extension peut avancer sans que le pont change (la 0.3.1
  utilisait le pont 0.3.0).

## Sécurité en détail

| Menace | Parade |
|---|---|
| Un attaquant sur le réseau (Internet, Wi-Fi public) | rien n'écoute sur le réseau : native messaging, ou boucle locale 127.0.0.1 (injoignable depuis une autre machine) |
| Un programme local sur le port de la boucle (autre appli, appli Flatpak) | appairage par deux codes tapés (X25519) puis défi-réponse dans les deux sens, lié au port : sans le secret, il ne peut ni donner d'ordres ni se faire passer pour Firefox, même en relayant |
| Une page web qui essaie de joindre le pont | aucun service HTTP ; boucle : `Origin` autre que `moz-extension://` refusée (403) ; une page n'accède ni aux sockets Unix ni au native messaging |
| Un faux pont qui se fait passer pour Goupil | Firefox ne lance que le programme déclaré, et seulement pour l'id `goupil@skollforge.github.io` |
| Un faux `goupil.py` (dépôt piraté, téléchargement altéré) | empreinte SHA-256 gravée dans l'extension signée par Mozilla, vérifiée avant le lancement ; release signée GPG |
| Un autre compte Unix, un conteneur, une appli Flatpak | socket dans `$XDG_RUNTIME_DIR` (`700`) : invisible pour eux, sauf permission explicite |
| Un programme qui envoie des ordres arbitraires au pont | autorisation exigée ; seuls les 12 outils connus passent |
| Claude qui s'égare sur tes autres onglets | seulement le groupe « Claude » ; sites interdits ; `navigate` limité à `http(s)://` |
| Saisie ou lecture de mots de passe | refusées (`form_input`, `type`, `key`) ; contenu affiché `••••` |
| Exécution de code arbitraire dans les pages | pas de `javascript_tool` (Mozilla l'interdit, et c'est exactement ce que voudrait un attaquant) |
| Secrets dans les adresses (jetons de connexion, codes OAuth, liens magiques) | paramètres sensibles (`token`, `code`, `session`, `state`…) masqués, y compris après `#`, dans toutes les adresses montrées à Claude ; journal réseau en mémoire seulement, rien noté pour un site interdit |

**Hors de portée** : un logiciel malveillant qui tourne déjà sous ton compte
(il lit déjà ton profil Firefox) et l'injection de prompt (voir plus haut).

**Pourquoi les secrets sont des fichiers, et pas dans le trousseau du système
(KWallet, GNOME Keyring).** Ça a l'air plus sûr, mais ça ne le serait pas :

- un trousseau ne sépare pas les programmes d'un même utilisateur : une fois
  ouvert (en général dès la connexion), tout programme lancé sous ton compte
  peut le lire (l'invite par appli de KWallet croit le nom que l'appli se
  donne)
  ([spécification Secret Service](https://specifications.freedesktop.org/secret-service/latest-single/),
  [KDE](https://discuss.kde.org/t/kwallet-security-model-access-control-and-isolation/44925)) ;
- l'autre copie du secret d'appairage est dans le stockage de l'extension, et
  une extension Firefox n'a pas accès au trousseau du système ;
- un programme qui lit `~/.config/goupil/` lit aussi ton profil Firefox
  (cookies, sessions ouvertes), qui vaut bien plus que ce secret ;
- ça lierait Goupil à un seul bureau, et `goupil.py` n'utilise que la
  bibliothèque standard de Python.

Ce qui protège ces secrets : les droits `600` (toi seul) et, si ton disque
est chiffré, la protection contre un ordinateur volé. Limites : une appli
Flatpak à qui on a donné accès à ton dossier perso peut les lire (et ton
profil Firefox avec), et les sauvegardes de `~/.config` les emportent aussi.

## Outils

| Outil | Rôle |
|---|---|
| `tabs_context` | liste les onglets du groupe « Claude » (le crée si besoin) |
| `tabs_create` / `tabs_close` | ouvre / ferme un onglet dans le groupe |
| `navigate` | va à une adresse `http(s)://`, ou `back` / `forward` |
| `computer` | clic, double et triple clic, clic droit, saisie, touches, défilement, glisser, survol, capture, zoom, attente |
| `read_page` | arbre d'accessibilité de la page, avec des références `ref_N` |
| `find` | trouve des éléments décrits en langage courant |
| `form_input` | remplit un champ, une case, une liste |
| `get_page_text` | texte principal de la page |
| `read_console_messages` | messages de la console |
| `read_network_requests` | requêtes réseau de l'onglet |
| `resize_window` | redimensionne la fenêtre (seulement une fenêtre qui ne contient que des onglets de Claude : jamais la tienne) |

## Limites connues

- Firefox n'offre pas aux extensions l'équivalent du protocole de débogage
  de Chrome : clics et touches sont des **évènements simulés** (pas
  `isTrusted`). Ça marche sur la grande majorité des sites, mais une fenêtre
  ouverte par un clic peut être bloquée, le style CSS `:hover` ne s'applique
  pas et les suggestions de recherche peuvent ne pas s'afficher. Utilise
  `form_input` pour les listes `<select>`.
- Le contenu des `<iframe>` n'est pas exploré (cadre principal seulement).
- Pages fermées aux extensions : pages `about:`, `addons.mozilla.org`…
- Un seul Firefox à la fois peut être piloté.

## Dépannage

```bash
python3 ~/.local/share/goupil/goupil.py etat
```

affiche, ligne par ligne, ce qui est en place et ce qui manque.

| Badge | Signification | Que faire |
|---|---|---|
| **ON** | prêt | rien 🦊 |
| **OFF** | Firefox n'a pas pu lancer le pont | faire l'installation, ou redémarrer Firefox juste après |
| **II** | en pause | clic sur l'icône |
| **?** | Claude est là par la boucle locale, appairage à faire (ou en cours) | demander à Claude une action dans Firefox ; pendant un appairage, un clic ramène sa fenêtre |
| **MAJ** | le pont est plus ancien que celui qu'attend l'extension | à partir de la 0.6.0, il se met à jour tout seul (aussitôt avec un Firefox ordinaire, au prochain lancement de Claude avec Flatpak/Snap) ; sinon recopier le prompt des options dans Claude Code |
| **2×** | un autre Firefox utilise déjà le pont | fermer l'autre Firefox |

- **Claude Code ne voit pas les outils** : ouvre une nouvelle session, ou
  tape `/mcp`. Vérifie avec `claude mcp get firefox`.
- **Rien ne s'ouvre pour « Autoriser »** : redémarre Firefox, puis relance
  `python3 ~/.local/share/goupil/goupil.py installer`.

## Désinstaller

```bash
python3 ~/.local/share/goupil/goupil.py desinstaller
```

retire le pont, les déclarations à Firefox, l'entrée de Claude Code et
les secrets de `~/.config/goupil/` (`autorisation`, `boucle`, et ceux des
anciennes versions), et avec un Firefox Snap la réponse du système à « Firefox
peut-il lancer goupil ? ». Il ne reste que l'extension, à retirer dans Firefox
(`about:addons`).

Sous Windows (PowerShell) : `py "$env:LOCALAPPDATA\Goupil\goupil.py" desinstaller`
retire le dossier `Goupil`, la clé du registre et les entrées de Claude.

## Confidentialité

- Le projet ne collecte **rien** : pas de statistiques, pas de rapports de
  plantage, aucune donnée envoyée au projet. Il n'y a pas de serveur Goupil.
- Le pont ne garde **aucun journal** sur le disque.
- **La lecture des pages est facultative.** Rien n'est annoncé à
  l'installation : Firefox te demande le **contenu des sites** et
  l'**activité de navigation** quand tu branches Claude, d'un clic dans sa
  propre question. Ces données vont au pont, puis à ton client Claude, jamais
  au projet. Sans elles, Claude ne peut rien faire dans Firefox. Tu peux les
  retirer à tout moment : Modules complémentaires → Goupil → Permissions et
  données (les options indiquent si elles sont accordées).
- À part le téléchargement du pont depuis GitHub (à l'installation, puis
  à chaque nouvelle version attendue par l'extension, si « Mettre à jour le
  pont tout seul » est cochée : GitHub voit alors ton adresse IP), la seule chose qui quitte ton ordinateur, c'est ce que **Claude lit** dans
  une page (texte, captures d'écran) : elle part chez le fournisseur de l'IA
  **par ton propre client Claude**, exactement comme si tu l'y avais collée
  toi-même.
- Claude Code garde dans l'historique de ses sessions (`~/.claude/projects/`)
  tout ce que Claude lit ou tape par Goupil : texte des pages, adresses,
  captures (environ 30 jours par défaut, réglable par `cleanupPeriodDays`).

## Développement

Les tests tournent dans un environnement jetable : maison temporaire,
Firefox sans écran avec un profil neuf. Ta vraie installation n'est pas
touchée.

```bash
nix develop -c tests/lancer.sh
# sans Nix : python3, firefox et web-ext dans le PATH, puis tests/lancer.sh
```

Après toute modification de `pont/goupil.py` : `outils/empreinte.sh`
(les tests le rappellent si besoin).

### Signer ta propre version

Gratuit, avec tes clés d'API AMO :

```bash
nix-shell -p web-ext            # ou : npm install --global web-ext
read -rsp "JWT issuer : " WEB_EXT_API_KEY; echo
read -rsp "JWT secret : " WEB_EXT_API_SECRET; echo
export WEB_EXT_API_KEY WEB_EXT_API_SECRET
web-ext sign --source-dir extension --artifacts-dir signe --channel unlisted
```

Change d'abord l'`id` dans `extension/manifest.json` (un identifiant
appartient à un seul compte AMO), ainsi que `ID_EXTENSION` dans
`pont/goupil.py`.

## Soutenir

Goupil est gratuit. S'il te fait gagner du temps, tu peux m'offrir un café
sur **[Ko-fi](https://ko-fi.com/skollforge)** ☕ : c'est ce qui fait vivre ces
projets.

## Licence et crédits

[MIT](LICENSE) © 2026 Skollforge

- Développé par Claude Opus 5.5, Anthropic · sous la supervision de
  Skollforge · © Skollforge — vibe coding 2026\*
- 95 % vibe coding.
- **Relu par** : 6 relecteurs IA Claude Opus 5.5, Anthropic (qualité, performance,
  sécurité, privilèges, confidentialité, infos personnelles) · Qwen3-Coder,
  Alibaba, en local · outils Bandit, Ruff, ShellCheck, Semgrep, gitleaks —
  relecture complète de la v0.5.1, 12/12/2026 : 2 problèmes critiques ou
  importants trouvés, 2 corrigés.

\* *Développement assisté par IA, sous la supervision d'un humain qui
oriente, teste et valide.*
