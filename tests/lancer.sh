#!/usr/bin/env bash
# =============================================================================
#  lancer.sh — lance TOUTE la batterie de tests, sans rien toucher à ton
#  installation : maison, dossiers de config et de données temporaires,
#  Firefox de nixpkgs sans écran (headless) avec un profil neuf.
#
#    nix develop -c tests/lancer.sh            (avec le flake)
#    nix-shell -p python3 firefox web-ext --run tests/lancer.sh
#
#  Étapes : Firefox + extension de test → installation refusée (l'extension
#  de test clique « Refuser » la 1re fois) → installation acceptée → tests
#  du protocole, de la prise privée et de tous les outils.
# =============================================================================
set -euo pipefail                         # arrêt à la première erreur

ICI="$(cd "$(dirname "$0")/.." && pwd)"   # racine du dépôt
TMP="$(mktemp -d)"                        # tout le temporaire va ici
# Une maison jetable : Firefox y cherche ses hôtes natifs, le pont s'y installe
export HOME="$TMP/maison" XDG_CONFIG_HOME="$TMP/maison/.config" XDG_DATA_HOME="$TMP/maison/.local/share"
export XDG_RUNTIME_DIR="$TMP/run"
mkdir -p "$HOME" && mkdir -m 700 "$XDG_RUNTIME_DIR"
PIDS=()

# À la sortie (même en cas d'erreur) : on arrête tout et on efface
nettoyer() {
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  # Firefox est un petit-enfant de web-ext : on arrête tout son groupe
  [ -n "${FIREFOX:-}" ] && kill -- "-$FIREFOX" 2>/dev/null || true
  wait 2>/dev/null || true
  rm -rf "$TMP"
}
trap nettoyer EXIT

echo "→ Page de test sur 127.0.0.1:47700"
python3 -m http.server 47700 --bind 127.0.0.1 -d "$ICI/tests" >/dev/null 2>&1 &
PIDS+=($!)

echo "→ Extension de test (« localhost » interdit, refuse la 1re demande d'accord)"
cp -r "$ICI/extension" "$TMP/extension"
# Seule différence avec la vraie : réglages posés au démarrage, et la
# fenêtre « Autoriser / Refuser » remplacée par des réponses toutes faites
cat >>"$TMP/extension/background.js" <<'FIN'

// --- ajouté par tests/lancer.sh ---
const reponsesTest = [false];
demanderAccord = async () => (reponsesTest.length ? reponsesTest.shift() : true);
browser.storage.local.set({ sitesInterdits: ["localhost"] }).then(appliquerReglages);
FIN

echo "→ Firefox sans écran"
# setsid : web-ext et Firefox dans leur propre groupe de processus, arrêté
# d'un bloc à la fin (sinon Firefox peut survivre et gêner le test suivant)
setsid web-ext run --source-dir "$TMP/extension" --firefox "$(command -v firefox)" \
  --arg=-headless --no-reload --no-input --start-url about:blank >"$TMP/firefox.log" 2>&1 &
FIREFOX=$!

STATUT=0
echo "=== Installation ==="
if python3 "$ICI/pont/goupil.py" installer --sans-claude 2>"$TMP/inst1.log"; then
  echo "ÉCHEC installation refusée : elle a réussi"; STATUT=1
elif grep -q "refusé" "$TMP/inst1.log"; then
  echo "OK    installation refusée quand on clique « Refuser »"
else
  echo "ÉCHEC installation refusée"; cat "$TMP/inst1.log"; STATUT=1
fi
if python3 "$ICI/pont/goupil.py" installer --sans-claude 2>"$TMP/inst2.log"; then
  echo "OK    installation acceptée quand on clique « Autoriser »"
else
  echo "ÉCHEC installation acceptée"; cat "$TMP/inst2.log"; STATUT=1
fi
if python3 "$XDG_DATA_HOME/goupil/goupil.py" etat >"$TMP/etat.log" 2>&1; then
  echo "OK    goupil.py etat : tout est vert"
else
  echo "ÉCHEC goupil.py etat"; cat "$TMP/etat.log"; STATUT=1
fi

echo "=== Protocole, prise privée et outils ==="
python3 "$ICI/tests/essai.py" || STATUT=1

echo "=== Boucle locale (pont seul, fausse extension) ==="
python3 "$ICI/tests/boucle.py" | sed 's/^✅/OK   /; s/^❌/ÉCHEC/' || STATUT=1

echo "=== Boucle locale avec Firefox (sans hôte natif, comme un Flatpak) ==="
kill -- "-$FIREFOX" 2>/dev/null || true
wait "$FIREFOX" 2>/dev/null || true
# Nouvelle maison, sans déclaration d'hôte natif : Firefox ne peut pas lancer le pont
export HOME="$TMP/maison2" XDG_CONFIG_HOME="$TMP/maison2/.config" XDG_DATA_HOME="$TMP/maison2/.local/share"
export XDG_RUNTIME_DIR="$TMP/run2"
mkdir -p "$HOME" && mkdir -m 700 "$XDG_RUNTIME_DIR"
cp -r "$ICI/extension" "$TMP/extension2"
# « Autoriser » cliqué d'office ; le code vu par Firefox part dans le journal
# du petit serveur web (127.0.0.1:47701) pour être comparé à celui de Claude
python3 -m http.server 47701 --bind 127.0.0.1 -d "$TMP/maison2" 2>"$TMP/codes.log" >/dev/null &
PIDS+=($!)
cat >>"$TMP/extension2/background.js" <<'FIN'

// --- ajouté par tests/lancer.sh ---
demanderAccord = async (code) => {
  // Sans attendre la réponse : une requête qui traîne ne doit pas bloquer l'appairage
  fetch(`http://127.0.0.1:47701/code-${String(code).replace(" ", "-")}`).catch(() => {});
  return true;
};
FIN
setsid web-ext run --source-dir "$TMP/extension2" --firefox "$(command -v firefox)" \
  --arg=-headless --no-reload --no-input --start-url about:blank >"$TMP/firefox2.log" 2>&1 &
FIREFOX=$!
python3 "$ICI/tests/boucle-firefox.py" >"$TMP/boucle.log" || STATUT=1
grep -v '^CODE' "$TMP/boucle.log" || true
CODE_CLAUDE="$(sed -n 's/^CODE \(.*\)$/\1/p' "$TMP/boucle.log" | tr ' ' '-')"
if [ -n "$CODE_CLAUDE" ] && grep -q "GET /code-$CODE_CLAUDE " "$TMP/codes.log"; then
  echo "OK    boucle : Firefox (WebCrypto) et Claude (Python) affichent le même code"
else
  echo "ÉCHEC boucle : codes différents entre Firefox et Claude"; STATUT=1
fi

if [ "$STATUT" -ne 0 ]; then
  echo "--- journal de Firefox (fin) ---"; tail -30 "$TMP/firefox.log"
  [ -f "$TMP/firefox2.log" ] && { echo "--- Firefox 2 ---"; tail -30 "$TMP/firefox2.log"; }
fi
exit "$STATUT"
