#!/usr/bin/env python3
# =============================================================================
#  goupil.py — pont entre Claude Code (MCP) et l'extension Firefox
#
#  Un seul processus, un seul port, uniquement sur 127.0.0.1 :
#    /mcp : serveur MCP « streamable HTTP » pour Claude Code (sans état :
#           un redémarrage du pont ne casse pas les sessions de Claude)
#    /ws  : WebSocket où se connecte l'extension Firefox
#
#  Le pont ne fait que traduire : chaque outil MCP devient une requête
#  { id, method, params } envoyée à l'extension, qui répond
#  { id, result } ou { id, error }.
#
#  Sécurité : seuls Claude Code et la VRAIE extension peuvent parler au pont,
#  et l'extension n'obéit qu'au VRAI pont.
#    - /mcp exige le jeton « Authorization: Bearer … » (fichier
#           ~/.config/goupil/jeton, droits 600) ; il refuse aussi tout Host
#           autre que 127.0.0.1/localhost (anti « DNS rebinding ») et toute
#           requête venant d'une page web (Origin) ;
#    - /ws  n'accepte que l'en-tête Origin « moz-extension://… », puis le
#           pont et l'extension se prouvent MUTUELLEMENT qu'ils connaissent
#           la clé d'appairage (~/.config/goupil/cle-extension) par un
#           défi-réponse HMAC-SHA256 : la clé ne circule jamais.
#
#  Commandes : goupil [servir] | appairer | jeton | etat | renouveler jeton|cle
# =============================================================================
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import itertools
import json
import logging
import os
import re
import secrets
import sys
import urllib.request
from pathlib import Path
from typing import Any, Literal, Optional

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ImageContent, TextContent
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket, WebSocketDisconnect

# SDK MCP 1.x (FastMCP) ou 2.x (MCPServer, réglages HTTP passés à l'app)
# ToolError : erreur d'outil dont le MESSAGE est transmis à Claude (en 2.x,
# toute autre exception devient un vague « Error executing tool … »)
try:
    from mcp.server.mcpserver import MCPServer as ServeurMCP
    from mcp.server.mcpserver.exceptions import ToolError
    MCP_2 = True
except ImportError:
    from mcp.server.fastmcp import FastMCP as ServeurMCP
    from mcp.server.fastmcp.exceptions import ToolError
    MCP_2 = False

journal = logging.getLogger("goupil")

VERSION = "0.2.0"
PORT_PAR_DEFAUT = 47615

# Délai maximal pour que l'extension réponde au défi d'authentification
DELAI_POIGNEE = 10.0


# ---------------------------------------------------------------------------
#  Secrets : jeton de Claude Code et clé d'appairage de l'extension
#
#  Deux fichiers de ~/.config/goupil/ (dossier 700, fichiers 600), créés au
#  premier besoin avec 256 bits d'aléa. Relus à chaque usage : une commande
#  « goupil renouveler … » prend effet sans redémarrer le pont.
# ---------------------------------------------------------------------------
SECRETS = {
    # nom : (fichier, préfixe lisible)
    "jeton": ("jeton", "goupil_"),
    "cle": ("cle-extension", "GOUPIL-"),
}


def dossier_config() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "goupil"


def ecrire_secret(chemin: Path, valeur: str) -> None:
    """Écrit un secret de façon atomique, lisible par l'utilisateur seul."""
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(chemin.parent, 0o700)
    provisoire = chemin.with_name(chemin.name + ".tmp")
    # O_EXCL : on refuse de réutiliser un fichier provisoire existant
    try:
        os.unlink(provisoire)
    except FileNotFoundError:
        pass
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(valeur + "\n")
    os.replace(provisoire, chemin)


def secret(nom: str, renouveler: bool = False) -> str:
    """Renvoie le secret demandé (le crée s'il n'existe pas)."""
    fichier, prefixe = SECRETS[nom]
    chemin = dossier_config() / fichier
    if not renouveler:
        try:
            valeur = chemin.read_text().strip()
            if valeur:
                if chemin.stat().st_mode & 0o077:
                    os.chmod(chemin, 0o600)  # droits trop larges : on resserre
                return valeur
        except FileNotFoundError:
            pass
    valeur = prefixe + secrets.token_urlsafe(32)  # 32 octets = 256 bits
    ecrire_secret(chemin, valeur)
    return valeur


