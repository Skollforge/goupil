#!/usr/bin/env python3
# =============================================================================
#  goupil.py — le pont entre Claude et l'extension Firefox « Goupil »
#
#  Un seul fichier, uniquement la bibliothèque standard de Python (3.8 ou
#  plus récent) : rien d'autre à installer. Il a plusieurs rôles, selon la
#  façon dont il est lancé :
#
#    hôte         Firefox le lance lui-même (« native messaging ») quand
#                 l'extension démarre, et l'arrête quand Firefox se ferme.
#                 Il parle à l'extension par son entrée et sa sortie
#                 standard, et ouvre une prise privée (socket Unix) pour
#                 Claude.
#    mcp          Claude Code le lance (serveur MCP « stdio ») : il reçoit
#                 les demandes de Claude et les relaie à l'hôte par la prise.
#    installer    se copie dans ~/.local/share/goupil/, se déclare à Firefox,
#                 s'enregistre dans Claude Code, puis demande ton accord
#                 dans Firefox (bouton « Autoriser »).
#    etat         diagnostic : qu'est-ce qui est en place, qu'est-ce qui manque ?
#    desinstaller retire tout ce que « installer » a posé.
#
#  Le trajet d'une demande :
#    Claude Code ⇄ goupil.py mcp ⇄ prise privée ⇄ goupil.py hôte ⇄ Firefox
#
#  Sécurité :
#    - aucun port réseau : rien n'écoute sur 127.0.0.1 ni ailleurs ;
#    - la prise vit dans $XDG_RUNTIME_DIR/goupil/ (dossier 700) : seul ton
#      compte peut la joindre (pas les autres comptes, pas les applis Flatpak
#      à qui on ne l'a pas ouverte) ;
#    - Firefox ne lance l'hôte que pour l'extension Goupil
#      (« allowed_extensions » du manifeste) : impossible de se faire passer
#      pour le pont auprès de l'extension ;
#    - Claude n'est servi qu'après ton accord, donné une fois dans Firefox ;
#    - l'hôte ne relaie que les outils connus, rien d'autre ;
#    - aucun journal sur le disque, aucune télémétrie.
#
#  Code source : https://github.com/Skollforge/goupil — licence MIT.
# =============================================================================
from __future__ import annotations

import argparse
import asyncio
import hmac
import itertools
import json
import os
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

VERSION = "0.3.0"

NOM_HOTE = "goupil"                       # nom de l'hôte natif pour Firefox
ID_EXTENSION = "goupil@skollforge.github.io"
NOM_MCP = "firefox"                       # outils « mcp__firefox__* » dans Claude

DELAI_ACTION = 90.0          # une action dans Firefox (page lente comprise)
DELAI_AUTORISATION = 120.0   # le temps de cliquer « Autoriser » dans Firefox
DELAI_ATTENTE_HOTE = 45.0    # installer : le temps que Firefox lance l'hôte (il réessaie toutes les 10 s)

# Versions du protocole MCP comprises. Deux générations :
#  - « moderne » (2026-07-28 et après) : sans poignée de main, chaque requête
#    porte sa version dans _meta ; le client sonde d'abord par server/discover ;
#  - « ancienne » (2025-11-25 et avant) : poignée de main « initialize ».
VERSIONS_MODERNES = ["2026-07-28"]
VERSIONS_ANCIENNES = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
CLE_VERSION = "io.modelcontextprotocol/protocolVersion"
CACHE_OUTILS = {"ttlMs": 3600000, "cacheScope": "public"}   # la liste ne change jamais

INSTRUCTIONS = (
    "Pilote le Firefox de l'utilisateur (ses sessions sont connectées). "
    "Commencer par tabs_context, travailler dans ses propres onglets "
    "(tabs_create) et les fermer en fin de tâche. Préférer read_page/find/"
    "get_page_text aux captures d'écran pour lire une page."
)


def dire(*morceaux: Any) -> None:
    """Message pour l'humain. Toujours sur la sortie d'erreur : la sortie
    standard est réservée aux protocoles (Firefox ou Claude)."""
    print(*morceaux, file=sys.stderr, flush=True)


class ErreurPilote(Exception):
    """Erreur renvoyée telle quelle à Claude (message lisible)."""


# ---------------------------------------------------------------------------
#  Emplacements
# ---------------------------------------------------------------------------
def dossier_xdg(variable: str, defaut: str) -> Path:
    valeur = os.environ.get(variable)
    return Path(valeur) if valeur and os.path.isabs(valeur) else Path.home() / defaut


def dossier_installation() -> Path:
    return dossier_xdg("XDG_DATA_HOME", ".local/share") / "goupil"


def fichier_autorisation() -> Path:
    return dossier_xdg("XDG_CONFIG_HOME", ".config") / "goupil" / "autorisation"


