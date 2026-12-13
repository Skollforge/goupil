#!/usr/bin/env python3
# =============================================================================
#  windows.py — ce qui est propre à Windows, testé sous Linux
#
#  1. Simulation (le pont se croit sous Windows, faux registre) : chemins du
#     .bat (accents, %), Python du Store refusé, entrées MCP reconnues avec des
#     « \ », variantes de Firefox, déclaration dans le registre (jamais la clé
#     d'un autre programme), configs de Claude Desktop (classique, Store,
#     BOM), installation complète puis désinstallation.
#  2. Prise TCP (celle de Windows) pour de vrai : un « goupil.py hote » avec
#     une fausse extension ; sans la clé, aucune fenêtre d'accord ne s'ouvre ;
#     un faux hôte sur le port ne reçoit jamais l'autorisation ; un 2e hôte
#     voit la prise occupée ; prise.json effacé à l'arrêt.
#  Usage : python3 tests/windows.py
# =============================================================================
import atexit
import importlib.util
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MAISON = Path(tempfile.mkdtemp(prefix="goupil-windows-"))
atexit.register(shutil.rmtree, MAISON, True)
(MAISON / "run").mkdir(mode=0o700)
os.environ.update(HOME=str(MAISON), XDG_CONFIG_HOME=str(MAISON / ".config"),
                  XDG_DATA_HOME=str(MAISON / ".local/share"), XDG_RUNTIME_DIR=str(MAISON / "run"),
                  PATH="/nonexistent", GOUPIL_PRISE_TCP="1",
                  GOUPIL_PORTS_TEST="57710,57711,57712,57713",
                  APPDATA=str(MAISON / "AppData/Roaming"), LOCALAPPDATA=str(MAISON / "AppData/Local"))
spec = importlib.util.spec_from_file_location("goupil", RACINE / "pont" / "goupil.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
g.dire = lambda *m: None   # silence

ECHECS = []


def verifier(nom, condition, detail=""):
    print(("OK    " if condition else "ÉCHEC ") + nom + ("" if condition else f" ({detail})"))
    if not condition:
        ECHECS.append(nom)


# =============================================================================
#  1. Simulation de Windows
# =============================================================================
class FauxRegistre:
    """Le strict nécessaire de winreg, en mémoire."""
    HKEY_CURRENT_USER, KEY_WRITE, REG_SZ = "HKCU", 0x20006, 1

    def __init__(self):
        self.cles = {}

    class Cle:
        def __init__(self, nom):
            self.nom = nom

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, racine, cle):
        if cle not in self.cles:
            raise FileNotFoundError(cle)
        return self.Cle(cle)

    def CreateKeyEx(self, racine, cle, reserve, acces):
        self.cles.setdefault(cle, {})
        return self.Cle(cle)

    def QueryValueEx(self, k, nom):
        if self.cles[k.nom] is None:
            raise PermissionError(nom)
        if nom not in self.cles[k.nom]:
            raise FileNotFoundError(nom)
        return self.cles[k.nom][nom], self.REG_SZ

    def SetValueEx(self, k, nom, reserve, type_, valeur):
        self.cles[k.nom][nom] = valeur

    def DeleteKey(self, racine, cle):
        del self.cles[cle]


registre = FauxRegistre()
g.module_registre = lambda: registre
g.WINDOWS = True
APPDATA, LOCAL = Path(os.environ["APPDATA"]), Path(os.environ["LOCALAPPDATA"])

# --- Chemins pour le .bat ----------------------------------------------------
os.environ.update(LOCALAPPDATA="C:\\Users\\Zoé\\AppData\\Local", APPDATA="C:\\Users\\Zoé\\AppData\\Roaming",
                  USERPROFILE="C:\\Users\\Zoé")
verifier("bat : accent du profil remplacé par %LOCALAPPDATA%",
         g.chemin_pour_bat("C:\\Users\\Zoé\\AppData\\Local\\Programs\\Python\\Python313\\python.exe")
         == "%LOCALAPPDATA%\\Programs\\Python\\Python313\\python.exe")