def hmac_hex(cle: str, texte: str) -> str:
    return hmac.new(cle.encode(), texte.encode(), hashlib.sha256).hexdigest()


# Délai maximal d'une action côté navigateur (le chargement d'une page lente
# compris). Au-delà, Claude reçoit une erreur claire au lieu d'attendre.
DELAI_ACTION = 90.0


class Extension:
    """Connexion à l'extension Firefox (une seule à la fois)."""

    def __init__(self) -> None:
        self.ws: Optional[WebSocket] = None
        self.version = "?"
        self.attentes: dict[int, asyncio.Future] = {}
        self.compteur = itertools.count(1)

    async def accueillir(self, ws: WebSocket) -> None:
        """Gère la vie d'une connexion WebSocket de l'extension."""
        origine = ws.headers.get("origin", "")
        if not origine.startswith("moz-extension://"):
            journal.warning("Connexion /ws refusée (Origin=%r)", origine)
            await ws.close(code=1008)  # 1008 = violation de politique
            return
        await ws.accept()

        # Défi-réponse AVANT tout le reste : une connexion non authentifiée
        # ne peut ni recevoir d'ordres ni chasser la vraie extension
        version = await self.authentifier(ws)
        if version is None:
            await ws.close(code=1008)
            return

        # Une nouvelle connexion remplace l'ancienne (Firefox relancé…)
        ancienne, self.ws = self.ws, ws
        self.version = version
        if ancienne is not None:
            await ancienne.close(code=1000)
        journal.info("Extension authentifiée et connectée (version %s)", version)

        try:
            while True:
                message = json.loads(await ws.receive_text())
                attente = self.attentes.pop(message.get("id"), None)
                if attente is not None and not attente.done():
                    attente.set_result(message)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if self.ws is ws:
                self.ws = None
                # Débloque les outils en cours : l'extension est partie
                for attente in self.attentes.values():
                    if not attente.done():
                        attente.set_exception(ErreurPilote("Connexion avec Firefox perdue."))
                self.attentes.clear()
            journal.info("Extension déconnectée")

    async def authentifier(self, ws: WebSocket) -> Optional[str]:
        """Preuves mutuelles de connaissance de la clé d'appairage.

        1. pont → extension : { type: "defi", nonce: Np }
        2. extension → pont : { type: "preuve", nonce: Ne, preuve: HMAC(clé, "goupil-extension|Np|Ne") }
        3. pont → extension : { type: "ok", preuve: HMAC(clé, "goupil-pont|Ne|Np") }
        Renvoie la version de l'extension, ou None si elle échoue.
        """
        nonce_pont = secrets.token_hex(16)
        try:
            await ws.send_text(json.dumps({"type": "defi", "nonce": nonce_pont, "version": VERSION}))
            reponse = json.loads(await asyncio.wait_for(ws.receive_text(), DELAI_POIGNEE))
        except (asyncio.TimeoutError, WebSocketDisconnect, RuntimeError, ValueError):
            journal.warning("Connexion /ws refusée : pas de réponse au défi")
            return None
        if not isinstance(reponse, dict) or reponse.get("type") != "preuve":
            journal.warning("Connexion /ws refusée : extension non appairée (lancer « goupil appairer »)")
            return None
        nonce_ext = str(reponse.get("nonce", ""))
        if not re.fullmatch(r"[0-9a-f]{32}", nonce_ext):
            journal.warning("Connexion /ws refusée : défi mal formé")
            return None
        cle = secret("cle")
        attendue = hmac_hex(cle, f"goupil-extension|{nonce_pont}|{nonce_ext}")
        if not hmac.compare_digest(attendue, str(reponse.get("preuve", ""))):
            journal.warning("Connexion /ws refusée : mauvaise clé d'appairage")
            return None
        await ws.send_text(json.dumps({"type": "ok", "preuve": hmac_hex(cle, f"goupil-pont|{nonce_ext}|{nonce_pont}")}))
        return str(reponse.get("version", "?"))[:20]

    async def appeler(self, methode: str, params: dict[str, Any]) -> Any:
        """Envoie une requête à l'extension et attend sa réponse."""
        if self.ws is None:
            raise ErreurPilote(
                "Firefox n'est pas connecté : vérifier que Firefox est ouvert, que "
                "l'extension « Goupil » est installée et que son badge "
                "n'est pas sur PAUSE (clic sur l'icône pour basculer)."
            )
        ident = next(self.compteur)
        attente = asyncio.get_running_loop().create_future()
        self.attentes[ident] = attente
        # On retire les paramètres absents : l'extension applique ses défauts
        params = {k: v for k, v in params.items() if v is not None}
        await self.ws.send_text(json.dumps({"id": ident, "method": methode, "params": params}))
        try:
            reponse = await asyncio.wait_for(attente, DELAI_ACTION)
        except asyncio.TimeoutError:
            raise ErreurPilote(f"Firefox n'a pas répondu en {DELAI_ACTION:.0f} s.")
        finally:
            self.attentes.pop(ident, None)
        if "error" in reponse:
            raise ErreurPilote(str(reponse["error"]))
        return reponse.get("result")


