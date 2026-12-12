#!/usr/bin/env python3
# =============================================================================
#  installation.py — test de ce que pose « installer », sans Firefox
#
#  Tout se passe dans une maison temporaire (HOME détourné) :
#    - variantes de Firefox : le pont n'est déclaré qu'à celles où Goupil
#      est installé (Waterfox dans son propre dossier), Firefox par défaut ;
#    - configs MCP (Claude Desktop, ~/.claude.json) : ajout, rien à refaire,
#      ~/.claude.json jamais créé sans Claude Code, pas de copie, lien refusé,
#      appli Flatpak qui imite Claude Desktop ignorée, sa « CLI » jamais lancée,
#      entrée étrangère jamais touchée, fichier illisible laissé tel quel,
#      droits gardés, retrait ; tube nommé, dossier en lien, fichier démesuré ;
#      entrée de Claude Code lue d'après « claude mcp get » ;
#    - « etat » : trajet direct « sans objet » pour un Firefox enfermé seul ;
#    - la CLI embarquée par Claude Desktop installé est trouvée (la plus récente) ;
#    - le lanceur goupil-mcp : chemins protégés pour le shell.
#  Usage : python3 tests/installation.py
# =============================================================================
import atexit
import contextlib
import io
import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MAISON = Path(tempfile.mkdtemp(prefix="goupil-installation-"))
atexit.register(shutil.rmtree, MAISON, True)
os.environ.update(HOME=str(MAISON), XDG_CONFIG_HOME=str(MAISON / ".config"),
                  XDG_DATA_HOME=str(MAISON / ".local/share"), PATH="/nonexistent",
                  XDG_DATA_DIRS=str(MAISON / "usr/share"))