verifier("bat : casse indifférente, %USERPROFILE% en dernier recours",
         g.chemin_pour_bat("c:\\users\\zoé\\python\\python.exe") == "%USERPROFILE%\\python\\python.exe")
verifier("bat : « % » doublé", g.chemin_pour_bat("C:\\Py%thon\\python.exe") == "C:\\Py%%thon\\python.exe")
try:
    g.chemin_pour_bat("D:\\Logiciels\\Pythön\\python.exe")
    verifier("bat : accent hors du profil refusé", False, "accepté")
except ValueError:
    verifier("bat : accent hors du profil refusé", True)
texte = g.lanceur_hote_windows("C:\\Users\\Zoé\\AppData\\Local\\Python\\python.exe")
verifier("bat : ASCII seul, fins de ligne Windows, chemin du pont relatif",
         texte.isascii() and texte.count("\r\n") == 3 and texte.rstrip().endswith('"%~dp0goupil.py" hote')
         and "%LOCALAPPDATA%\\Python\\python.exe" in texte, texte)
bat = MAISON / "essai.bat"
relus = []
for python in ("C:\\Users\\Zoé\\AppData\\Local\\Python\\python.exe", "C:\\Py%thon\\$Py\\python.exe"):
    bat.write_text(g.lanceur_hote_windows(python), encoding="ascii")
    relus.append(str(g.python_du_lanceur(bat)) == python)
bat.unlink()
verifier("lanceur : le Python inscrit se relit (aller-retour, % et $ compris)", all(relus), relus)
os.environ.update(APPDATA=str(APPDATA), LOCALAPPDATA=str(LOCAL))
os.environ.pop("USERPROFILE")

# --- Python du Store -----------------------------------------------------------
verifier("Python du Store reconnu",
         g.python_du_store("C:\\Users\\x\\AppData\\Local\\Microsoft\\WindowsApps\\"
                           "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\\python.exe"))
verifier("Python de python.org accepté",
         not g.python_du_store("C:\\Users\\x\\AppData\\Local\\Programs\\Python\\Python313\\python.exe"))

# --- Entrées MCP Windows ---------------------------------------------------------
entree = {"command": "C:\\Users\\x\\AppData\\Local\\Programs\\Python\\Python313\\python.exe",
          "args": ["C:\\Users\\x\\AppData\\Local\\Goupil\\goupil.py", "mcp"]}
verifier("entrée MCP Windows reconnue (\\, casse)", g.est_goupil(entree))
verifier("entrée d'un autre programme pas prise pour Goupil",
         not g.est_goupil({"command": "C:\\outils\\python.exe", "args": ["C:\\outils\\goupil-imitation.py"]}))

# --- Variantes de Firefox ----------------------------------------------------------
profil = APPDATA / "Mozilla/Firefox/Profiles/abcd.default-release"
profil.mkdir(parents=True)
(profil / "extensions.json").write_text(json.dumps({"addons": [{"id": g.ID_EXTENSION}]}), encoding="utf-8")
(APPDATA / "librewolf/Profiles/x.default").mkdir(parents=True)
trouvees = {v["nom"]: avec for v, avec in g.variantes_trouvees()}
verifier("Firefox (Goupil installé) et LibreWolf (sans) trouvés",
         trouvees == {"Firefox": True, "LibreWolf": False}, trouvees)
verifier("déclaration : la clé du registre", g.dossiers_hotes_a_declarer() == [g.CLE_REGISTRE])

# --- Registre ---------------------------------------------------------------------
cle = g.CLE_REGISTRE
registre.cles[cle] = {}   # clé sans valeur par défaut : à nous de la remplir
g.declarer(cle, "{}")
verifier("clé vide : remplie avec notre manifeste", g.est_notre_manifeste(registre.cles[cle][""]))
verifier("notre manifeste reconnu quelle que soit la casse",
         g.est_notre_manifeste(str(g.manifeste_windows()).upper())
         and not g.est_notre_manifeste(str(g.manifeste_windows()) + ".autre"))
registre.cles[cle] = None   # illisible
try:
    g.declarer(cle, "{}")
    verifier("clé illisible jamais écrasée", False, "écrasée")
