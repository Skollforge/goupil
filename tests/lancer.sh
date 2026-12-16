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
#  du protocole, de la prise privée et de tous les outils (la 1re action
#  trouve la lecture des pages pas accordée, et doit être refusée).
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
// Lecture des pages : pas accordée tant que la fenêtre « Lecture des pages »
// n'a pas été ouverte (par la 1re action, refusée) ; l'« utilisateur » y
// clique alors « Accorder »
let collecteTest = false;
collecteAccordee = async () => collecteTest;
ouvrirFenetreCollecte = async () => { collecteTest = true; };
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

echo "=== Installation : variantes de Firefox, clients Claude ==="
python3 "$ICI/tests/installation.py" || STATUT=1

echo "=== Windows : simulation, et prise TCP pour de vrai ==="
python3 "$ICI/tests/windows.py" || STATUT=1

echo "=== Le pont suit l'extension (mise à jour, porte cédée) ==="
python3 "$ICI/tests/maj.py" || STATUT=1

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
# Ports à part (l'extension et le pont) : un vrai Goupil qui tourne sur la
# machine n'est jamais touché
export GOUPIL_PORTS_TEST="57610,57611,57612,57613"
sed -i 's/\[47610, 47611, 47612, 47613\]/[57610, 57611, 57612, 57613]/' "$TMP/extension2/background.js"
grep -q '57610, 57611' "$TMP/extension2/background.js" || { echo "ÉCHEC : ports de test non posés"; exit 1; }
# L'« utilisateur » : lit le code de Claude déposé dans la maison (servie sur
# 127.0.0.1:47701), le tape, et publie le code de Firefox dans le journal du
# petit serveur web, où boucle-firefox.py le lit pour le donner à Claude
python3 -m http.server 47701 --bind 127.0.0.1 -d "$TMP/maison2" 2>"$TMP/codes.log" >/dev/null &
PIDS+=($!)
export GOUPIL_JOURNAL_CODES="$TMP/codes.log"
cat >>"$TMP/extension2/background.js" <<'FIN'

// --- ajouté par tests/lancer.sh ---
collecteAccordee = async () => true;   // lecture des pages accordée (testée avec l'autre Firefox)
// Ici, Claude travaille dans une fenêtre à part (l'autre Firefox teste le réglage par défaut)
browser.storage.local.set({ ouverture: "visible" }).then(appliquerReglages);
ouvrirFenetreAppairage = async (a) => {
  for (let i = 0; i < 60 && appairage === a; i++) {
    const r = await fetch("http://127.0.0.1:47701/code-claude.txt", { cache: "no-store" }).catch(() => null);
    if (r && r.ok) {
      // Un clic sur l'icône pendant l'appairage (fenêtre ouverte) ramène la
      // fenêtre : il ne doit ni couper l'appairage ni mettre en pause
      a.fenetreId = (await browser.windows.create({ url: "about:blank" })).id;
      clicIcone();
      await new Promise((ok) => setTimeout(ok, 500));
      if (appairage !== a || enPause) {
        fetch("http://127.0.0.1:47701/echec-clic-icone").catch(() => {});
        return;
      }
      const { codeFirefox } = await saisirCodeClaude(a, await r.text());
      if (codeFirefox) fetch(`http://127.0.0.1:47701/code-firefox-${codeFirefox.replace(" ", "-")}`).catch(() => {});
      return;
    }
    await new Promise((ok) => setTimeout(ok, 300));
  }
};
FIN
setsid web-ext run --source-dir "$TMP/extension2" --firefox "$(command -v firefox)" \
  --arg=-headless --no-reload --no-input --start-url about:blank >"$TMP/firefox2.log" 2>&1 &
FIREFOX=$!
python3 "$ICI/tests/boucle-firefox.py" || STATUT=1

if [ "$STATUT" -ne 0 ]; then
  echo "--- journal de Firefox (fin) ---"; tail -30 "$TMP/firefox.log"
  [ -f "$TMP/firefox2.log" ] && { echo "--- Firefox 2 ---"; tail -30 "$TMP/firefox2.log"; }
fi
exit "$STATUT"
