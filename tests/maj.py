#!/usr/bin/env python3
# =============================================================================
#  maj.py — le pont suit l'extension :
#    1. mise à jour automatique : seulement une version plus récente, publiée
#       sur le dépôt, à la bonne empreinte, dans la copie installée ;
#    2. une vieille porte de la boucle locale cède la place à un pont plus
#       récent (sinon les vieux processus gardent Firefox pour eux).
#  Sans réseau : le téléchargement est simulé. Tout se passe dans une maison
#  jetable, sur des ports de test.
# =============================================================================
import atexit
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True   # pas de __pycache__ à côté des ponts copiés
RACINE = Path(__file__).resolve().parent.parent
MAISON = Path(tempfile.mkdtemp(prefix="goupil-maj-"))
atexit.register(shutil.rmtree, MAISON, ignore_errors=True)   # aucune trace laissée
os.environ.update(HOME=str(MAISON), XDG_RUNTIME_DIR=str(MAISON), XDG_DATA_HOME=str(MAISON / "donnees"),
                  XDG_CONFIG_HOME=str(MAISON / ".config"), GOUPIL_PORTS_TEST="57620,57621,57622,57623")
os.environ.pop("GOUPIL_PRISE_TCP", None)
PORT = 57620
echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ÉCHEC ") + nom + (f"  → {str(detail)[:300]}" if not condition and detail else ""))
    if not condition:
        echecs += 1


def charger(chemin, nom):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def avec_version(version, chemin):
    """Une copie du pont qui se dit en « version »."""
    texte = (RACINE / "pont" / "goupil.py").read_text(encoding="utf-8")
    texte, n = re.subn(r'^VERSION = "[^"]+"', f'VERSION = "{version}"', texte, count=1, flags=re.M)
    assert n == 1
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    chemin.chmod(0o755)
    return texte.encode()


# --- 1. Mise à jour automatique -------------------------------------------------
def mise_a_jour():
    installe = MAISON / "donnees" / "goupil" / "goupil.py"
    avec_version("0.6.0", installe)
    g = charger(installe, "goupil_installe")
    nouveau = avec_version("0.6.1", MAISON / "publie" / "goupil.py")
    bon = {"version": "0.6.1", "sha256": hashlib.sha256(nouveau).hexdigest(),
           "url": "https://raw.githubusercontent.com/Skollforge/goupil/v0.6.1/pont/goupil.py"}
    telecharges = []
    agents = []

    class Reponse:
        def __init__(self, contenu):
            self.contenu = contenu

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self.contenu if n < 0 else self.contenu[:n]

    import urllib.request
    servi = {"contenu": nouveau}

    def faux_urlopen(requete, timeout=None):
        telecharges.append(requete.full_url)
        agents.append(requete.get_header("User-agent"))
        return Reponse(servi["contenu"])
    urllib.request.urlopen = faux_urlopen

    def essai(demande):
        return g.mettre_a_jour_pont(demande)

    verifier("même version : rien", essai({**bon, "version": "0.6.0",
                                          "url": bon["url"].replace("0.6.1", "0.6.0")}) == "pas plus récente")
    verifier("version plus ancienne : rien (jamais de retour en arrière)",
             essai({**bon, "version": "0.5.1", "url": bon["url"].replace("0.6.1", "0.5.1")}) == "pas plus récente")
    verifier("autre adresse refusée", essai({**bon, "url": "https://example.org/goupil.py"}) == "adresse refusée")
    verifier("autre dépôt refusé", essai({**bon, "url": bon["url"].replace("Skollforge", "Pirate")}) == "adresse refusée")
    verifier("adresse d'une autre version refusée",
             essai({**bon, "url": bon["url"].replace("0.6.1", "0.6.2")}) == "adresse refusée")
    verifier("rien téléchargé jusqu'ici", telecharges == [], telecharges)
    verifier("empreinte différente refusée", essai({**bon, "sha256": "0" * 64}) == "empreinte différente")
    servi["contenu"] = nouveau.replace(b'VERSION = "0.6.1"', b'VERSION = "0.6.9"')
    verifier("fichier d'une autre version refusé",
             essai({**bon, "sha256": hashlib.sha256(servi["contenu"]).hexdigest()}) == "version différente dans le fichier")
    servi["contenu"] = nouveau
    verifier("fichier installé intact après les refus", b'VERSION = "0.6.0"' in installe.read_bytes())

    autre = charger(RACINE / "pont" / "goupil.py", "goupil_depot")
    verifier("copie qui n'est pas l'installée : rien", autre.mettre_a_jour_pont(bon) == "pas la copie installée")
    # L'échec est dit à l'extension (bouton « Refaire la connexion »), et redit
    # à une extension rebranchée, sans nouveau téléchargement
    dits = []
    autre.mettre_a_jour_en_fond({**bon, "version": "0.0.1"}, False, dits.append)
    verifier("version pas plus récente : rien dit à l'extension", dits == [], dits)
    autre._maj.update(fini=False, pas_avant=0.0, raison="")
    autre.mettre_a_jour_en_fond(bon, False, dits.append)
    autre.mettre_a_jour_en_fond(bon, False, dits.append)
    verifier("copie pas installée par nous (paquet, Nix) : rien dit, c'est voulu", dits == [], dits)
    autre._maj.update(fini=False, pas_avant=0.0, raison="")
    autre.mettre_a_jour_pont = lambda d: "empreinte différente"
    autre.mettre_a_jour_en_fond(bon, False, dits.append)
    autre.mettre_a_jour_en_fond(bon, False, dits.append)
    verifier("publication fautive : dite à l'extension (code), puis redite", dits == ["publication"] * 2, dits)
    autre._maj.update(fini=False, pas_avant=0.0, raison="")
    autre.mettre_a_jour_pont = lambda d: "téléchargement impossible (URLError)"
    dits.clear()
    autre.mettre_a_jour_en_fond(bon, False, dits.append)
    verifier("panne réseau passagère : rien dit (nouvel essai dans 10 min)", dits == [], dits)

    if os.geteuid() != 0:   # root peut tout écrire : ce cas ne se teste pas en root
        installe.chmod(0o555)
        verifier("fichier non modifiable (Nix…) : rien", essai(bon) == "fichier non modifiable")
        installe.chmod(0o755)
    else:
        print("—     fichier non modifiable : sauté (tests lancés en root)")
    installe.parent.chmod(0o775)
    verifier("dossier modifiable par le groupe : rien", essai(bon) == "pas la copie installée")
    installe.parent.chmod(0o755)
    verifier("URL avec saut de ligne final refusée", essai({**bon, "url": bon["url"] + "\n"}) == "adresse refusée")
    vrai = installe.with_name("vrai.py")
    installe.rename(vrai)
    installe.symlink_to(vrai)
    verifier("goupil.py en lien symbolique : rien", essai(bon) == "pas la copie installée")
    installe.unlink()
    vrai.rename(installe)

    verifier("bonne demande : fait", essai(bon) == "fait")
    verifier("User-Agent neutre, sans version de Python", agents and set(agents) == {"goupil"}, agents)
    verifier("fichier remplacé par la nouvelle version", installe.read_bytes() == nouveau)
    verifier("droits gardés", installe.stat().st_mode & 0o777 == 0o755, oct(installe.stat().st_mode))
    verifier("aucun fichier provisoire laissé", sorted(p.name for p in installe.parent.iterdir()) == ["goupil.py"],
             list(installe.parent.iterdir()))