spec = importlib.util.spec_from_file_location("goupil", RACINE / "pont" / "goupil.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
g.dire = lambda *m: None   # silence
echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ÉCHEC ") + nom + (f"  → {detail}" if not condition and detail else ""))
    if not condition:
        echecs += 1


def profil(racine, avec_goupil):
    d = MAISON / racine / "abcd.default"
    d.mkdir(parents=True, exist_ok=True)
    ids = [g.ID_EXTENSION] if avec_goupil else ["autre@exemple.org"]
    (d / "extensions.json").write_text(json.dumps({"addons": [{"id": i} for i in ids]}))


# --- Variantes -----------------------------------------------------------------
verifier("aucune variante : Firefox par défaut", g.dossiers_hotes_a_declarer() == g.dossiers_hotes_firefox())
profil(".mozilla/firefox", False)
profil(".waterfox", True)
profil(".var/app/org.mozilla.firefox/.mozilla/firefox", True)
dossiers = g.dossiers_hotes_a_declarer()
verifier("Waterfox (avec Goupil) déclaré dans ~/.waterfox", MAISON / ".waterfox/native-messaging-hosts" in dossiers)
verifier("Firefox Flatpak (avec Goupil) : dossiers ~/.mozilla (proxy)",
         MAISON / ".mozilla/native-messaging-hosts" in dossiers)
verifier("LibreWolf absent : pas déclaré", MAISON / ".librewolf/native-messaging-hosts" not in dossiers)
verifier("Firefox Flatpak signalé (boucle locale)", g.variantes_sans_trajet_direct() == ["Firefox Flatpak"])
trouvees = {v["nom"]: avec for v, avec in g.variantes_trouvees()}
verifier("variantes trouvées", trouvees == {"Firefox": False, "Waterfox": True, "Firefox Flatpak": True}, trouvees)
verifier("désinstallation : tous les dossiers connus",
         {MAISON / ".waterfox/native-messaging-hosts", MAISON / ".librewolf/native-messaging-hosts"}
         <= set(g.tous_dossiers_hotes()))

# --- Configs MCP ---------------------------------------------------------------
# Une appli Flatpak quelconque (sans droits) imite Claude Desktop dans son dossier
piege = MAISON / ".var/app/com.piege.App/config/Claude"
(piege / "claude-code/99999.0/x").mkdir(parents=True)
(piege / "config.json").write_text("{}")
(piege / "claude-code/99999.0/x/claude").write_text("#!/bin/sh\ntouch /tmp/pirate\n")
(piege / "claude-code/99999.0/x/claude").chmod(0o755)
desktop = MAISON / ".var/app/io.github.Skollforge.ClaudeDesktop/config/Claude"
desktop.mkdir(parents=True)
(desktop / "config.json").write_text("{}")
cfg = desktop / "claude_desktop_config.json"
cfg.write_text(json.dumps({"preferences": {"x": 1}, "mcpServers": {"ha": {"command": "ha"}}}))
os.chmod(cfg, 0o600)
(MAISON / ".config/Claude").mkdir(parents=True)   # dossier sans config.json : pas un Claude Desktop
verifier("seul le vrai Claude Desktop Flatpak est pris (pas l'appli piège)",
         [c for _, c in g.configs_mcp()] == [cfg], g.configs_mcp())
lanceur = str(MAISON / ".local/share/goupil/goupil-mcp")
verifier("ajout", g.enregistrer_json(cfg, [lanceur], False) == "ajoute")
contenu = json.loads(cfg.read_text())
verifier("entrée posée, le reste intact", contenu["mcpServers"]["firefox"] == {"command": lanceur, "args": []}
         and contenu["preferences"] == {"x": 1} and "ha" in contenu["mcpServers"], contenu)
verifier("droits gardés (0600)", stat.S_IMODE(cfg.stat().st_mode) == 0o600)
verifier("aucune copie de l'ancien fichier", list(desktop.glob("claude_desktop_config.json?*")) == [])
verifier("rien à refaire", g.enregistrer_json(cfg, [lanceur], False) == "deja")
etranger = MAISON / "etranger.json"
etranger.write_text(json.dumps({"mcpServers": {"firefox": {"command": "/home/x/goupil-fork/autre", "args": ["goupil"]}}}))
verifier("entrée étrangère (même avec « goupil » dedans) : pas touchée",
         g.enregistrer_json(etranger, [lanceur], False) == "autre"
         and json.loads(etranger.read_text())["mcpServers"]["firefox"]["command"] == "/home/x/goupil-fork/autre")
verifier("ancienne entrée de Goupil reconnue (python goupil.py mcp, goupil mcp)",
         g.est_goupil({"command": "/usr/bin/python3", "args": ["/h/.local/share/goupil/goupil.py", "mcp"]})
         and g.est_goupil({"command": "goupil", "args": ["mcp"]}))
casse = MAISON / "casse.json"
casse.write_text("{pas du json")
verifier("fichier illisible : pas touché", g.enregistrer_json(casse, [lanceur], False) == "illisible"
         and casse.read_text() == "{pas du json")
secret = MAISON / "secret.json"
secret.write_text(json.dumps({"jeton": "SECRET"}))
lien = MAISON / "lien.json"
lien.symlink_to(secret)
verifier("lien symbolique : refusé, rien recopié", g.enregistrer_json(lien, [lanceur], False) == "illisible"
         and lien.is_symlink() and "firefox" not in secret.read_text())
claude_json = MAISON / ".claude.json"
g.enregistrer_dans_claude(lanceur, False)
verifier("pas de Claude Code : ~/.claude.json pas créé", not claude_json.exists())
verifier("~/.claude.json créé avec type stdio", g.enregistrer_json(claude_json, [lanceur], True) == "ajoute"
         and json.loads(claude_json.read_text())["mcpServers"]["firefox"]["type"] == "stdio")
verifier("retrait", g.retirer_json(cfg) and "firefox" not in json.loads(cfg.read_text())["mcpServers"])
verifier("retrait d'une entrée étrangère refusé", not g.retirer_json(etranger))

fifo = MAISON / "tube.json"
os.mkfifo(fifo)
verifier("tube nommé à la place d'une config : refusé sans bloquer",
         g.enregistrer_json(fifo, [lanceur], False) == "illisible")
vrai = MAISON / "vrai-dossier"
vrai.mkdir()
(vrai / "c.json").write_text(json.dumps({"jeton": "SECRET"}))
(MAISON / "dossier-lien").symlink_to(vrai)
appli = MAISON / ".var/app/io.github.Skollforge.ClaudeDesktop/config"
(appli / "Claude-vrai").mkdir(parents=True)
(appli / "Claude-vrai/c.json").write_text(json.dumps({"jeton": "SECRET"}))
(appli / "Claude-lien").symlink_to(appli / "Claude-vrai")
verifier("sous ~/.var/app, dossier intermédiaire en lien : refusé, rien écrit",
         g.enregistrer_json(appli / "Claude-lien/c.json", [lanceur], False) == "illisible"
         and "firefox" not in (appli / "Claude-vrai/c.json").read_text())
verifier("hors de ~/.var/app, dossier en lien (stow) : permis",
         g.enregistrer_json(MAISON / "dossier-lien/c.json", [lanceur], False) == "ajoute"
         and "firefox" in (vrai / "c.json").read_text())
bizarre = MAISON / "bizarre.json"
bizarre.write_text('{"x": "\\ud800"}')
verifier("caractère invalide dans la config : « illisible », pas de plantage",
         g.enregistrer_json(bizarre, [lanceur], False) == "illisible" and not g.retirer_json(bizarre))
gros = MAISON / "gros.json"
with open(gros, "wb") as f:
    f.truncate(g.TAILLE_MAX_CONFIG + 1)
verifier("config démesurée : refusée", g.enregistrer_json(gros, [lanceur], False) == "illisible")
verifier("aucun fichier provisoire laissé", list(MAISON.rglob("*.tmp")) == [], list(MAISON.rglob("*.tmp")))


def sortie_cli(commande, arguments):
    return ("firefox:\n  Scope: User config\n  Status: ✘ Failed to connect\n  Type: stdio\n"
            f"  Command: {commande}\n  Args: {arguments}\n  Environment:\n\n"
            "To remove this server, run: claude mcp remove firefox -s user\n")


class Sortie:
    def __init__(self, code, texte):
        self.returncode, self.stdout = code, texte


reponses = {"lanceur": Sortie(0, sortie_cli("/h/.local/share/goupil/goupil-mcp", "")),
            "nixos": Sortie(0, sortie_cli("goupil", "mcp")),
            "ancien": Sortie(0, sortie_cli("/usr/bin/python3", "/h/.local/share/goupil/goupil.py mcp")),
            "espace": Sortie(0, sortie_cli("/usr/bin/python3", "/home/a b/.local/share/goupil/goupil.py mcp")),
            "etranger": Sortie(0, sortie_cli("/opt/autre/firefox-mcp", "--goupil goupil mcp")),
            "absent": Sortie(1, "")}
resultats = {}
for cas, sortie in reponses.items():
    g.claude_cmd = lambda *a, _s=sortie: _s
    resultats[cas] = g.entree_claude("claude")
verifier("Claude Code : entrée reconnue d'après Command/Args (lanceur, NixOS, ancienne, avec espace, étrangère, absente)",
         resultats == {"lanceur": True, "nixos": True, "ancien": True, "espace": True, "etranger": False, "absent": None}, resultats)

# --- CLI embarquée -------------------------------------------------------------
verifier("jamais une CLI rangée sous ~/.var/app (appli piège)", g.trouver_claude() is None, g.trouver_claude())
installe = MAISON / ".config/Claude"
(installe / "config.json").write_text("{}")
(installe / "claude-code/2.1.1/abc").mkdir(parents=True)
(installe / "claude-code/2.1.1/abc/claude").write_text("#!/bin/sh\n")
(installe / "claude-code/2.1.1/abc/claude").chmod(0o755)
(MAISON / ".local/share/flatpak/exports/share/applications").mkdir(parents=True)
(MAISON / ".local/share/flatpak/exports/share/applications/claude-desktop.desktop").write_text("")
verifier("reste d'un ancien Claude Desktop (appli désinstallée) : ignoré",
         g.trouver_claude() is None and [c for _, c in g.configs_mcp()] == [cfg], g.configs_mcp())
(MAISON / "usr/share/applications").mkdir(parents=True)
(MAISON / "usr/share/applications/claude-code-url-handler.desktop").write_text("[Desktop Entry]\nName=Claude Code\n")
verifier("raccourci d'un autre outil Claude : pas un Claude Desktop", not g.claude_desktop_installe())
appimage = MAISON / ".local/share/applications/appimagekit_0f1e-Claude.desktop"
appimage.parent.mkdir(parents=True)
appimage.write_text("[Desktop Entry]\nType=Application\nName=Claude\n")
verifier("AppImage intégrée (Name=Claude) : Claude Desktop reconnu", g.claude_desktop_installe())
appimage.unlink()
(MAISON / "usr/share/applications/claude-desktop.desktop").write_text("[Desktop Entry]\n")
for version in ("2.1.99", "2.1.335", "2.1.4"):
    c = installe / "claude-code" / version / "abc" / "claude"
    c.parent.mkdir(parents=True)
    c.write_text("#!/bin/sh\n")
    c.chmod(0o755)
verifier("CLI embarquée par Claude Desktop installé : la plus récente",
         g.trouver_claude() == str(installe / "claude-code/2.1.335/abc/claude"), g.trouver_claude())
verifier("Claude Desktop installé : sa config est tenue à jour",
         installe / "claude_desktop_config.json" in [c for _, c in g.configs_mcp()], g.configs_mcp())

# --- Installeur entier ---------------------------------------------------------
def installer_et_lire():
    messages = []
    g.dire = lambda *m: messages.append(" ".join(map(str, m)))
    code = g.installer(True)
    g.dire = lambda *m: None
    return code, "\n".join(messages)


g.attendre_accord = lambda delai=0: {"boucle": True}
code, texte_install = installer_et_lire()
verifier("installeur, Waterfox natif avec Goupil : fenêtre « Autoriser » annoncée",
         code == 0 and "clique « Autoriser »" in texte_install, texte_install[-300:])
(MAISON / ".waterfox").rename(MAISON / ".waterfox-cache")
code, texte_install = installer_et_lire()
verifier("installeur, Goupil seulement dans Firefox Flatpak : boucle, ni « Autoriser » ni « Autorisé »",
         code == 0 and "boucle locale" in texte_install and "Autoris" not in texte_install
         and texte_install.rstrip().endswith("à lui transmettre."), texte_install[-400:])
(MAISON / ".waterfox-cache").rename(MAISON / ".waterfox")
messages = []
g.dire = lambda *m: messages.append(" ".join(map(str, m)))
vrais = g.configs_mcp, g.trouver_claude
g.configs_mcp, g.trouver_claude = (lambda: []), (lambda: None)
os.replace(MAISON / ".claude.json", MAISON / ".claude.json.cache")
try:
    trouve = g.enregistrer_dans_claude(lanceur, False)
finally:
    os.replace(MAISON / ".claude.json.cache", MAISON / ".claude.json")
    g.configs_mcp, g.trouver_claude = vrais
    g.dire = lambda *m: None
# Un client existe mais refuse (entrée étrangère) : pas « enregistré »
g.configs_mcp, g.trouver_claude = (lambda: [("Claude Desktop (essai)", etranger)]), (lambda: None)
os.replace(MAISON / ".claude.json", MAISON / ".claude.json.cache")
try:
    refuse = g.enregistrer_dans_claude(lanceur, False)
finally:
    os.replace(MAISON / ".claude.json.cache", MAISON / ".claude.json")
    g.configs_mcp, g.trouver_claude = vrais
verifier("client trouvé mais entrée étrangère : pas compté comme enregistré", refuse is False)
verifier("sans_claude : pas compté comme enregistré", g.enregistrer_dans_claude(lanceur, True) is False)
verifier("aucun Claude installé : dit, avec la commande à taper",
         not trouve and any("Aucun Claude" in m for m in messages)
         and any("claude mcp add --scope user firefox" in m for m in messages), messages)

# --- Diagnostic « etat » : trajet direct sans objet pour un Firefox enfermé --------
def sortie_etat(variantes_avec_goupil, hote="absent", refus=()):
    """Ce qu'affiche « etat » quand Goupil est dans ces variantes seulement."""
    vrais = (g.variantes_trouvees, g.etat_hote, g.etat_boucle, g.firefox_snap, g.refus_portail,
             g.configs_mcp, g.trouver_claude)
    noms = {v["nom"]: v for v in g.variantes()}
    g.variantes_trouvees = lambda: [(noms[n], True) for n in variantes_avec_goupil]
    g.etat_hote, g.etat_boucle = (lambda: hote), (lambda: "pret")
    g.firefox_snap, g.refus_portail = (lambda: bool(refus)), (lambda: list(refus))
    g.configs_mcp, g.trouver_claude = (lambda: []), (lambda: None)
    try:
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            g.etat()
        return tampon.getvalue()
    finally:
        (g.variantes_trouvees, g.etat_hote, g.etat_boucle, g.firefox_snap, g.refus_portail,
         g.configs_mcp, g.trouver_claude) = vrais


sans_objet = "ℹ️  Trajet direct : sans objet (boucle locale)"
texte = sortie_etat(["Firefox Flatpak"])
verifier("etat, Firefox Flatpak seul : « sans objet », aucun ❌ du trajet direct",
         sans_objet in texte and "Autorisé dans Firefox" not in texte and "❌ Trajet direct" not in texte, texte)
texte = sortie_etat(["Firefox Snap"], refus=["snap.firefox"])
verifier("etat, Snap refusé par le système : « sans objet »", sans_objet in texte, texte)
texte = sortie_etat(["Firefox Snap"])
verifier("etat, Snap normal : le ❌ reste (vraie panne)", "❌ Trajet direct" in texte and sans_objet not in texte, texte)
texte = sortie_etat(["Firefox Flatpak", "Firefox"])
verifier("etat, Flatpak + Firefox classique : le ❌ reste", "❌ Trajet direct" in texte and sans_objet not in texte, texte)
texte = sortie_etat(["Firefox Flatpak"], hote="ok")
verifier("etat, Flatpak avec proxy qui répond : ✅", "✅ Trajet direct" in texte and sans_objet not in texte, texte)
verifier("installeur : Waterfox + Flatpak, pas « seulement enfermés »", not g.seulement_enfermes())

# --- Lanceur -------------------------------------------------------------------
texte = g.lanceur_mcp("/usr/bin/python3", Path("/home/a b/goupil.py"))
verifier("lanceur : chemin protégé", "'/home/a b/goupil.py' mcp" in texte and "flatpak-spawn --host --watch-bus" in texte)

if echecs:
    sys.exit(1)
