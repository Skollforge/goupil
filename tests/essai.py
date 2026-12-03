#!/usr/bin/env python3
# =============================================================================
#  essai.py — test de bout en bout : se comporte comme Claude Code
#
#  Lancé par tests/lancer.sh (qui prépare tout). À la main :
#    prérequis : le pont tourne, l'extension est appairée et connectée, la page
#    de test est servie sur http://127.0.0.1:47700/page.html, « localhost » est
#    dans les sites interdits de l'extension.
#    lancement : GOUPIL_JETON=… python3 essai.py [port_du_pont]
# =============================================================================
import asyncio
import json
import os
import re
import sys
import urllib.error
import urllib.request

import websockets
from mcp import ClientSession

# Client HTTP de MCP : SDK 1.x (en-têtes en paramètre) ou 2.x (client httpx2)
try:
    from mcp.client.streamable_http import streamablehttp_client

    def client_mcp(url, entetes):
        return streamablehttp_client(url, headers=entetes)
except ImportError:
    import httpx2
    from mcp.client.streamable_http import streamable_http_client

    def client_mcp(url, entetes):
        return streamable_http_client(url, http_client=httpx2.AsyncClient(headers=entetes))

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 47615
JETON = os.environ["GOUPIL_JETON"]
PAGE = "http://127.0.0.1:47700/page.html"
PAGE_INTERDITE = "http://localhost:47700/page.html"
echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ÉCHEC ") + nom + (f"  → {detail[:300]}" if not condition and detail else ""))
    if not condition:
        echecs += 1


def http(chemin, jeton=None, donnees=None):
    """Requête HTTP brute ; renvoie (statut, corps)."""
    entetes = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if jeton is not None:
        entetes["Authorization"] = "Bearer " + jeton
    requete = urllib.request.Request(f"http://127.0.0.1:{PORT}{chemin}", data=donnees, headers=entetes)
    try:
        with urllib.request.urlopen(requete, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


async def securite():
    """Les portes doivent rester fermées aux intrus."""
    initialisation = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "intrus", "version": "0"}}}).encode()

    statut, _ = http("/mcp", None, initialisation)
    verifier("/mcp sans jeton refusé", statut == 403, str(statut))
    statut, _ = http("/mcp", "goupil_faux", initialisation)
    verifier("/mcp avec un faux jeton refusé", statut == 403, str(statut))

    statut, corps = http("/etat")
    verifier("/etat sans jeton ne dit rien", statut == 200 and json.loads(corps) == {"ok": True}, corps)
    statut, corps = http("/etat", JETON)
    verifier("/etat avec jeton : extension connectée", json.loads(corps).get("extension") is True, corps)

    # Page web (mauvaise Origin) : refusée d'emblée
    try:
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws", origin="https://site-pirate.example") as ws:
            await asyncio.wait_for(ws.recv(), 3)
        verifier("/ws refuse une page web", False, "connexion acceptée")
    except Exception:
        verifier("/ws refuse une page web", True)

    # Fausse extension : bonne Origin, mais pas la clé
    ferme, defi = False, {}
    try:
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws", origin="moz-extension://fausse") as ws:
            defi = json.loads(await asyncio.wait_for(ws.recv(), 3))
            await ws.send(json.dumps({"type": "preuve", "nonce": "0" * 32, "preuve": "0" * 64, "version": "x"}))
            await asyncio.wait_for(ws.recv(), 3)  # doit lever ConnectionClosed
    except websockets.ConnectionClosed:
        ferme = True
    verifier("/ws ferme la porte à une fausse extension", ferme and defi.get("type") == "defi")

    statut, corps = http("/etat", JETON)
    verifier("la vraie extension n'a pas été chassée", json.loads(corps).get("extension") is True, corps)