class ErreurPilote(Exception):
    """Erreur renvoyée telle quelle à Claude (message lisible)."""


extension = Extension()


def en_contenu(resultat: Any) -> list[TextContent | ImageContent]:
    """Transforme la réponse de l'extension en contenu MCP.

    L'extension renvoie soit du texte, soit { text, image: {data, mimeType} }.
    """
    if isinstance(resultat, dict) and "image" in resultat:
        contenu: list[TextContent | ImageContent] = []
        if resultat.get("text"):
            contenu.append(TextContent(type="text", text=resultat["text"]))
        image = resultat["image"]
        contenu.append(ImageContent(type="image", data=image["data"], mimeType=image["mimeType"]))
        return contenu
    if not isinstance(resultat, str):
        resultat = json.dumps(resultat, ensure_ascii=False, indent=1)
    return [TextContent(type="text", text=resultat)]


def reglages_http(port: int) -> dict[str, Any]:
    """Réglages du transport HTTP de MCP (identiques en 1.x et 2.x)."""
    return dict(
        stateless_http=True,   # pas de session : survit aux redémarrages du pont
        json_response=True,    # réponses JSON simples (pas de flux SSE)
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"],
            # Aucune page web n'est autorisée à appeler /mcp : Claude Code
            # n'envoie pas d'en-tête Origin, un navigateur si.
            allowed_origins=[],
        ),
    )


