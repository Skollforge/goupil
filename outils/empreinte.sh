#!/usr/bin/env bash
# =============================================================================
#  empreinte.sh — grave l'empreinte SHA-256 de pont/goupil.py dans
#  l'extension (extension/empreinte.js).
#
#  Pourquoi : quand l'utilisateur clique « Copier le prompt », l'extension donne à
#  Claude Code l'adresse de goupil.py ET son empreinte. Claude Code vérifie
#  l'empreinte avant de lancer le fichier. L'extension étant signée par
#  Mozilla, personne ne peut changer cette empreinte : un goupil.py modifié
#  (piraté sur GitHub, intercepté en route) est refusé.
#
#  À lancer après chaque modification de pont/goupil.py (les tests vérifient
#  que l'empreinte est à jour).
# =============================================================================
set -euo pipefail
ICI="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ICI/pont/goupil.py")"
SHA="$(sha256sum "$ICI/pont/goupil.py" | cut -d' ' -f1)"
cat >"$ICI/extension/empreinte.js" <<FIN
// Généré par outils/empreinte.sh : ne pas modifier à la main.
// Le pont (goupil.py) que cette version de l'extension accepte, et où le trouver.
"use strict";
const GOUPIL_PY = {
  version: "$VERSION",
  sha256: "$SHA",
  url: "https://raw.githubusercontent.com/Skollforge/goupil/v$VERSION/pont/goupil.py",
};
FIN
echo "empreinte.js : goupil.py $VERSION, sha256 $SHA"