except g.ErreurPilote as e:
    verifier("clé illisible jamais écrasée (dit « illisible »)", "illisible" in str(e), e)
registre.cles[cle] = {"": "C:\\autre\\programme.json"}
try:
    g.declarer(cle, "{}")
    verifier("clé d'un autre programme jamais écrasée", False, "écrasée")
except g.ErreurPilote:
    verifier("clé d'un autre programme jamais écrasée", registre.cles[cle][""] == "C:\\autre\\programme.json")
g.retirer_declaration(cle)
verifier("clé d'un autre programme jamais retirée", cle in registre.cles)
del registre.cles[cle]

# --- Claude Desktop : classique, Store, Claude-Data ----------------------------------
classique = APPDATA / "Claude"
store = LOCAL / "Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude"
donnees = LOCAL / "Claude-Data/claude_pzs8sxrjxfjjc"
jamais = LOCAL / "Claude-Data/jamais-lance"
for d in (classique, store, donnees, jamais):
    d.mkdir(parents=True)
(classique / "config.json").write_text("{}", encoding="utf-8")
(store / "config.json").write_text("{}", encoding="utf-8")
# Fichier écrit par un éditeur Windows : BOM UTF-8 au début, un autre serveur dedans
(donnees / "claude_desktop_config.json").write_bytes(
    b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"autre": {"command": "x"}}}).encode())
configs = g.configs_mcp()
verifier("configs : classique, Store et Claude-Data ; jamais celle d'un Claude jamais lancé",
         [c for _, c in configs] == [classique / "claude_desktop_config.json", store / "claude_desktop_config.json",
                                     donnees / "claude_desktop_config.json"], configs)
verifier("configs : nommées « appli », « Store » et « Claude-Data »",
         [n for n, _ in configs] == ["Claude Desktop (appli)", "Claude Desktop (Store)", "Claude Desktop (Claude-Data)"])
commande = ["C:\\Python313\\python.exe", "C:\\Users\\x\\AppData\\Local\\Goupil\\goupil.py", "mcp"]
resultats = [g.enregistrer_json(c, commande, False) for _, c in configs]
lue = json.loads((donnees / "claude_desktop_config.json").read_text(encoding="utf-8"))
verifier("configs : Goupil ajouté partout, BOM accepté, autre serveur gardé",
         resultats == ["ajoute"] * 3 and lue["mcpServers"]["autre"] == {"command": "x"}
         and lue["mcpServers"]["firefox"] == {"command": commande[0], "args": commande[1:]}, (resultats, lue))
verifier("configs : rien à refaire la 2e fois",
         [g.enregistrer_json(c, commande, False) for _, c in configs] == ["deja"] * 3)
verifier("configs : aucun fichier provisoire laissé",
         not list(LOCAL.rglob("*.tmp")) and not list(APPDATA.rglob("*.tmp")))
verifier("configs : retrait", all(g.retirer_json(c) for _, c in configs)
         and "firefox" not in json.loads((store / "claude_desktop_config.json").read_text())["mcpServers"])

# --- Installation refusée : rien ne reste -------------------------------------------------
refuse = MAISON / "refus-Goupil"
refuse.mkdir()
(refuse / "goupil.py.new").write_text("x")
g.abandonner_installation(refuse / "goupil.py.new", refuse)
verifier("refus : .new et dossier vide retirés", not refuse.exists())
refuse.mkdir()
for nom in ("goupil.py", "goupil-hote.bat", "goupil.py.new"):
    (refuse / nom).write_text("x")
g.abandonner_installation(refuse / "goupil.py", refuse)
verifier("refus : installation antérieure gardée, seul le .new retiré",
         sorted(f.name for f in refuse.iterdir()) == ["goupil-hote.bat", "goupil.py"])
shutil.rmtree(refuse)
verifier("chemins affichés : « ~ » quelle que soit la casse (Windows)",
         g.court(str(Path.home()).upper() + os.sep + "x").startswith("~")
         if str(Path.home()).upper() != str(Path.home()) else True)

