#!/usr/bin/env python3
# =============================================================================
#  boucle-firefox.py — la boucle locale avec un VRAI Firefox (lancé par
#  tests/lancer.sh, dans une maison sans hôte natif : Firefox ne peut pas
#  lancer le pont, comme un Firefox en Flatpak).
#
#  1. Claude demande une action : la porte s'ouvre, l'extension s'y branche,
#     l'appairage démarre et Claude reçoit son code ;
#  2. on dépose ce code dans la maison (servie sur 127.0.0.1:47701) :
#     l'extension de test le « tape » et publie en retour le code de Firefox
#     (dans le journal du petit serveur web) ;
#  3. on donne ce code à Claude (outil goupil_appairer) : secret enregistré ;
#  4. l'extension se rebranche, reconnue : une action passe.
#  Le code de Firefox est calculé par WebCrypto, celui de Claude en Python :
#  s'ils ne correspondent pas, l'appairage échoue.
# =============================================================================
import importlib.util
import os
import re
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("goupil", RACINE / "pont" / "goupil.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
JOURNAL_CODES = Path(os.environ["GOUPIL_JOURNAL_CODES"])


def premiere_action() -> None:
    """1re action, refaite tant que Firefox démarre encore (machine lente,
    CI) : le délai normal du pont (12 s) ne couvre pas un démarrage à froid."""
    limite = time.monotonic() + 60
    while True:
        try:
            g.demander_a_firefox("tabs_context", {})
            return
        except g.FirefoxAbsent:
            if time.monotonic() >= limite:
                raise
            time.sleep(0.5)


def main() -> int:
    try:
        premiere_action()
        print("ÉCHEC boucle : une action est passée sans appairage")
        return 1
    except g.ErreurPilote as e:
        trouve = re.search(r"\b\d{3} \d{3}\b", str(e))
        if not trouve:
            print(f"ÉCHEC boucle : pas de code d'appairage ({e})")
            return 1
        code_claude = trouve.group()
        print("OK    boucle : porte ouverte, Firefox branché, code de Claude reçu")

    # L'« utilisateur » tape le code de Claude dans Firefox
    (Path.home() / "code-claude.txt").write_text(code_claude)
    code_firefox = None
    limite = time.monotonic() + 20
    while code_firefox is None and time.monotonic() < limite:
        journal = JOURNAL_CODES.read_text(errors="replace")
        if "GET /echec-clic-icone " in journal:
            print("ÉCHEC boucle : un clic sur l'icône a coupé l'appairage (ou mis en pause)")
            return 1
        trouve = re.search(r"GET /code-firefox-(\d{3})-(\d{3}) ", journal)
        if trouve:
            code_firefox = f"{trouve.group(1)} {trouve.group(2)}"
        time.sleep(0.3)
    if code_firefox is None:
        print("ÉCHEC boucle : Firefox n'a pas accepté le code de Claude (calculs différents ?)")
        return 1
    print("OK    boucle : Firefox (WebCrypto) accepte le code de Claude (Python) et affiche le sien")

    if g.lire_cle_boucle():
        print("ÉCHEC boucle : secret enregistré avant que le code de Firefox soit donné")
        return 1
    try:
        g.appairer(code_firefox)
    except g.ErreurPilote as e:
        print(f"ÉCHEC boucle : code de Firefox refusé par Claude ({e})")
        return 1
    print("OK    boucle : code de Firefox donné à Claude → secret enregistré")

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
