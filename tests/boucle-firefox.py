#!/usr/bin/env python3
# =============================================================================
#  boucle-firefox.py — la boucle locale avec un VRAI Firefox (lancé par
#  tests/lancer.sh, dans une maison sans hôte natif : Firefox ne peut pas
#  lancer le pont, comme un Firefox en Flatpak).
#
#  1. Claude demande une action : la porte s'ouvre, l'extension s'y branche,
#     l'appairage démarre et Claude reçoit le code ;
#  2. l'extension de test clique « Autoriser » : le secret est enregistré ;
#  3. l'extension se rebranche, reconnue : une action passe.
#  Affiche « CODE <code> » pour que lancer.sh le compare à celui de Firefox.
# =============================================================================
import importlib.util
import re
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("goupil", RACINE / "pont" / "goupil.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


def main() -> int:
    try:
        g.demander_a_firefox("tabs_context", {})
        print("ÉCHEC boucle : une action est passée sans appairage")
        return 1
    except g.ErreurPilote as e:
        trouve = re.search(r"\b\d{3} \d{3}\b", str(e))
        if not trouve:
            print(f"ÉCHEC boucle : pas de code d'appairage ({e})")
            return 1
        print(f"CODE {trouve.group()}")
        print("OK    boucle : porte ouverte, Firefox branché, code d'appairage reçu")

    limite = time.monotonic() + 20
    while not g.lire_cle_boucle() and time.monotonic() < limite:
        time.sleep(0.5)
    if not g.lire_cle_boucle():
        print("ÉCHEC boucle : secret jamais enregistré après « Autoriser »")
        return 1
    print("OK    boucle : « Autoriser » → secret enregistré")

    derniere = None
    limite = time.monotonic() + 20
    while time.monotonic() < limite:
        try:
            resultat = g.demander_a_firefox("tabs_context", {"createIfEmpty": True})
            print("OK    boucle : une action passe par 127.0.0.1, extension reconnue")
            return 0 if resultat else 1
        except g.ErreurPilote as e:
            derniere = e
            time.sleep(1)
    print(f"ÉCHEC boucle : action refusée après l'appairage ({derniere})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
