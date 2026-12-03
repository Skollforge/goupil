#!/usr/bin/env bash
# =============================================================================
#  lancer.sh — lance TOUTE la batterie de tests, sans rien toucher à ton
#  installation : dossier de config temporaire, port de test, Firefox de
#  nixpkgs sans écran (headless) avec un profil neuf.
#
#    nix develop -c tests/lancer.sh            (avec le flake)
#    nix-shell -p 'python3.withPackages (p: [ p.mcp p.uvicorn p.starlette p.websockets ])' \
#      firefox web-ext --run tests/lancer.sh
#
#  Étapes : pont de test → appairage → extension de test → tests des outils
#  et des portes fermées → faux pont.
# =============================================================================
set -euo pipefail                         # arrêt à la première erreur

ICI="$(cd "$(dirname "$0")/.." && pwd)"   # racine du dépôt
PORT=47698                                # port de test (≠ 47615 du vrai pont)
TMP="$(mktemp -d)"                        # tout le temporaire va ici
export XDG_CONFIG_HOME="$TMP/config"      # secrets de test, jamais les vrais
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

echo "→ Pont de test sur 127.0.0.1:$PORT"
python3 "$ICI/pont/goupil.py" --port "$PORT" 2>"$TMP/pont.log" &
PONT=$!
PIDS+=($PONT)
for _ in $(seq 50); do curl -sf "127.0.0.1:$PORT/etat" >/dev/null && break; sleep 0.2; done

CLE="$(python3 "$ICI/pont/goupil.py" appairer | grep -o 'GOUPIL-[A-Za-z0-9_-]*')"
export GOUPIL_JETON="$(python3 "$ICI/pont/goupil.py" jeton)"

echo "→ Extension de test (copie appairée d'office, « localhost » interdit)"
cp -r "$ICI/extension" "$TMP/extension"
# Seule différence avec la vraie : réglages posés au démarrage, comme si
# l'utilisateur avait collé la clé dans les options
cat >>"$TMP/extension/background.js" <<EOF

// --- ajouté par tests/lancer.sh ---
browser.storage.local.set({ cle: "$CLE", port: $PORT, sitesInterdits: ["localhost"] }).then(appliquerReglages);
EOF

echo "→ Firefox sans écran"
# setsid : web-ext et Firefox dans leur propre groupe de processus, arrêté
# d'un bloc à la fin (sinon Firefox peut survivre et gêner le test suivant)
setsid web-ext run --source-dir "$TMP/extension" --firefox "$(command -v firefox)" \
  --arg=-headless --no-reload --no-input --start-url about:blank >"$TMP/firefox.log" 2>&1 &
FIREFOX=$!

echo -n "→ Attente de l'extension "
for _ in $(seq 90); do
  if curl -sf -H "Authorization: Bearer $GOUPIL_JETON" "127.0.0.1:$PORT/etat" | grep -q '"extension":true'; then
    echo "✔"; break
  fi
  echo -n "."; sleep 1
done

echo "=== Outils et portes fermées ==="
STATUT=0
python3 "$ICI/tests/essai.py" "$PORT" || STATUT=1

echo "=== Faux pont ==="
kill "$PONT"; wait "$PONT" 2>/dev/null || true
python3 "$ICI/tests/faux_pont.py" "$PORT" || STATUT=1

if [ "$STATUT" -ne 0 ]; then
  echo "--- journal du pont ---"; cat "$TMP/pont.log"
fi
exit "$STATUT"