def chemin_prise() -> Path:
    """La prise privée entre l'hôte et Claude. $XDG_RUNTIME_DIR est un
    dossier en mémoire, propre à ton compte, vidé à la déconnexion."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isdir(base):
        return Path(base) / "goupil" / "pont.sock"
    return Path(f"/tmp/goupil-{os.getuid()}") / "pont.sock"


def dossier_prive(dossier: Path) -> None:
    """Crée le dossier en 700 et vérifie qu'il est bien à nous (et pas un
    lien posé par quelqu'un d'autre, cas du repli dans /tmp)."""
    dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
    infos = os.lstat(dossier)
    if not stat.S_ISDIR(infos.st_mode) or infos.st_uid != os.getuid():
        raise SystemExit(f"Goupil : {dossier} n'est pas un dossier à toi, refus par prudence.")
    os.chmod(dossier, 0o700)


def dossiers_hotes_firefox() -> list[Path]:
    """Où Firefox cherche les hôtes natifs d'un utilisateur, sous Linux.

    - ~/.mozilla/native-messaging-hosts : lu par Firefox classique, par le
      Firefox Snap d'Ubuntu (via le portail, qui lit CE dossier, jamais
      ~/snap) et par le Firefox Flatpak (via xdg-native-messaging-proxy).
      Créé même si ~/.mozilla n'existe pas (cas du Snap).
    - ~/.config/mozilla/native-messaging-hosts : lu en priorité à partir de
      Firefox 164 (rangement XDG) ; sans effet avant.
    """
    return [
        Path.home() / ".mozilla" / "native-messaging-hosts",
        dossier_xdg("XDG_CONFIG_HOME", ".config") / "mozilla" / "native-messaging-hosts",
    ]


# ---------------------------------------------------------------------------
#  Autorisation : un secret créé par l'hôte quand tu cliques « Autoriser »
#  dans Firefox. Sans lui, l'hôte demande ton accord avant de servir Claude.
# ---------------------------------------------------------------------------
def lire_autorisation() -> Optional[str]:
    try:
        valeur = fichier_autorisation().read_text().strip()
        return valeur or None
    except OSError:
        return None


def creer_autorisation() -> str:
    chemin = fichier_autorisation()
    dossier_prive(chemin.parent)
    valeur = secrets.token_urlsafe(32)  # 256 bits d'aléa
    provisoire = chemin.with_name("autorisation.tmp")
    try:
        os.unlink(provisoire)
    except FileNotFoundError:
        pass
    # O_EXCL : jamais de fichier existant réutilisé ; 600 : lisible par toi seul
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(valeur + "\n")
    os.replace(provisoire, chemin)
    return valeur


def revoquer_autorisation() -> None:
    try:
        fichier_autorisation().unlink()
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
#  Les outils proposés à Claude : mêmes noms et paramètres que l'extension
#  officielle « Claude in Chrome ». Chacun est exécuté par l'extension (code
#  écrit dans background.js et content.js, jamais reçu de l'extérieur).
# ---------------------------------------------------------------------------
OUTILS = json.loads(r"""[
 {
  "name": "tabs_context",
  "description": "Get context information about the current MCP tab group (a Firefox tab group named \"Claude\"). Returns all tab IDs inside the group if it exists. CRITICAL: You must get the context at least once before using other browser automation tools so you know what tabs exist. Each new conversation should create its own new tab (using tabs_create) rather than reusing existing tabs, unless the user explicitly asks to use an existing tab. The user can share one of their own tabs with you by dragging it into the \"Claude\" group.\n\ncreateIfEmpty: Creates a new \"Claude\" tab group (in a new window) with an empty tab if none exists. If the group already exists, this parameter has no effect.",
  "inputSchema": {
   "properties": {
    "createIfEmpty": {
     "type": "boolean"
    }
   },
   "type": "object"
  }
 },
 {
  "name": "tabs_create",
  "description": "Creates a new empty tab in the MCP tab group. CRITICAL: You must get the context using tabs_context at least once before using other browser automation tools so you know what tabs exist. Tabs you create are yours to clean up: close each one with tabs_close as soon as you no longer need it, and close any that remain before finishing your task. Leave a tab open only if the user asked to see it or wants it kept open.",
  "inputSchema": {
   "properties": {},
   "type": "object"
  }
 },
 {
  "name": "tabs_close",
  "description": "Close a tab in the MCP tab group by its ID. Use to clean up tabs you're done with. Only tabs in the \"Claude\" group are closable; call tabs_context first to get valid IDs.",
  "inputSchema": {
   "properties": {
    "tabId": {
     "type": "integer"
    }
   },
   "required": [
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "navigate",
  "description": "Navigate to a URL, or go forward/back in browser history, and wait for the page to load. If tabId is omitted for URL navigation, tabs_context{createIfEmpty:true} is done for you and the first tab of the group is navigated. tabId is required for url \"back\"/\"forward\".\n\nurl: The URL to navigate to. Can be provided with or without protocol (defaults to https://). Use \"forward\" to go forward in history or \"back\" to go back in history.\ntabId: Tab ID to navigate. Must be a tab in the \"Claude\" group.",
  "inputSchema": {
   "properties": {
    "url": {
     "type": "string"
    },
    "tabId": {
     "type": "integer"
    }
   },
   "required": [
    "url"
   ],
   "type": "object"
  }
 },
 {
  "name": "computer",
  "description": "Use a mouse and keyboard to interact with a web page in Firefox, and take screenshots. If you don't have a valid tab ID, use tabs_context first.\n* Whenever you intend to click on an element like an icon, consult a screenshot to determine its coordinates first, or better, use a ref from read_page/find.\n* Coordinates are in the frame of the screenshot (its size is reported with every screenshot), never in the scaled image's own pixels.\n* Input events are synthesized in the page (Firefox has no debugger protocol for extensions): they work on most sites, but CSS :hover does not apply, popups opened by a click may be blocked, and <select> dropdowns do not open (use form_input instead).\n* Typing into a password field is always refused, and sites on the user's blocklist cannot be read or controlled: ask the user to do it.\n\naction: left_click, right_click, double_click, triple_click (click at coordinate or ref), type (type text into the focused element), screenshot, wait (duration seconds, max 10), scroll (at coordinate, scroll_direction, scroll_amount ticks, default 3), key (space-separated keys or chords like \"ctrl+a Enter\"), left_click_drag (from start_coordinate to coordinate), zoom (screenshot of region x0,y0,x1,y1 for closer inspection), scroll_to (scroll element ref into view), hover (move the pointer over coordinate or ref).\nmodifiers: Modifier keys for clicks: \"ctrl\", \"shift\", \"alt\", \"meta\", combinable with \"+\".\nrepeat: Number of times to repeat the key sequence (key action only, 1-100).\nscale: For screenshot/zoom only, factor in [0.1, 1] for the returned image size.\naction_summary: A few words saying what this action does on the page.",
  "inputSchema": {
   "properties": {
    "action": {
     "enum": [
      "left_click",
      "right_click",
      "type",
      "screenshot",
      "wait",
      "scroll",
      "key",
      "left_click_drag",
      "double_click",
      "triple_click",
      "zoom",
      "scroll_to",
      "hover"
     ],
     "type": "string"
    },
    "tabId": {
     "type": "integer"
    },
    "coordinate": {
     "items": {
      "type": "number"
     },
     "type": "array"
    },
    "start_coordinate": {
     "items": {
      "type": "number"
     },
     "type": "array"
    },
    "text": {
     "type": "string"
    },
    "ref": {
     "type": "string"
    },
    "modifiers": {
     "type": "string"
    },
    "duration": {
     "type": "number"
    },
    "repeat": {
     "type": "integer"
    },
    "scroll_direction": {
     "enum": [
      "up",
      "down",
      "left",
      "right"
     ],
     "type": "string"
    },
    "scroll_amount": {
     "type": "integer"
    },
    "region": {
     "items": {
      "type": "number"
     },
     "type": "array"
    },
    "scale": {
     "type": "number"
    },
    "action_summary": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "read_page",
  "description": "Get an accessibility-tree-like representation of the visible elements on the page, each interactive or named element tagged with a [ref_N] usable with computer, form_input and scroll_to. Output is limited to 50000 characters by default; if truncated, pass a larger max_chars or use depth/ref_id to focus.\n\nfilter: \"interactive\" for buttons/links/inputs only, \"all\" for everything (default).\ndepth: Maximum depth of the tree to traverse (default: 15).\nref_id: Reference ID of a parent element to read (returns that element and its children).\nmax_chars: Maximum characters for output (default: 50000).",
  "inputSchema": {
   "properties": {
    "tabId": {
     "type": "integer"
    },
    "filter": {
     "enum": [
      "interactive",
      "all"
     ],
     "type": "string"
    },
    "depth": {
     "type": "integer"
    },
    "ref_id": {
     "type": "string"
    },
    "max_chars": {
     "type": "integer"
    }
   },
   "required": [
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "find",
  "description": "Find elements on the page whose role, name, text, placeholder, value or link matches the query words (case-insensitive; e.g. \"search\", \"login button\", \"add to cart\"). Returns up to 20 matching elements with refs usable with other tools, best matches first.\n\nquery: Words describing the element to find.",
  "inputSchema": {
   "properties": {
    "query": {
     "type": "string"
    },
    "tabId": {
     "type": "integer"
    }
   },
   "required": [
    "query",
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "form_input",
  "description": "Set values in form elements using an element reference ID from read_page or find. Works with text inputs, textareas, contenteditable areas, <select> (by option value or visible text), checkboxes and radio buttons (boolean). Password fields are always refused: ask the user to fill them in.\n\nvalue: The value to set. For checkboxes use boolean, for selects use option value or text, for other inputs use appropriate string/number.\naction_summary: A few words saying what this form fill does on the page.",
  "inputSchema": {
   "properties": {
    "ref": {
     "type": "string"
    },
    "value": {},
    "tabId": {
     "type": "integer"
    },
    "action_summary": {
     "type": "string"
    }
   },
   "required": [
    "ref",
    "value",
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "get_page_text",
  "description": "Extract raw text content from the page, prioritizing article/main content. Ideal for reading articles, listings, or other text-heavy pages. Returns plain text without HTML formatting.",
  "inputSchema": {
   "properties": {
    "tabId": {
     "type": "integer"
    }
   },
   "required": [
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "read_console_messages",
  "description": "Read browser console messages (console.log, console.error, console.warn, uncaught errors…) of the current page of a tab. Messages are recorded from the page load on. Always provide a pattern to avoid getting too many irrelevant messages.\n\npattern: Regex pattern to filter console messages.\nonlyErrors: Only return error and exception messages.\nclear: Clear the messages after reading to avoid duplicates on subsequent calls.\nlimit: Maximum number of messages to return (default 100).",
  "inputSchema": {
   "properties": {
    "tabId": {
     "type": "integer"
    },
    "pattern": {
     "type": "string"
    },
    "onlyErrors": {
     "type": "boolean"
    },
    "clear": {
     "type": "boolean"
    },
    "limit": {
     "type": "integer"
    }
   },
   "required": [
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "read_network_requests",
  "description": "Read HTTP network requests (XHR, fetch, documents, images…) made by a tab of the \"Claude\" group: method, status, type, URL. Requests are cleared automatically when the tab navigates to a different domain.\n\nurlPattern: Only return requests whose URL contains this string.\nclear: Clear the requests after reading.\nlimit: Maximum number of requests to return (default 100).",
  "inputSchema": {
   "properties": {
    "tabId": {
     "type": "integer"
    },
    "urlPattern": {
     "type": "string"
    },
    "clear": {
     "type": "boolean"
    },
    "limit": {
     "type": "integer"
    }
   },
   "required": [
    "tabId"
   ],
   "type": "object"
  }
 },
 {
  "name": "resize_window",
  "description": "Resize the Firefox window containing the tab to the given dimensions in pixels. Useful for testing responsive designs or getting smaller, more readable screenshots.",
  "inputSchema": {
   "properties": {
    "width": {
     "type": "integer"
    },
    "height": {
     "type": "integer"
    },
    "tabId": {
     "type": "integer"
    }
   },
   "required": [
    "width",
    "height",
    "tabId"
   ],
   "type": "object"
  }
 }
]""")
NOMS_OUTILS = {outil["name"] for outil in OUTILS}


# =============================================================================
#  Rôle « hôte » : lancé par Firefox
#
#  Messages avec l'extension (format imposé par Firefox) : 4 octets de
#  longueur, dans l'ordre de la machine, puis du JSON en UTF-8.
# =============================================================================
class Hote:
    def __init__(self) -> None:
        self.compteur = itertools.count(1)
        self.attentes: dict[int, asyncio.Future] = {}
        self.demande: Optional[asyncio.Future] = None   # accord en attente

    def vers_extension(self, message: dict) -> None:
        donnees = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
        sys.stdout.buffer.write(struct.pack("=I", len(donnees)) + donnees)
        sys.stdout.buffer.flush()

    async def ecouter_extension(self, lecteur: asyncio.StreamReader) -> None:
        """Lit les messages de l'extension jusqu'à ce que Firefox ferme le tuyau."""
        while True:
            try:
                taille = struct.unpack("=I", await lecteur.readexactly(4))[0]
                message = json.loads(await lecteur.readexactly(taille))
            except (asyncio.IncompleteReadError, ConnectionError):
                return  # Firefox fermé, ou extension arrêtée / en pause
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("type") == "accord":
                if self.demande and not self.demande.done():
                    self.demande.set_result(message.get("accepte") is True)
            elif message.get("type") == "revoquer":
                revoquer_autorisation()
            elif isinstance(message.get("id"), int):
                attente = self.attentes.pop(message["id"], None)
                if attente and not attente.done():
                    attente.set_result(message)

    async def appeler(self, methode: str, params: dict) -> dict:
        """Envoie une action à l'extension et attend sa réponse."""
        ident = next(self.compteur)
        attente = asyncio.get_running_loop().create_future()
        self.attentes[ident] = attente
        self.vers_extension({"id": ident, "method": methode, "params": params})
        try:
            return await asyncio.wait_for(attente, DELAI_ACTION)
        except asyncio.TimeoutError:
            return {"error": f"Firefox n'a pas répondu en {DELAI_ACTION:.0f} s."}
        finally:
            self.attentes.pop(ident, None)

    async def demander_accord(self) -> bool:
        """Demande à l'extension d'afficher « Autoriser / Refuser ». Plusieurs
        demandes simultanées partagent la même fenêtre."""
        if self.demande is None or self.demande.done():
            self.demande = asyncio.get_running_loop().create_future()
            self.vers_extension({"type": "accord"})
        try:
            return await asyncio.wait_for(asyncio.shield(self.demande), DELAI_AUTORISATION)
        except asyncio.TimeoutError:
            return False

    async def servir_claude(self, lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter) -> None:
        """Une connexion venue de « goupil.py mcp » (ou d'« installer »)."""
        verrou = asyncio.Lock()

        async def repondre(message: dict) -> None:
            async with verrou:
                ecrivain.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
                await ecrivain.drain()

        try:
            # 1. Présentation : Claude montre son autorisation, ou on demande ton accord
            bonjour = json.loads(await asyncio.wait_for(lecteur.readline(), 10))
            attendue = lire_autorisation()
            montree = bonjour.get("autorisation") if isinstance(bonjour, dict) else None
            if attendue and isinstance(montree, str) and hmac.compare_digest(attendue, montree):
                accepte = True
            else:
                accepte = await self.demander_accord()
                if accepte and not lire_autorisation():
                    creer_autorisation()
            if not accepte:
                await repondre({"ok": False, "erreur":
                                "Accès refusé : la connexion n'a pas été autorisée dans Firefox."})
                return
            await repondre({"ok": True, "version": VERSION})

            # 2. Les demandes de Claude, traitées en parallèle
            async def traiter(demande: dict) -> None:
                methode = demande.get("method")
                if methode not in NOMS_OUTILS:   # rien d'autre ne passe
                    reponse = {"error": f"Outil inconnu : {methode}"}
                else:
                    params = demande.get("params")
                    reponse = await self.appeler(methode, params if isinstance(params, dict) else {})
                reponse["id"] = demande.get("id")
                await repondre(reponse)

            taches = set()
            while True:
                ligne = await lecteur.readline()
                if not ligne:
                    break
                try:
                    demande = json.loads(ligne)
                except ValueError:
                    continue
                if isinstance(demande, dict):
                    tache = asyncio.ensure_future(traiter(demande))
                    taches.add(tache)
                    tache.add_done_callback(taches.discard)
            if taches:
                await asyncio.gather(*taches, return_exceptions=True)
        except (asyncio.TimeoutError, ValueError, ConnectionError, AttributeError):
            pass
        finally:
            ecrivain.close()


def prise_occupee(chemin: Path) -> bool:
    """Un autre hôte (un autre Firefox, un autre profil) répond-il déjà ?"""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        try:
            s.connect(str(chemin))
            return True
        except OSError:
            return False


async def role_hote() -> None:
    hote = Hote()
    boucle = asyncio.get_running_loop()
    lecteur = asyncio.StreamReader(limit=2**26)
    await boucle.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(lecteur), sys.stdin.buffer)

    prise = chemin_prise()
    dossier_prive(prise.parent)
    if prise_occupee(prise):
        # Un autre Firefox tient déjà la prise : on le dit à l'extension et on
        # reste muet jusqu'à la fermeture
        hote.vers_extension({"type": "bonjour", "version": VERSION, "occupe": True})
        await hote.ecouter_extension(lecteur)
        return
    try:
        prise.unlink()   # reste d'un Firefox arrêté brutalement
    except FileNotFoundError:
        pass
    serveur = await asyncio.start_unix_server(hote.servir_claude, path=str(prise), limit=2**26)
    os.chmod(prise, 0o600)
    inode = os.stat(prise).st_ino
    hote.vers_extension({"type": "bonjour", "version": VERSION, "occupe": False})
    try:
        await hote.ecouter_extension(lecteur)
    finally:
        serveur.close()
        try:
            if os.stat(prise).st_ino == inode:   # on n'efface que NOTRE prise
                prise.unlink()
        except FileNotFoundError:
            pass


# =============================================================================
#  Rôle « mcp » : lancé par Claude Code (MCP sur l'entrée/sortie standard,
#  un message JSON-RPC par ligne)
# =============================================================================
def joindre_hote(delai: float) -> tuple[socket.socket, Any]:
    """Ouvre la prise et se présente. Renvoie (prise, fichier) prêts à servir."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(delai)
    try:
        s.connect(str(chemin_prise()))
    except OSError:
        s.close()
        raise ErreurPilote(
            "Firefox n'est pas joignable : est-il ouvert ? L'extension Goupil est-elle "
            "installée et pas en pause (badge II) ? Diagnostic : "
            f"python3 {dossier_installation() / 'goupil.py'} etat"
        )
    fichier = s.makefile("rwb")
    fichier.write(json.dumps({"type": "bonjour", "autorisation": lire_autorisation()}).encode() + b"\n")
    fichier.flush()
    try:
        accueil = json.loads(fichier.readline() or b"{}")
    except (OSError, ValueError):
        accueil = {}
    if not accueil.get("ok"):
        s.close()
        raise ErreurPilote(accueil.get("erreur") or "Firefox n'a pas répondu.")
    return s, fichier


def demander_a_firefox(methode: str, params: dict) -> Any:
    s, fichier = joindre_hote(DELAI_ACTION + DELAI_AUTORISATION + 5)
    try:
        fichier.write(json.dumps({"id": 1, "method": methode, "params": params}).encode() + b"\n")
        fichier.flush()
        ligne = fichier.readline()
    except OSError as e:
        raise ErreurPilote(f"Liaison avec Firefox coupée : {e}")
    finally:
        s.close()
    if not ligne:
        raise ErreurPilote("Firefox s'est fermé pendant l'action.")
    reponse = json.loads(ligne)
    if "error" in reponse:
        raise ErreurPilote(str(reponse["error"]))
    return reponse.get("result")


def en_contenu(resultat: Any) -> list[dict]:
    """L'extension renvoie du texte, ou { text, image: {data, mimeType} }."""
    if isinstance(resultat, dict) and "image" in resultat:
        contenu = []
        if resultat.get("text"):
            contenu.append({"type": "text", "text": str(resultat["text"])})
        image = resultat["image"]
        contenu.append({"type": "image", "data": image["data"], "mimeType": image["mimeType"]})
        return contenu
    if not isinstance(resultat, str):
        resultat = json.dumps(resultat, ensure_ascii=False, indent=1)
    return [{"type": "text", "text": resultat}]


def role_mcp() -> None:
    verrou = threading.Lock()

    def repondre(message: dict) -> None:
        with verrou:
            sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def outil(ident: Any, params: dict) -> None:
        nom = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if nom not in NOMS_OUTILS:
                raise ErreurPilote(f"Outil inconnu : {nom}")
            # Paramètres absents ou nuls retirés : l'extension applique ses défauts
            arguments = {k: v for k, v in arguments.items() if v is not None}
            reponse = {"content": en_contenu(demander_a_firefox(nom, arguments)), "isError": False}
        except ErreurPilote as e:
            reponse = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:  # filet de sécurité : Claude reçoit toujours une réponse
            reponse = {"content": [{"type": "text", "text": f"Erreur interne de Goupil : {e}"}], "isError": True}
        reponse["resultType"] = "complete"
        repondre({"jsonrpc": "2.0", "id": ident, "result": reponse})

    def succes(ident: Any, contenu: dict) -> None:
        # « resultType » est exigé par la génération moderne, ignoré par l'ancienne
        repondre({"jsonrpc": "2.0", "id": ident, "result": {"resultType": "complete", **contenu}})

    def erreur(ident: Any, code: int, texte: str, donnees: Any = None) -> None:
        corps: dict = {"code": code, "message": texte}
        if donnees is not None:
            corps["data"] = donnees
        repondre({"jsonrpc": "2.0", "id": ident, "error": corps})

    fils: list[threading.Thread] = []
    for ligne in sys.stdin:
        if not ligne.strip():
            continue
        try:
            message = json.loads(ligne)
        except ValueError:
            erreur(None, -32700, "JSON illisible")
            continue
        if not isinstance(message, dict) or "id" not in message:
            continue  # notification (initialized, cancelled…) : rien à répondre
        ident, methode = message["id"], message.get("method")
        params = message.get("params") if isinstance(message.get("params"), dict) else {}

        # Génération moderne : la version est dans _meta, on la vérifie à chaque requête
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        version = meta.get(CLE_VERSION)
        if version is not None and version not in VERSIONS_MODERNES:
            erreur(ident, -32022, "Unsupported protocol version",
                   {"supported": VERSIONS_MODERNES + VERSIONS_ANCIENNES[:1], "requested": version})
            continue

        if methode == "server/discover":
            succes(ident, {
                "supportedVersions": VERSIONS_MODERNES + VERSIONS_ANCIENNES[:1],
                "capabilities": {"tools": {}},
                "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "goupil", "version": VERSION}},
                "instructions": INSTRUCTIONS,
                **CACHE_OUTILS,
            })
        elif methode == "initialize":   # génération ancienne
            demandee = params.get("protocolVersion")
            succes(ident, {
                "protocolVersion": demandee if demandee in VERSIONS_ANCIENNES else VERSIONS_ANCIENNES[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "goupil", "version": VERSION},
                "instructions": INSTRUCTIONS,
            })
        elif methode == "ping":
            succes(ident, {})
        elif methode == "tools/list":
            succes(ident, {"tools": OUTILS, **CACHE_OUTILS})
        elif methode == "tools/call":
            if params.get("name") not in NOMS_OUTILS:
                erreur(ident, -32602, f"Outil inconnu : {params.get('name')}")
                continue
            # Chaque action dans son fil : Claude peut en lancer plusieurs à la fois
            fil = threading.Thread(target=outil, args=(ident, params), daemon=True)
            fil.start()
            fils = [f for f in fils if f.is_alive()] + [fil]   # on oublie les actions finies
        else:
            erreur(ident, -32601, f"Méthode inconnue : {methode}")

    # Claude a fermé la liaison : on termine proprement les actions en cours
    for fil in fils:
        fil.join(DELAI_ACTION + DELAI_AUTORISATION)


# =============================================================================
#  « installer », « etat », « desinstaller »
# =============================================================================
def trouver_claude() -> Optional[str]:
    """La commande « claude » de Claude Code, même hors du PATH."""
    candidats = [shutil.which("claude"),
                 str(Path.home() / ".local" / "bin" / "claude"),
                 str(Path.home() / ".claude" / "local" / "claude")]
    for c in candidats:
        if c and os.access(c, os.X_OK):
            return c
    return None


def interpreteur() -> str:
    """Le Python du système, en chemin absolu, de préférence à celui qui
    installe : le pont copié dans ~/.local/share/goupil/ ne dépend alors
    pas d'un environnement pipx ou uv qui pourrait disparaître."""
    return shutil.which("python3") or sys.executable


def commande_mcp() -> list[str]:
    return [interpreteur(), str(dossier_installation() / "goupil.py"), "mcp"]


def ecrire_fichier(chemin: Path, contenu: str, mode: int) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(chemin.name + ".tmp")
    provisoire.write_text(contenu)
    os.chmod(provisoire, mode)
    os.replace(provisoire, chemin)


def installer(sans_claude: bool) -> int:
    if not sys.platform.startswith("linux"):
        dire("❌ Goupil ne s'installe pour l'instant que sous Linux (Windows et macOS : bientôt).")
        return 1
    dossier = dossier_installation()
    script = dossier / "goupil.py"
    lanceur = dossier / "goupil-hote"

    # 1. Le pont, copié à demeure (s'il n'est pas déjà lancé depuis là)
    source = Path(__file__).resolve()
    if source != script.resolve():
        dossier.mkdir(parents=True, exist_ok=True)
        ecrire_fichier(script, source.read_text(), 0o755)
    # Lanceur pour Firefox, Python en chemin absolu (Firefox lancé depuis le
    # menu n'a pas forcément le même PATH qu'un terminal)
    ecrire_fichier(lanceur, f'#!/bin/sh\nexec "{interpreteur()}" "{script}" hote "$@"\n', 0o755)
    dire(f"✅ Pont installé : {script}")

    # 2. Déclaration à Firefox : « l'extension Goupil, et elle seule, peut lancer ce programme »
    manifeste = json.dumps({
        "name": NOM_HOTE,
        "description": "Goupil : pont entre Claude et Firefox",
        "path": str(lanceur),
        "type": "stdio",
        "allowed_extensions": [ID_EXTENSION],
    }, indent=2) + "\n"
    for d in dossiers_hotes_firefox():
        ecrire_fichier(d / f"{NOM_HOTE}.json", manifeste, 0o644)
        dire(f"✅ Déclaré à Firefox : {d / (NOM_HOTE + '.json')}")

    # 3. Enregistrement dans Claude Code
    claude = None if sans_claude else trouver_claude()
    if claude:
        # On retire d'abord l'ancienne entrée (Goupil 0.2 passait par HTTP)
        subprocess.run([claude, "mcp", "remove", "--scope", "user", NOM_MCP],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        resultat = subprocess.run([claude, "mcp", "add", "--scope", "user", NOM_MCP, "--", *commande_mcp()],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if resultat.returncode == 0:
            dire(f"✅ Enregistré dans Claude Code (serveur « {NOM_MCP} »)")
        else:
            dire(f"⚠️  Claude Code a refusé l'enregistrement : {resultat.stderr.strip()}")
            claude = None
    if not claude:
        dire("ℹ️  À enregistrer dans ton client Claude (serveur MCP « stdio ») :")
        dire("   claude mcp add --scope user " + NOM_MCP + " -- " + " ".join(commande_mcp()))

    # 4. Ton accord, dans Firefox
    if lire_autorisation() and etat_hote(silencieux=True) == "ok":
        dire("✅ Déjà autorisé dans Firefox.")
    else:
        dire("⏳ Dans Firefox, clique « Autoriser » dans la fenêtre Goupil qui va s'ouvrir")
        dire("   (Firefox doit être ouvert ; si rien ne s'ouvre, redémarre Firefox).")
        if not attendre_accord():
            return 1
        dire("✅ Autorisé.")
    dire("🦊 Terminé. Relance Claude Code (ou tape /mcp) : les outils Firefox apparaissent.")
    return 0


def attendre_accord() -> bool:
    limite = time.monotonic() + DELAI_ATTENTE_HOTE
    while not chemin_prise().exists():
        if time.monotonic() > limite:
            dire("❌ Firefox ne s'est pas manifesté. Ouvre Firefox (ou redémarre-le), puis relance")
            dire(f"   python3 {dossier_installation() / 'goupil.py'} installer")
            return False
        time.sleep(1)
    try:
        s, _ = joindre_hote(DELAI_AUTORISATION + 10)
        s.close()
        return True
    except ErreurPilote as e:
        dire(f"❌ {e}")
        return False


def etat_hote(silencieux: bool = False) -> str:
    """« ok », « absent » (Firefox pas joignable) ou « refuse »."""
    if not chemin_prise().exists():
        return "absent"
    if not lire_autorisation():
        return "refuse"   # pas d'autorisation : on ne déclenche pas de fenêtre ici
    try:
        s, _ = joindre_hote(5)
        s.close()
        return "ok"
    except ErreurPilote:
        return "refuse"


def etat() -> int:
    script = dossier_installation() / "goupil.py"
    print(f"Goupil {VERSION}")
    print(("✅" if script.exists() else "❌") + f" Pont installé : {script}")
    declares = [d / f"{NOM_HOTE}.json" for d in dossiers_hotes_firefox()]
    for m in declares:
        print(("✅" if m.exists() else "❌") + f" Déclaré à Firefox : {m}")
    claude = trouver_claude()
    if claude:
        r = subprocess.run([claude, "mcp", "get", NOM_MCP], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)
        print(("✅" if r.returncode == 0 else "❌") + f" Enregistré dans Claude Code (« {NOM_MCP} »)")
    else:
        print("ℹ️  Claude Code introuvable (commande « claude »)")
    print(("✅" if lire_autorisation() else "❌") + " Autorisé dans Firefox")
    hote = etat_hote()
    print({"ok": "✅ Firefox ouvert, extension connectée et autorisée",
           "absent": "❌ Firefox fermé, extension en pause, ou pont pas encore déclaré (redémarrer Firefox)",
           "refuse": "❌ Firefox joignable mais connexion pas autorisée (relancer « installer »)"}[hote])
    return 0 if hote == "ok" else 1


def desinstaller() -> int:
    for d in dossiers_hotes_firefox():
        m = d / f"{NOM_HOTE}.json"
        if m.exists():
            m.unlink()
            dire(f"🗑️  Retiré : {m}")
    claude = trouver_claude()
    if claude:
        subprocess.run([claude, "mcp", "remove", "--scope", "user", NOM_MCP],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        dire(f"🗑️  Retiré de Claude Code (« {NOM_MCP} »)")
    revoquer_autorisation()
    dossier = dossier_installation()
    if dossier.is_dir():
        shutil.rmtree(dossier)
        dire(f"🗑️  Retiré : {dossier}")
    dire("✅ Goupil est désinstallé. Il reste l'extension, à retirer dans Firefox si tu le veux.")
    return 0


# =============================================================================
#  Point d'entrée
# =============================================================================
def main() -> None:
    # Firefox lance l'hôte avec deux arguments : le chemin du manifeste et
    # l'identifiant de l'extension (le lanceur ajoute « hote » devant)
    if len(sys.argv) >= 2 and sys.argv[1] == "hote":
        asyncio.run(role_hote())
        return

    analyse = argparse.ArgumentParser(
        prog="goupil",
        description="Goupil : pont entre Claude et Firefox (https://github.com/Skollforge/goupil)",
    )
    analyse.add_argument("--version", action="version", version=f"Goupil {VERSION}")
    commandes = analyse.add_subparsers(dest="commande")
    inst = commandes.add_parser("installer", help="installe le pont, le déclare à Firefox et à Claude Code")
    inst.add_argument("--sans-claude", action="store_true",
                      help="ne pas toucher à Claude Code (affiche seulement la commande)")
    commandes.add_parser("etat", help="diagnostic : qu'est-ce qui est en place ?")
    commandes.add_parser("desinstaller", help="retire tout ce que « installer » a posé")
    commandes.add_parser("mcp", help="serveur MCP « stdio » (lancé par Claude Code)")
    options = analyse.parse_args()

    if options.commande == "installer":
        sys.exit(installer(options.sans_claude))
    if options.commande == "etat":
        sys.exit(etat())
    if options.commande == "desinstaller":
        sys.exit(desinstaller())
    if options.commande == "mcp":
        role_mcp()
        return
    analyse.print_help()


if __name__ == "__main__":
    main()
