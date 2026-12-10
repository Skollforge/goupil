# Goupil 0.3 — cahier des charges

## Problème

En 0.2, brancher Goupil demandait d'installer le pont à la main (Nix, ou
Python + quatre bibliothèques), de le lancer comme service, de copier un
jeton dans Claude Code et une clé d'appairage dans l'extension. Personne
d'autre que l'auteur n'y arrivait. Or relier Firefox à Claude **est** la
raison d'être de l'extension.

## Objectif

Sous Linux, un utilisateur ordinaire relie Goupil à Claude Code en trois
gestes, sans rien installer lui-même, sans droits administrateur, sans rien
recopier :

1. installer l'extension depuis AMO ;
2. cliquer « Copier le prompt » dans les options et le coller dans Claude
   Code, qui fait l'installation ;
3. cliquer « Autoriser » dans Firefox et relancer Claude Code.

Windows, macOS et Claude Desktop (bundle `.mcpb`) viendront ensuite.

## Solutions étudiées

| Solution | Décision |
|---|---|
| **Native messaging + pont installé par Claude Code à partir d'un prompt** | ✅ retenue : rien ne sort du PC, aucun serveur, aucune cible centrale |
| Relais hébergé + connecteur claude.ai | ❌ un serveur central deviendrait la télécommande de tous les navigateurs des utilisateurs (sécurité, RGPD, coût) |
| Firefox piloté par WebDriver BiDi, sans extension | ❌ relance de Firefox avec une option spéciale, plus aucun garde-fou |
| Installation à la main avec pipx / uv | ✅ gardée comme alternative documentée |
| Bundle `.mcpb` (Claude Desktop) | ⏳ plus tard |
| Paquets par distribution | ❌ trop à maintenir |

## Choix techniques

- **Pont sans dépendance** : `pont/goupil.py`, un seul fichier, bibliothèque
  standard de Python 3.8+ (présente partout). Plus de SDK MCP, d'Uvicorn, de
  Starlette ni de websockets.
- **Native messaging** au lieu du WebSocket sur 127.0.0.1 : Firefox lance le
  pont, seulement pour l'extension Goupil. Plus de port, de jeton ni de clé
  d'appairage. Le pont vit tant que la liaison est ouverte.
- **Socket Unix privé** (`$XDG_RUNTIME_DIR/goupil/pont.sock`, dossier `700`)
  entre le relais MCP lancé par Claude Code et l'hôte lancé par Firefox.
- **Accord explicite** : fenêtre « Autoriser / Refuser » dans Firefox au
  premier usage (choix de l'utilisateur : plus simple qu'un code à 6
  chiffres, même sécurité en local). Accord matérialisé par
  `~/.config/goupil/autorisation`, révocable depuis les options.
- **MCP stdio écrit à la main**, compatible avec les deux générations du
  protocole (2026-07-28 sans état, et `initialize` jusqu'à 2025-11-25).
- **Prompt déterministe** : trois commandes fixes (télécharger, vérifier
  l'empreinte, `goupil.py installer`). Claude ne fait que les exécuter ; le
  vrai travail est fait par un script toujours identique.
- **Empreinte SHA-256** du pont gravée dans l'extension signée par Mozilla
  (`outils/empreinte.sh`, contrôlée par les tests). Release GitHub signée GPG
  (clé Skollforge).
- **Transparence** : ce qui est installé, où et pourquoi est écrit sous le
  bouton, dans le README et sur la fiche AMO (programme compagnon déclaré,
  comme l'exige la politique de Mozilla).
- **Firefox Snap** : le manifeste va dans `~/.mozilla/native-messaging-hosts/`
  (lu par le portail), créé même si `~/.mozilla` n'existe pas ; copie dans
  `~/.config/mozilla/native-messaging-hosts/` pour Firefox 164+.

## Hors périmètre (0.3)

Windows, macOS, Claude Desktop, Firefox Flatpak (non testé), l'option
« Claude peut ouvrir Firefox », l'accès distant sur le réseau local (0.4).

## Critères de réussite

- Tests de bout en bout : installation refusée puis acceptée, `etat`,
  protocole MCP (deux générations), droits de la prise et de l'autorisation,
  liste blanche des outils, les 12 outils.
- `claude mcp list` d'un vrai Claude Code affiche « ✔ Connected ».
- Essai sur une VM Linux neuve (Ubuntu avec Firefox Snap) avant d'annoncer
  la version largement.
