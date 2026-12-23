#!/usr/bin/env python3
# =============================================================================
#  essai.py — test de bout en bout : se comporte comme Claude Code
#
#  Lancé par tests/lancer.sh (qui prépare tout : dossiers temporaires,
#  Firefox sans écran avec l'extension de test, pont installé et autorisé).
#  Il lance « goupil.py mcp » exactement comme le ferait Claude Code et lui
#  parle MCP (un message JSON par ligne), avec la seule bibliothèque standard.
#
#  Prérequis : page de test servie sur http://127.0.0.1:47700/page.html,
#  « localhost » dans les sites interdits de l'extension.
# =============================================================================
import hashlib
import json
import tomllib
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
PONT = ICI / "pont" / "goupil.py"
PAGE = "http://127.0.0.1:47700/page.html"
PAGE_INTERDITE = "http://localhost:47700/page.html"
echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ÉCHEC ") + nom + (f"  → {str(detail)[:300]}" if not condition and detail else ""))
    if not condition:
        echecs += 1


class ClientMCP:
    """Un client MCP minimal, comme Claude Code : lance « goupil.py mcp »."""

    def __init__(self, version="2026-07-28"):
        self.version = version
        self.numero = 0
        self.processus = subprocess.Popen([sys.executable, str(PONT), "mcp"], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, text=True)

    def requete(self, methode, params=None):
        self.numero += 1
        params = dict(params or {})
        if self.version:   # génération moderne : la version dans chaque requête
            params["_meta"] = {"io.modelcontextprotocol/protocolVersion": self.version}
        self.processus.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.numero, "method": methode,
                                               "params": params}) + "\n")
        self.processus.stdin.flush()
        return json.loads(self.processus.stdout.readline())

    def outils(self):
        return self.requete("tools/list")["result"]["tools"]

    def fermer(self):
        self.processus.stdin.close()
        self.processus.wait(10)


client = None


def appel(outil, **args):
    r = client.requete("tools/call", {"name": outil, "arguments": args})["result"]
    texte = "\n".join(c["text"] for c in r["content"] if c["type"] == "text")
    images = [c for c in r["content"] if c["type"] == "image"]
    return bool(r.get("isError")), texte, images