def creer_serveur(port: int):
    """Déclare les outils MCP (mêmes noms et paramètres que Claude in Chrome)."""
    instructions = (
        "Pilote le Firefox de l'utilisateur (ses sessions sont connectées). "
        "Commencer par tabs_context, travailler dans ses propres onglets "
        "(tabs_create) et les fermer en fin de tâche. Préférer read_page/find/"
        "get_page_text aux captures d'écran pour lire une page."
    )
    if MCP_2:
        mcp = ServeurMCP("firefox", instructions=instructions)
    else:
        mcp = ServeurMCP("firefox", instructions=instructions, host="127.0.0.1", port=port,
                         **reglages_http(port))

    async def outil(methode: str, **params: Any) -> list[TextContent | ImageContent]:
        try:
            return en_contenu(await extension.appeler(methode, params))
        except ErreurPilote as e:
            # Renvoyée à Claude comme résultat en erreur, message compris
            raise ToolError(str(e)) from None

    @mcp.tool()
    async def tabs_context(createIfEmpty: Optional[bool] = None):
        """Get context information about the current MCP tab group (a Firefox tab group named "Claude"). Returns all tab IDs inside the group if it exists. CRITICAL: You must get the context at least once before using other browser automation tools so you know what tabs exist. Each new conversation should create its own new tab (using tabs_create) rather than reusing existing tabs, unless the user explicitly asks to use an existing tab. The user can share one of their own tabs with you by dragging it into the "Claude" group.

        createIfEmpty: Creates a new "Claude" tab group (in a new window) with an empty tab if none exists. If the group already exists, this parameter has no effect."""
        return await outil("tabs_context", createIfEmpty=createIfEmpty)

    @mcp.tool()
    async def tabs_create():
        """Creates a new empty tab in the MCP tab group. CRITICAL: You must get the context using tabs_context at least once before using other browser automation tools so you know what tabs exist. Tabs you create are yours to clean up: close each one with tabs_close as soon as you no longer need it, and close any that remain before finishing your task. Leave a tab open only if the user asked to see it or wants it kept open."""
        return await outil("tabs_create")

    @mcp.tool()
    async def tabs_close(tabId: int):
        """Close a tab in the MCP tab group by its ID. Use to clean up tabs you're done with. Only tabs in the "Claude" group are closable; call tabs_context first to get valid IDs."""
        return await outil("tabs_close", tabId=tabId)

    @mcp.tool()
    async def navigate(url: str, tabId: Optional[int] = None):
        """Navigate to a URL, or go forward/back in browser history, and wait for the page to load. If tabId is omitted for URL navigation, tabs_context{createIfEmpty:true} is done for you and the first tab of the group is navigated. tabId is required for url "back"/"forward".

        url: The URL to navigate to. Can be provided with or without protocol (defaults to https://). Use "forward" to go forward in history or "back" to go back in history.
        tabId: Tab ID to navigate. Must be a tab in the "Claude" group."""
        return await outil("navigate", url=url, tabId=tabId)

    @mcp.tool()
    async def computer(
        action: Literal[
            "left_click", "right_click", "type", "screenshot", "wait", "scroll", "key",
            "left_click_drag", "double_click", "triple_click", "zoom", "scroll_to", "hover",
        ],
        tabId: int,
        coordinate: Optional[list[float]] = None,
        start_coordinate: Optional[list[float]] = None,
        text: Optional[str] = None,
        ref: Optional[str] = None,
        modifiers: Optional[str] = None,
        duration: Optional[float] = None,
        repeat: Optional[int] = None,
        scroll_direction: Optional[Literal["up", "down", "left", "right"]] = None,
        scroll_amount: Optional[int] = None,
        region: Optional[list[float]] = None,
        scale: Optional[float] = None,
        action_summary: Optional[str] = None,
    ):
        """Use a mouse and keyboard to interact with a web page in Firefox, and take screenshots. If you don't have a valid tab ID, use tabs_context first.
        * Whenever you intend to click on an element like an icon, consult a screenshot to determine its coordinates first, or better, use a ref from read_page/find.
        * Coordinates are in the frame of the screenshot (its size is reported with every screenshot), never in the scaled image's own pixels.
        * Input events are synthesized in the page (Firefox has no debugger protocol for extensions): they work on most sites, but CSS :hover does not apply, popups opened by a click may be blocked, and <select> dropdowns do not open (use form_input instead).
        * Typing into a password field is always refused, and sites on the user's blocklist cannot be read or controlled: ask the user to do it.

        action: left_click, right_click, double_click, triple_click (click at coordinate or ref), type (type text into the focused element), screenshot, wait (duration seconds, max 10), scroll (at coordinate, scroll_direction, scroll_amount ticks, default 3), key (space-separated keys or chords like "ctrl+a Enter"), left_click_drag (from start_coordinate to coordinate), zoom (screenshot of region x0,y0,x1,y1 for closer inspection), scroll_to (scroll element ref into view), hover (move the pointer over coordinate or ref).
        modifiers: Modifier keys for clicks: "ctrl", "shift", "alt", "meta", combinable with "+".
        repeat: Number of times to repeat the key sequence (key action only, 1-100).
        scale: For screenshot/zoom only, factor in [0.1, 1] for the returned image size.
        action_summary: A few words saying what this action does on the page."""
        return await outil(
            "computer", action=action, tabId=tabId, coordinate=coordinate,
            start_coordinate=start_coordinate, text=text, ref=ref, modifiers=modifiers,
            duration=duration, repeat=repeat, scroll_direction=scroll_direction,
            scroll_amount=scroll_amount, region=region, scale=scale,
        )

    @mcp.tool()
    async def read_page(
        tabId: int,
        filter: Optional[Literal["interactive", "all"]] = None,
        depth: Optional[int] = None,
        ref_id: Optional[str] = None,
        max_chars: Optional[int] = None,
    ):
        """Get an accessibility-tree-like representation of the visible elements on the page, each interactive or named element tagged with a [ref_N] usable with computer, form_input and scroll_to. Output is limited to 50000 characters by default; if truncated, pass a larger max_chars or use depth/ref_id to focus.

        filter: "interactive" for buttons/links/inputs only, "all" for everything (default).
        depth: Maximum depth of the tree to traverse (default: 15).
        ref_id: Reference ID of a parent element to read (returns that element and its children).
        max_chars: Maximum characters for output (default: 50000)."""
        return await outil("read_page", tabId=tabId, filter=filter, depth=depth, ref_id=ref_id, max_chars=max_chars)

    @mcp.tool()
    async def find(query: str, tabId: int):
        """Find elements on the page whose role, name, text, placeholder, value or link matches the query words (case-insensitive; e.g. "search", "login button", "add to cart"). Returns up to 20 matching elements with refs usable with other tools, best matches first.

        query: Words describing the element to find."""
        return await outil("find", query=query, tabId=tabId)

    @mcp.tool()
    async def form_input(ref: str, value: Any, tabId: int, action_summary: Optional[str] = None):
        """Set values in form elements using an element reference ID from read_page or find. Works with text inputs, textareas, contenteditable areas, <select> (by option value or visible text), checkboxes and radio buttons (boolean). Password fields are always refused: ask the user to fill them in.

        value: The value to set. For checkboxes use boolean, for selects use option value or text, for other inputs use appropriate string/number.
        action_summary: A few words saying what this form fill does on the page."""
        return await outil("form_input", ref=ref, value=value, tabId=tabId)

    @mcp.tool()
    async def get_page_text(tabId: int):
        """Extract raw text content from the page, prioritizing article/main content. Ideal for reading articles, listings, or other text-heavy pages. Returns plain text without HTML formatting."""
        return await outil("get_page_text", tabId=tabId)

    @mcp.tool()
    async def read_console_messages(
        tabId: int,
        pattern: Optional[str] = None,
        onlyErrors: Optional[bool] = None,
        clear: Optional[bool] = None,
        limit: Optional[int] = None,
    ):
        """Read browser console messages (console.log, console.error, console.warn, uncaught errors…) of the current page of a tab. Messages are recorded from the page load on. Always provide a pattern to avoid getting too many irrelevant messages.

        pattern: Regex pattern to filter console messages.
        onlyErrors: Only return error and exception messages.
        clear: Clear the messages after reading to avoid duplicates on subsequent calls.
        limit: Maximum number of messages to return (default 100)."""
        return await outil("read_console_messages", tabId=tabId, pattern=pattern, onlyErrors=onlyErrors, clear=clear, limit=limit)

    @mcp.tool()
    async def read_network_requests(
        tabId: int,
        urlPattern: Optional[str] = None,
        clear: Optional[bool] = None,
        limit: Optional[int] = None,
    ):
        """Read HTTP network requests (XHR, fetch, documents, images…) made by a tab of the "Claude" group: method, status, type, URL. Requests are cleared automatically when the tab navigates to a different domain.

        urlPattern: Only return requests whose URL contains this string.
        clear: Clear the requests after reading.
        limit: Maximum number of requests to return (default 100)."""
        return await outil("read_network_requests", tabId=tabId, urlPattern=urlPattern, clear=clear, limit=limit)

    @mcp.tool()
    async def resize_window(width: int, height: int, tabId: int):
        """Resize the Firefox window containing the tab to the given dimensions in pixels. Useful for testing responsive designs or getting smaller, more readable screenshots."""
        return await outil("resize_window", width=width, height=height, tabId=tabId)

    return mcp