# --- 2. La vieille porte cède la place -------------------------------------------
def version_de_la_porte():
    """La version annoncée par la porte du port de test (None si personne)."""
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=2)
    except OSError:
        return None
    with s:
        f = s.makefile("rwb")
        f.write(json.dumps({"type": "bonjour", "alea": secrets.token_hex(16), "attendre": 0}).encode() + b"\n")
        f.flush()
        try:
            return json.loads(f.readline()).get("goupil")
        except ValueError:
            return None


def attendre(condition, delai=10):
    limite = time.monotonic() + delai
    while time.monotonic() < limite:
        if condition():
            return True
        time.sleep(0.1)
    return False


def porte_cedee():
    g = charger(RACINE / "pont" / "goupil.py", "goupil_cle")
    g.ecrire_cle_boucle(secrets.token_bytes(32))   # déjà appairé
    vieux = MAISON / "vieux" / "goupil.py"
    neuf = MAISON / "neuf" / "goupil.py"
    avec_version("0.6.0", vieux)
    avec_version("0.6.1", neuf)
    initialiser = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "maj", "version": "0"}}}) + "\n"
    processus = []
    try:
        p = subprocess.Popen([sys.executable, str(vieux), "mcp"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        processus.append(p)
        p.stdin.write(initialiser)
        p.stdin.flush()
        verifier("le vieux pont ouvre la porte", attendre(lambda: version_de_la_porte() == "0.6.0"),
                 version_de_la_porte())
        q = subprocess.Popen([sys.executable, str(neuf), "mcp"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        processus.append(q)
        q.stdin.write(initialiser)
        q.stdin.flush()
        verifier("le pont plus récent prend la porte", attendre(lambda: version_de_la_porte() == "0.6.1"),
                 version_de_la_porte())
        verifier("le vieux pont tourne toujours (il sert encore son Claude)", p.poll() is None)
        # Et jamais dans l'autre sens : un 3e pont, vieux, ne reprend rien
        r = subprocess.Popen([sys.executable, str(vieux), "mcp"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        processus.append(r)
        r.stdin.write(initialiser)
        r.stdin.flush()
        time.sleep(2)
        verifier("un pont plus ancien ne prend jamais la porte", version_de_la_porte() == "0.6.1",
                 version_de_la_porte())
    finally:
        for p in processus:
            p.kill()
            p.wait(5)


def main():
    mise_a_jour()
    porte_cedee()
    print(f"\n{echecs} échec(s)" if echecs else "\nTout est vert.")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