def protocole():
    """Les deux générations de MCP, et les demandes hors des clous."""
    ancien = ClientMCP(version=None)
    r = ancien.requete("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "essai", "version": "0"}})
    verifier("MCP ancien : initialize", r["result"]["protocolVersion"] == "2025-06-18", r)
    verifier("MCP ancien : tools/list", len(ancien.outils()) == 13)
    ancien.fermer()

    moderne = ClientMCP()
    r = moderne.requete("server/discover")
    verifier("MCP moderne : server/discover", "2026-07-28" in r["result"]["supportedVersions"], r)
    moderne.version = "1900-01-01"
    r = moderne.requete("tools/list")
    verifier("MCP : version inconnue refusée (-32022)", r.get("error", {}).get("code") == -32022, r)
    moderne.version = "2026-07-28"
    r = moderne.requete("tools/call", {"name": "javascript_tool", "arguments": {}})
    verifier("MCP : outil inconnu refusé", r.get("error", {}).get("code") == -32602, r)
    moderne.fermer()


def prise():
    """La prise privée : droits, et rien d'autre que les outils ne passe."""
    chemin = Path(os.environ["XDG_RUNTIME_DIR"]) / "goupil" / "pont.sock"
    verifier("prise lisible par toi seul (600)", (chemin.stat().st_mode & 0o777) == 0o600, oct(chemin.stat().st_mode))
    verifier("dossier de la prise en 700", (chemin.parent.stat().st_mode & 0o777) == 0o700)
    autorisation = (Path(os.environ["XDG_CONFIG_HOME"]) / "goupil" / "autorisation")
    verifier("autorisation lisible par toi seul (600)", (autorisation.stat().st_mode & 0o777) == 0o600)
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(10)
        s.connect(str(chemin))
        f = s.makefile("rwb")
        f.write(json.dumps({"type": "bonjour", "autorisation": autorisation.read_text().strip()}).encode() + b"\n")
        f.flush()
        verifier("prise : accueil avec l'autorisation", json.loads(f.readline()).get("ok") is True)
        f.write(json.dumps({"id": 7, "method": "eval", "params": {"code": "1"}}).encode() + b"\n")
        f.flush()
        r = json.loads(f.readline())
        verifier("prise : seuls les outils connus passent", "inconnu" in r.get("error", ""), r)


def empreinte():
    attendue = hashlib.sha256(PONT.read_bytes()).hexdigest()
    texte = (ICI / "extension" / "empreinte.js").read_text()
    verifier("empreinte.js à jour (sinon : outils/empreinte.sh)", attendue in texte, attendue)
    version = re.search(r'^VERSION = "(.*)"$', PONT.read_text(), re.M).group(1)
    # L'extension peut avancer seule (correctif sans toucher au pont) : ce qui
    # compte, c'est que l'empreinte annonce la version du pont livré.
    verifier("empreinte.js annonce la version du pont", f'version: "{version}"' in texte, version)
    projet = tomllib.loads((ICI / "pyproject.toml").read_text())["project"]["version"]
    verifier("pyproject.toml a la version du pont", projet == version, projet)


def outils():
    def texte_page():
        return appel("get_page_text", tabId=tab)[1]

    noms = {t["name"] for t in client.outils()}
    verifier("12 outils Firefox + goupil_appairer, sans javascript_tool",
             len(noms) == 13 and "goupil_appairer" in noms and "javascript_tool" not in noms, str(noms))

    err, t, _ = appel("tabs_context", createIfEmpty=True)
    verifier("lecture des pages pas accordée : action refusée, fenêtre annoncée",
             err and "pas accordée" in t and "Accorder" in t, t)
    err, t, _ = appel("tabs_context", createIfEmpty=True)
    verifier("tabs_context", not err and "tabId" in t, t)
    tab = int(re.search(r"tabId (\d+)", t).group(1))
    # Réglage par défaut : dans la fenêtre de l'utilisateur, en arrière-plan
    verifier("1er onglet de Claude en arrière-plan (l'utilisateur garde le sien)", "(actif)" not in t, t)

    err, t, _ = appel("navigate", url=PAGE, tabId=tab)
    verifier("navigate", not err and "Banc d'essai" in t, t)

    err, t, _ = appel("read_page", tabId=tab, filter="interactive")
    verifier("read_page interactive", not err and "textbox \"Nom\"" in t and "button \"Envoyer\"" in t, t)

    def ref_de(texte, motif):
        m = re.search(motif + r'.*?\[(ref_\d+)\]', texte)
        return m.group(1) if m else None
    ref_nom, ref_pays = ref_de(t, 'textbox "Nom"'), ref_de(t, "combobox")
    ref_accord, ref_mdp = ref_de(t, "checkbox"), ref_de(t, '"Mot de passe"')
    ref_carte = ref_de(t, 'clickable "Carte cliquable"')
    verifier("carte détectée comme cliquable", ref_carte is not None, t)

    err, t, _ = appel("read_page", tabId=tab)
    verifier("read_page all", not err and 'heading "Banc d\'essai"' in t and "Ligne 3" in t, t)

    err, t, _ = appel("find", query="search bar", tabId=tab)
    verifier("find", not err and t.splitlines()[0].startswith("searchbox"), t)

    err, t, _ = appel("form_input", ref=ref_nom, value="Zorglub", tabId=tab)
    verifier("form_input texte", not err, t)
    err, t, _ = appel("form_input", ref=ref_pays, value="Japon", tabId=tab)
    verifier("form_input select", not err and "Japon" in t, t)
    err, t, _ = appel("form_input", ref=ref_accord, value=True, tabId=tab)
    verifier("form_input case", not err and "cochée" in t, t)
    err, t, _ = appel("read_page", tabId=tab, filter="interactive")
    verifier("valeurs posées visibles", 'value="Zorglub"' in t and 'value="Japon"' in t and "checked" in t, t)

    # --- Mots de passe : jamais écrits par Goupil ---
    err, t, _ = appel("form_input", ref=ref_mdp, value="secret", tabId=tab)
    verifier("form_input refuse un mot de passe", err and "mot de passe" in t, t)
    appel("computer", action="left_click", ref=ref_mdp, tabId=tab)
    err, t, _ = appel("computer", action="type", text="secret", tabId=tab)
    verifier("type refuse un mot de passe", err and "mot de passe" in t, t)
    err, t, _ = appel("computer", action="key", text="a", tabId=tab)
    verifier("key (caractère) refuse un mot de passe", err and "mot de passe" in t, t)
    err, t, _ = appel("computer", action="key", text="Tab", tabId=tab)
    verifier("key Tab reste permis", not err, t)

    err, t, _ = appel("computer", action="left_click", ref=ref_carte, tabId=tab)
    verifier("clic par ref", not err and "carte cliquée" in texte_page(), t)
    err, t, _ = appel("find", query="Bouton tardif", tabId=tab)
    ref_tardif = ref_de(t, '"Bouton tardif"')
    err, t, _ = appel("computer", action="left_click", ref=ref_tardif, tabId=tab)
    verifier("clic vu par un écouteur posé après le mousedown", not err and "tardif cliqué" in texte_page(), t)
    err, t, _ = appel("find", query="Bouton remplacé", tabId=tab)
    ref_remplace = ref_de(t, '"Bouton remplacé"')
    err, t, _ = appel("computer", action="left_click", ref=ref_remplace, tabId=tab)
    verifier("clic sur un élément remplacé pendant l'appui", not err and "remplacé cliqué" in texte_page(), t)
    err, t, _ = appel("find", query="Bouton pointeur remplacé", tabId=tab)
    ref_pointeur = ref_de(t, '"Bouton pointeur remplacé"')
    err, t, _ = appel("computer", action="left_click", ref=ref_pointeur, tabId=tab)
    verifier("clic sur un élément remplacé dès le pointerdown", not err and "remplacé pointeur cliqué" in texte_page(), t)
    appel("computer", action="left_click", ref=ref_nom, tabId=tab)
    appel("computer", action="key", text="ctrl+a Backspace", tabId=tab)
    err, t, _ = appel("computer", action="type", text="Bob", tabId=tab)
    verifier("type", not err, t)
    texte = texte_page()
    verifier("saisie vue par la page", "input nom=Bob" in texte, texte)

    err, t, _ = appel("computer", action="key", text="Enter", tabId=tab)
    verifier("Entrée soumet le formulaire", "formulaire soumis" in texte_page(), t)

    err, t, imgs = appel("computer", action="screenshot", tabId=tab)
    verifier("capture d'écran", not err and len(imgs) == 1, t)
    verifier("capture d'un onglet en arrière-plan, signalée comme telle", "arrière-plan" in t, t)
    err, t2, _ = appel("tabs_context")
    verifier("la capture ne met pas l'onglet au premier plan", not err and "(actif)" not in t2, t2)
    repere = re.search(r"repère (\d+)×(\d+)", t)
    fw, fh = int(repere.group(1)), int(repere.group(2))

    # Clic par coordonnées : la page publie le centre de la carte
    cx, cy, w, h = map(int, re.search(r"geo (\d+) (\d+) (\d+) (\d+) geo", texte_page()).groups())
    err, t, _ = appel("computer", action="left_click", coordinate=[cx * fw / w, cy * fh / h], tabId=tab)
    verifier("clic par coordonnées", not err and "Carte cliquable" in t, t)
    verifier("deux clics comptés", (texte_page()).count("carte cliquée") == 2)

    err, t, imgs = appel("computer", action="zoom", region=[0, 0, 200, 100], tabId=tab)
    verifier("zoom", not err and len(imgs) == 1, t)

    err, t, _ = appel("computer", action="scroll", coordinate=[fw / 2, fh / 2], scroll_direction="down", tabId=tab)
    verifier("scroll", not err and "Position" in t, t)

    err, t, _ = appel("computer", action="wait", duration=0.2, tabId=tab)
    verifier("wait", not err, t)

    err, t, _ = appel("get_page_text", tabId=tab)
    verifier("get_page_text", not err and "Carte cliquable" in t, t)

    err, t, _ = appel("read_console_messages", tabId=tab, pattern="test")
    verifier("console", not err and "page de test chargée" in t and "[error]" in t, t)

    err, t, _ = appel("read_network_requests", tabId=tab, urlPattern="page")
    verifier("réseau", not err and "page.js" in t, t)

    err, t, _ = appel("resize_window", width=1200, height=800, tabId=tab)
    verifier("resize_window refusé dans la fenêtre de l'utilisateur", err and "utilisateur" in t, t)

    # --- Navigation encadrée ---
    err, t, _ = appel("navigate", url="javascript:alert(1)", tabId=tab)
    verifier("navigate refuse javascript:", err and "http" in t, t)
    err, t, _ = appel("navigate", url="file:///etc/passwd", tabId=tab)
    verifier("navigate refuse file:", err, t)
    err, t, _ = appel("navigate", url=PAGE_INTERDITE, tabId=tab)
    verifier("navigate refuse un site interdit", err and "interdit" in t, t)

    err, t, _ = appel("navigate", url="back", tabId=tab)
    verifier("navigate back", not err, t)

    err, t, _ = appel("tabs_create")
    verifier("tabs_create", not err and "Nouvel onglet" in t, t)
    nouveau = int(re.search(r"tabId (\d+)\.", t).group(1))
    verifier("tabs_create : onglet en arrière-plan", f"tabId {nouveau} (actif)" not in t, t)
    err, t, _ = appel("tabs_close", tabId=nouveau)
    verifier("tabs_close", not err, t)

    err, t, _ = appel("read_page", tabId=999999)
    verifier("onglet hors groupe refusé", err, t)


def main():
    global client
    empreinte()
    protocole()
    prise()
    client = ClientMCP()
    try:
        outils()
    finally:
        client.fermer()
    print(f"\n{'Tout est OK' if not echecs else f'{echecs} échec(s)'}")
    sys.exit(1 if echecs else 0)


main()