def jeton_valide(entete: str) -> bool:
    """Vérifie « Bearer <jeton> » en temps constant."""
    attendu = "Bearer " + secret("jeton")
    return hmac.compare_digest(attendu.encode(), entete.encode())


class Aiguilleur:
    """Application ASGI d'entrée : répartit les trois adresses du pont.

      /ws   → l'extension (défi-réponse, voir Extension.accueillir)
      /etat → point de contrôle
      /mcp  → le serveur MCP, SEULEMENT avec le bon jeton

    Écrit en ASGI « brut » pour ne pas gêner les réponses en flux de MCP et
    ne dépendre d'aucun détail interne du SDK MCP. Refus en 403 (et non
    401) : un 401 pousserait Claude Code à tenter une connexion OAuth, qui
    n'existe pas ici.
    """

    def __init__(self, application_mcp) -> None:
        self.mcp = application_mcp

    async def __call__(self, scope, receive, send) -> None:
        chemin = scope.get("path", "")
        entetes = dict(scope.get("headers") or [])
        autorisation = entetes.get(b"authorization", b"").decode("latin-1")

        if scope["type"] == "websocket":
            if chemin == "/ws":
                await extension.accueillir(WebSocket(scope, receive, send))
            else:
                await WebSocket(scope, receive, send).close(code=1008)
            return

        if scope["type"] == "http" and chemin == "/etat":
            # Sans jeton : juste « le pont tourne » ; avec : l'état complet
            donnees: dict[str, Any] = {"ok": True}
            if jeton_valide(autorisation):
                donnees.update(pont=VERSION, extension=extension.ws is not None,
                               version_extension=extension.version)
            await JSONResponse(donnees)(scope, receive, send)
            return

        if scope["type"] == "http" and not jeton_valide(autorisation):
            journal.warning("Requête %s refusée : jeton absent ou faux", chemin)
            refus = JSONResponse(
                {"error": "Goupil: missing or wrong token (see ~/.config/goupil/jeton)"},
                status_code=403,
            )
            await refus(scope, receive, send)
            return

        # /mcp avec jeton, et évènements de cycle de vie (« lifespan »)
        await self.mcp(scope, receive, send)