# --- Installation complète, puis désinstallation ----------------------------------------
attentes = []
g.attendre_accord = lambda delai=0: attentes.append(delai) or {"boucle": True}
code = g.installer(False)
dossier = LOCAL / "Goupil"
manifeste = json.loads((dossier / "goupil.json").read_text(encoding="utf-8"))
verifier("installer : réussi", code == 0, code)
verifier("installer : pont copié à l'octet près (émojis compris)",
         (dossier / "goupil.py").read_bytes() == (RACINE / "pont" / "goupil.py").read_bytes())
verifier("installer : lanceur .bat, aucun lanceur shell",
         (dossier / "goupil-hote.bat").read_bytes().startswith(b"@echo off\r\n")
         and not (dossier / "goupil-hote").exists() and not (dossier / "goupil-mcp").exists())
verifier("installer : manifeste au chemin relatif, réservé à Goupil",
         manifeste["path"] == "goupil-hote.bat" and manifeste["allowed_extensions"] == [g.ID_EXTENSION])
verifier("installer : clé du registre vers le manifeste",
         registre.cles.get(cle, {}).get("") == str(dossier / "goupil.json"), registre.cles)
verifier("installer : Claude Desktop pointe sur python + goupil.py (jamais un .bat)",
         json.loads((classique / "claude_desktop_config.json").read_text())["mcpServers"]["firefox"]
         == {"command": g.interpreteur(), "args": [str(dossier / "goupil.py"), "mcp"]})
verifier("installer : Firefox attendu (Goupil y est installé)", attentes == [g.DELAI_ATTENTE_HOTE], attentes)
verifier("etat : déclaration reconnue", all(g.est_declare(d) for d in g.tous_dossiers_hotes()))
(dossier / "autorisation").write_text("secret\n", encoding="utf-8")
g.desinstaller()
verifier("desinstaller : clé du registre retirée, dossier Goupil effacé (secrets compris)",
         cle not in registre.cles and not dossier.exists())
verifier("desinstaller : Goupil retiré de Claude Desktop",
         "firefox" not in json.loads((classique / "claude_desktop_config.json").read_text())["mcpServers"])

g.WINDOWS = False
g.module_registre = None

# =============================================================================
#  2. La prise TCP pour de vrai (sous Linux, forcée par GOUPIL_PRISE_TCP=1)
# =============================================================================
prise = g.chemin_prise()
verifier("prise TCP : prise.json dans $XDG_RUNTIME_DIR/goupil", prise == MAISON / "run/goupil/prise.json", prise)


class FausseExtension:
    """Ce que Firefox ferait : lance l'hôte, lit ses messages, répond."""

    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, str(RACINE / "pont/goupil.py"), "hote",
                                      "goupil.json", g.ID_EXTENSION],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.recus = []
        self.accords = 0
        threading.Thread(target=self.lire, daemon=True).start()

    def envoyer(self, message):
        donnees = json.dumps(message).encode()
        self.proc.stdin.write(struct.pack("=I", len(donnees)) + donnees)
        self.proc.stdin.flush()

    def lire(self):
        while True:
            entete = self.proc.stdout.read(4)
            if len(entete) < 4:
                return
            message = json.loads(self.proc.stdout.read(struct.unpack("=I", entete)[0]))
            self.recus.append(message)
            if message.get("type") == "accord":
                self.accords += 1
                self.envoyer({"type": "accord", "accepte": True})
            elif "method" in message:
                self.envoyer({"id": message["id"], "result": {"fait": message["method"]}})

    def arreter(self):
        self.proc.stdin.close()
        return self.proc.wait(10)


def attendre(condition, delai=10):
    limite = time.monotonic() + delai
    while time.monotonic() < limite:
        if condition():
            return True
        time.sleep(0.05)
    return False


ext = FausseExtension()
verifier("hôte : prise.json écrit, bonjour envoyé à l'extension",
         attendre(lambda: prise.exists() and any(m.get("type") == "bonjour" for m in ext.recus)))
verifier("hôte : prise.json privé (600)", (prise.stat().st_mode & 0o777) == 0o600, oct(prise.stat().st_mode))
port = json.loads(prise.read_text())["port"]