async def outils():
    entetes = {"Authorization": "Bearer " + JETON}
    async with client_mcp(f"http://127.0.0.1:{PORT}/mcp", entetes) as flux:
        async with ClientSession(flux[0], flux[1]) as s:
            await s.initialize()

            async def appel(outil, **args):
                r = await s.call_tool(outil, args)
                texte = "\n".join(c.text for c in r.content if c.type == "text")
                images = [c for c in r.content if c.type == "image"]
                return bool(getattr(r, "is_error", getattr(r, "isError", False))), texte, images

            async def texte_page():
                return (await appel("get_page_text", tabId=tab))[1]

            noms = {t.name for t in (await s.list_tools()).tools}
            verifier("12 outils exposés, sans javascript_tool",
                     len(noms) == 12 and "javascript_tool" not in noms, str(noms))

            err, t, _ = await appel("tabs_context", createIfEmpty=True)
            verifier("tabs_context", not err and "tabId" in t, t)
            tab = int(re.search(r"tabId (\d+)", t).group(1))

            err, t, _ = await appel("navigate", url=PAGE, tabId=tab)
            verifier("navigate", not err and "Banc d'essai" in t, t)

            err, t, _ = await appel("read_page", tabId=tab, filter="interactive")
            verifier("read_page interactive", not err and "textbox \"Nom\"" in t and "button \"Envoyer\"" in t, t)

            def ref_de(texte, motif):
                m = re.search(motif + r'.*?\[(ref_\d+)\]', texte)
                return m.group(1) if m else None
            ref_nom, ref_pays = ref_de(t, 'textbox "Nom"'), ref_de(t, "combobox")
            ref_accord, ref_mdp = ref_de(t, "checkbox"), ref_de(t, '"Mot de passe"')
            ref_carte = ref_de(t, 'clickable "Carte cliquable"')
            verifier("carte détectée comme cliquable", ref_carte is not None, t)

            err, t, _ = await appel("read_page", tabId=tab)
            verifier("read_page all", not err and 'heading "Banc d\'essai"' in t and "Ligne 3" in t, t)

            err, t, _ = await appel("find", query="search bar", tabId=tab)
            verifier("find", not err and t.splitlines()[0].startswith("searchbox"), t)

            err, t, _ = await appel("form_input", ref=ref_nom, value="Zorglub", tabId=tab)
            verifier("form_input texte", not err, t)
            err, t, _ = await appel("form_input", ref=ref_pays, value="Belgique", tabId=tab)
            verifier("form_input select", not err and "Belgique" in t, t)
            err, t, _ = await appel("form_input", ref=ref_accord, value=True, tabId=tab)
            verifier("form_input case", not err and "cochée" in t, t)
            err, t, _ = await appel("read_page", tabId=tab, filter="interactive")
            verifier("valeurs posées visibles", 'value="Zorglub"' in t and 'value="Belgique"' in t and "checked" in t, t)

            # --- Mots de passe : jamais écrits par Goupil ---
            err, t, _ = await appel("form_input", ref=ref_mdp, value="secret", tabId=tab)
            verifier("form_input refuse un mot de passe", err and "mot de passe" in t, t)
            await appel("computer", action="left_click", ref=ref_mdp, tabId=tab)
            err, t, _ = await appel("computer", action="type", text="secret", tabId=tab)
            verifier("type refuse un mot de passe", err and "mot de passe" in t, t)
            err, t, _ = await appel("computer", action="key", text="a", tabId=tab)
            verifier("key (caractère) refuse un mot de passe", err and "mot de passe" in t, t)
            err, t, _ = await appel("computer", action="key", text="Tab", tabId=tab)
            verifier("key Tab reste permis", not err, t)

            err, t, _ = await appel("computer", action="left_click", ref=ref_carte, tabId=tab)
            verifier("clic par ref", not err and "carte cliquée" in await texte_page(), t)
            await appel("computer", action="left_click", ref=ref_nom, tabId=tab)
            await appel("computer", action="key", text="ctrl+a Backspace", tabId=tab)
            err, t, _ = await appel("computer", action="type", text="Bob", tabId=tab)
            verifier("type", not err, t)
            texte = await texte_page()
            verifier("saisie vue par la page", "input nom=Bob" in texte, texte)

            err, t, _ = await appel("computer", action="key", text="Enter", tabId=tab)
            verifier("Entrée soumet le formulaire", "formulaire soumis" in await texte_page(), t)

            err, t, imgs = await appel("computer", action="screenshot", tabId=tab)
            verifier("capture d'écran", not err and len(imgs) == 1, t)
            repere = re.search(r"repère (\d+)×(\d+)", t)
            fw, fh = int(repere.group(1)), int(repere.group(2))

            # Clic par coordonnées : la page publie le centre de la carte
            cx, cy, w, h = map(int, re.search(r"geo (\d+) (\d+) (\d+) (\d+) geo", await texte_page()).groups())
            err, t, _ = await appel("computer", action="left_click", coordinate=[cx * fw / w, cy * fh / h], tabId=tab)
            verifier("clic par coordonnées", not err and "Carte cliquable" in t, t)
            verifier("deux clics comptés", (await texte_page()).count("carte cliquée") == 2)

            err, t, imgs = await appel("computer", action="zoom", region=[0, 0, 200, 100], tabId=tab)
            verifier("zoom", not err and len(imgs) == 1, t)

            err, t, _ = await appel("computer", action="scroll", coordinate=[fw / 2, fh / 2], scroll_direction="down", tabId=tab)
            verifier("scroll", not err and "Position" in t, t)

            err, t, _ = await appel("computer", action="wait", duration=0.2, tabId=tab)
            verifier("wait", not err, t)

            err, t, _ = await appel("get_page_text", tabId=tab)
            verifier("get_page_text", not err and "Carte cliquable" in t, t)

            err, t, _ = await appel("read_console_messages", tabId=tab, pattern="test")
            verifier("console", not err and "page de test chargée" in t and "[error]" in t, t)

            err, t, _ = await appel("read_network_requests", tabId=tab, urlPattern="page")
            verifier("réseau", not err and "page.js" in t, t)

            err, t, _ = await appel("resize_window", width=1200, height=800, tabId=tab)
            verifier("resize_window", not err, t)

            # --- Navigation encadrée ---
            err, t, _ = await appel("navigate", url="javascript:alert(1)", tabId=tab)
            verifier("navigate refuse javascript:", err and "http" in t, t)
            err, t, _ = await appel("navigate", url="file:///etc/passwd", tabId=tab)
            verifier("navigate refuse file:", err, t)
            err, t, _ = await appel("navigate", url=PAGE_INTERDITE, tabId=tab)
            verifier("navigate refuse un site interdit", err and "interdit" in t, t)

            err, t, _ = await appel("navigate", url="back", tabId=tab)
            verifier("navigate back", not err, t)

            err, t, _ = await appel("tabs_create")
            verifier("tabs_create", not err and "Nouvel onglet" in t, t)
            nouveau = int(re.search(r"tabId (\d+)\.", t).group(1))
            err, t, _ = await appel("tabs_close", tabId=nouveau)
            verifier("tabs_close", not err, t)

            err, t, _ = await appel("read_page", tabId=999999)
            verifier("onglet hors groupe refusé", err, t)


async def main():
    await securite()
    await outils()
    print(f"\n{'Tout est OK' if not echecs else f'{echecs} échec(s)'}")
    sys.exit(1 if echecs else 0)


asyncio.run(main())