async def principal(port: int) -> None:
    mcp = creer_serveur(port)
    # Crée les deux secrets dès le démarrage (premier lancement)
    secret("jeton")
    secret("cle")

    application_mcp = mcp.streamable_http_app(**reglages_http(port)) if MCP_2 else mcp.streamable_http_app()

    configuration = uvicorn.Config(
        Aiguilleur(application_mcp),
        host="127.0.0.1",
        port=port,
        log_level="warning",
        ws_ping_interval=20,   # garde la connexion avec Firefox éveillée
        ws_ping_timeout=20,
        ws_max_size=64 * 1024 * 1024,  # captures d'écran en base64
    )
    await uvicorn.Server(configuration).serve()


def commande_etat(port: int) -> int:
    requete = urllib.request.Request(
        f"http://127.0.0.1:{port}/etat",
        headers={"Authorization": "Bearer " + secret("jeton")},
    )
    try:
        with urllib.request.urlopen(requete, timeout=5) as reponse:
            donnees = json.loads(reponse.read())
    except OSError as e:
        print(f"❌ Pont injoignable sur le port {port} : {e}")
        return 1
    if "extension" not in donnees:
        print("⚠️  Le pont tourne mais refuse le jeton (renouvelé sans redémarrage ?)")
        return 1
    print(f"✅ Pont {donnees['pont']} en marche sur 127.0.0.1:{port}")
    if donnees["extension"]:
        print(f"✅ Extension authentifiée et connectée (version {donnees['version_extension']})")
        return 0
    print("❌ Extension non connectée : Firefox ouvert ? badge en pause ? appairage fait ?"
          " (« goupil appairer »)")
    return 1


def main() -> None:
    arguments = argparse.ArgumentParser(
        prog="goupil",
        description="Goupil : pont MCP entre Claude Code et Firefox",
    )
    arguments.add_argument("--port", type=int, default=PORT_PAR_DEFAUT)
    arguments.add_argument("--verbeux", action="store_true")
    commandes = arguments.add_subparsers(dest="commande")
    commandes.add_parser("servir", help="lance le pont (commande par défaut)")
    commandes.add_parser("appairer", help="affiche la clé à coller dans les options de l'extension")
    commandes.add_parser("jeton", help="affiche le jeton à donner à Claude Code")
    commandes.add_parser("etat", help="le pont tourne-t-il ? l'extension est-elle connectée ?")
    renouveler = commandes.add_parser("renouveler", help="remplace un secret (en cas de fuite)")
    renouveler.add_argument("quoi", choices=["jeton", "cle"])
    options = arguments.parse_args()

    if options.commande == "appairer":
        print("Clé d'appairage de l'extension (à coller UNE fois dans les options de Goupil,")
        print("onglet « Paramètres », puis « Appairer ») :\n")
        print("    " + secret("cle") + "\n")
        print("Ne la partage avec personne : elle donne le contrôle de ton Firefox.")
        return
    if options.commande == "jeton":
        print(secret("jeton"))
        return
    if options.commande == "etat":
        sys.exit(commande_etat(options.port))
    if options.commande == "renouveler":
        secret(options.quoi, renouveler=True)
        if options.quoi == "jeton":
            print("Nouveau jeton créé. Mets à jour Claude Code (voir README), puis relance tes sessions.")
        else:
            print("Nouvelle clé créée : l'extension est désappairée. Recommence « goupil appairer ».")
        return

    logging.basicConfig(
        level=logging.DEBUG if options.verbeux else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    asyncio.run(principal(options.port))


if __name__ == "__main__":
    main()