def intrus(lignes):
    """Un programme qui se branche sur le port sans la clé."""
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    f = s.makefile("rwb")
    recu = []
    try:
        for ligne in lignes:
            f.write(json.dumps(ligne).encode() + b"\n")
            f.flush()
            recu.append(f.readline())
    except OSError:
        pass
    s.close()
    return recu


recu = intrus([{"type": "prise", "alea": "a" * 2000}])
verifier("intrus à la ligne trop longue : coupé net", recu == [b""], recu)
recu = intrus([{"type": "bonjour", "autorisation": "devinette"}])
verifier("intrus sans défi : coupé net", recu == [b""], recu)
recu = intrus([{"type": "prise", "alea": "a" * 32}, {"preuve": "0" * 64}, {"type": "bonjour"}])
verifier("intrus à la mauvaise preuve : coupé après le défi", len(recu) >= 2 and recu[1] == b"", recu)
time.sleep(0.3)
verifier("intrus : AUCUNE fenêtre d'accord demandée à Firefox", ext.accords == 0, ext.accords)

resultat = g.demander_a_firefox("tabs_context", {})
verifier("Claude (mcp) : 1re action → accord demandé une fois, puis action faite",
         resultat == {"fait": "tabs_context"} and ext.accords == 1, (resultat, ext.accords))
verifier("Claude : autorisation enregistrée", g.lire_autorisation() is not None)
resultat = g.demander_a_firefox("get_page_text", {})
verifier("Claude : 2e action sans nouvelle demande d'accord",
         resultat == {"fait": "get_page_text"} and ext.accords == 1, (resultat, ext.accords))
verifier("Claude : hôte joignable, prise vue occupée", g.hote_joignable() and g.prise_occupee(prise))

ext2 = FausseExtension()
verifier("2e hôte : prise occupée, dit à son extension",
         attendre(lambda: any(m.get("type") == "bonjour" and m.get("occupe") for m in ext2.recus)))
ext2.arreter()
verifier("2e hôte arrêté : la prise du 1er est intacte", g.hote_joignable())

verifier("arrêt de Firefox : l'hôte s'arrête", ext.arreter() == 0)
verifier("arrêt : prise.json effacé", attendre(lambda: not prise.exists(), 3))

# Un faux hôte reprend un port et un prise.json traînant : il ne doit rien apprendre
faux = socket.socket()
faux.bind(("127.0.0.1", 0))
faux.listen(1)
g.ecrire_fichier(prise, json.dumps({"port": faux.getsockname()[1], "cle": "11" * 32, "pid": os.getpid()}), 0o600)
vu = []


def faux_hote():
    c, _ = faux.accept()
    f = c.makefile("rwb")
    vu.append(f.readline())
    f.write(json.dumps({"type": "defi", "alea": "b" * 32, "preuve": "0" * 64}).encode() + b"\n")
    f.flush()
    vu.append(f.readline())
    c.close()


threading.Thread(target=faux_hote, daemon=True).start()
try:
    g.joindre_hote(3)
    verifier("faux hôte : refusé", False, "accepté")
except g.FirefoxAbsent:
    verifier("faux hôte : refusé (Firefox absent)", True)
time.sleep(0.2)
verifier("faux hôte : n'a reçu ni preuve ni autorisation",
         len(vu) == 2 and b"preuve" not in vu[0] and vu[1] == b""
         and g.lire_autorisation().encode() not in b"".join(vu), vu)
faux.close()

# prise.json laissé par un hôte mort (Firefox tué) : ignoré et effacé, sans attendre
mort = subprocess.Popen([sys.executable, "-c", "pass"])
mort.wait()
g.ecrire_fichier(prise, json.dumps({"port": 9, "cle": "11" * 32, "pid": mort.pid}), 0o600)
verifier("prise.json d'un hôte mort : ignoré (pas effacé : un nouvel hôte a pu le remplacer)",
         g.lire_prise(prise) is None and prise.exists())
prise.unlink()
verifier("diagnostic : aucun chemin du compte dans la commande proposée",
         str(MAISON) not in g.commande_diagnostic(), g.commande_diagnostic())

print(f"=== {len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
