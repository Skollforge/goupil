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
#                 standard, et ouvre une prise privée pour Claude : socket
#                 Unix (Linux), ou 127.0.0.1 + clé du fichier privé
#                 prise.json (Windows, qui n'a pas de socket Unix en Python).
#    mcp          Claude Code le lance (serveur MCP « stdio ») : il reçoit
#                 les demandes de Claude et les relaie à l'hôte par la prise.
#    installer    se copie dans ~/.local/share/goupil/ (Windows :
#                 %LOCALAPPDATA%\Goupil\), se déclare à Firefox (Windows : clé
#                 du registre HKCU),
#                 s'enregistre dans Claude Code, puis demande ton accord
#                 dans Firefox (bouton « Autoriser »).
#    etat         diagnostic : qu'est-ce qui est en place, qu'est-ce qui manque ?
#    desinstaller retire tout ce que « installer » a posé.
#
#  Le trajet d'une demande :
#    Claude Code ⇄ goupil.py mcp ⇄ prise privée ⇄ goupil.py hôte ⇄ Firefox
#
#  Trajet de secours, la « boucle locale » : quand Firefox ne peut pas lancer
#  l'hôte lui-même (Firefox en Flatpak ou en Snap, le plus souvent), c'est
#  « goupil.py mcp » qui tient la porte : il écoute sur 127.0.0.1 (et
#  seulement là), l'extension vient s'y brancher (WebSocket).
#    Claude Code ⇄ goupil.py mcp ⇄ 127.0.0.1:47610 ⇄ Firefox
#  La première fois, un échange de clés X25519 donne deux codes à 6
#  chiffres : celui de Claude, que l'utilisateur tape dans Firefox, puis
#  celui de Firefox, qu'il donne à Claude (outil goupil_appairer). Un
#  intermédiaire obtiendrait d'autres codes. Ensuite, un secret commun :
#  chacun prouve à l'autre qu'il le connaît (preuve liée au port), sans
#  jamais l'envoyer.
#
#  Sécurité :
#    - trajet direct : aucun port réseau ; boucle locale : 127.0.0.1
#      seulement, jamais joignable depuis une autre machine, et rien n'y
#      passe sans le secret de l'appairage ;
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
import base64
import hashlib
import hmac
import itertools
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional, Union

VERSION = "0.6.0"

WINDOWS = sys.platform == "win32"
# Prise hôte ↔ mcp en TCP (127.0.0.1 + clé) : obligatoire sous Windows (pas de
# socket Unix dans Python), forçable sous Linux pour les tests seulement (voir
# plus bas : jamais pour la copie installée, qui garde le contrôle du noyau)
PRISE_TCP = WINDOWS

NOM_HOTE = "goupil"                       # nom de l'hôte natif pour Firefox
ID_EXTENSION = "goupil@skollforge.github.io"
NOM_MCP = "firefox"                       # outils « mcp__firefox__* » dans Claude

DELAI_ACTION = 90.0          # une action dans Firefox (page lente comprise)
DELAI_AUTORISATION = 120.0   # le temps de cliquer « Autoriser » dans Firefox
TAILLE_MAX_VERS_FIREFOX = 1_000_000   # Firefox refuse les messages du pont au-delà de 1 Mo
DELAI_ATTENTE_HOTE = 90.0    # installer : le temps que Firefox lance l'hôte (fenêtre du système comprise pour un Snap)

# Boucle locale : port fixe, puis 3 de repli si un autre programme le tient
# déjà (l'extension les essaie dans le même ordre). Zone non attribuée par
# l'IANA, aucun n'est bloqué par Firefox.
PORTS_BOUCLE = (47610, 47611, 47612, 47613)
if os.environ.get("GOUPIL_PORTS_TEST"):   # tests seulement : ne pas croiser un vrai Goupil
    PORTS_BOUCLE = tuple(int(p) for p in os.environ["GOUPIL_PORTS_TEST"].split(","))
DELAI_ATTENTE_FIREFOX = 12.0   # l'extension refrappe à la porte toutes les 10 s au plus
DELAI_APPAIRAGE = 300.0        # appairage : le temps de taper les deux codes
ESSAIS_CODE = 3                # fautes de frappe permises sur chaque code
TAILLE_MAX_MESSAGE = 2**26     # 64 Mo : une capture d'écran tient largement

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


def dossier_windows() -> Path:
    """Sous Windows, TOUT Goupil vit ici : pont, lanceur, manifeste, secrets.
    %LOCALAPPDATA% n'est lisible que par ton compte (et les administrateurs)."""
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base and os.path.isabs(base) else Path.home() / "AppData" / "Local") / "Goupil"


def dossier_installation() -> Path:
    if WINDOWS:
        return dossier_windows()
    return dossier_xdg("XDG_DATA_HOME", ".local/share") / "goupil"


if not WINDOWS and os.environ.get("GOUPIL_PRISE_TCP"):
    PRISE_TCP = Path(__file__).resolve().parent != dossier_installation().resolve()


def fichier_autorisation() -> Path:
    if WINDOWS:
        return dossier_windows() / "autorisation"
    return dossier_xdg("XDG_CONFIG_HOME", ".config") / "goupil" / "autorisation"


def chemin_prise() -> Path:
    """La prise privée entre l'hôte et Claude. Linux : socket Unix dans
    $XDG_RUNTIME_DIR, dossier en mémoire propre à ton compte, vidé à la
    déconnexion. Windows (et tests en TCP) : un fichier « prise.json »
    (port + clé du lancement en cours) dans un dossier privé."""
    nom = "prise.json" if PRISE_TCP else "pont.sock"
    if WINDOWS:
        return dossier_windows() / nom
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isdir(base):
        return Path(base) / "goupil" / nom
    return Path(f"/tmp/goupil-{os.getuid()}") / nom


def dossier_prive(dossier: Path) -> None:
    """Crée le dossier en 700 et vérifie qu'il est bien à nous (et pas un
    lien posé par quelqu'un d'autre, cas du repli dans /tmp). Windows : le
    dossier hérite des droits de %LOCALAPPDATA% (ton compte seulement)."""
    if WINDOWS:
        dossier.mkdir(parents=True, exist_ok=True)
        return
    dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
    infos = os.lstat(dossier)
    if not stat.S_ISDIR(infos.st_mode) or infos.st_uid != os.getuid():
        raise SystemExit(f"Goupil : {dossier} n'est pas un dossier à toi, refus par prudence.")
    os.chmod(dossier, 0o700)


def dossiers_hotes_firefox() -> list[Cible]:
    """Où Firefox cherche les hôtes natifs d'un utilisateur, sous Linux.

    - ~/.mozilla/native-messaging-hosts : lu par Firefox classique, par le
      Firefox Snap d'Ubuntu (via le portail, qui lit CE dossier, jamais
      ~/snap), par Floorp et Zen, et par tous les Flatpak passés par
      xdg-native-messaging-proxy. Créé même si ~/.mozilla n'existe pas.
    - ~/.config/mozilla/native-messaging-hosts : lu en priorité à partir de
      Firefox 164 (rangement XDG) ; sans effet avant.
    Windows : une clé du registre (chaîne), pas un dossier.
    """
    if WINDOWS:
        return [CLE_REGISTRE]
    return [
        Path.home() / ".mozilla" / "native-messaging-hosts",
        dossier_xdg("XDG_CONFIG_HOME", ".config") / "mozilla" / "native-messaging-hosts",
    ]


CLE_REGISTRE = "Software\\Mozilla\\NativeMessagingHosts\\" + NOM_HOTE   # HKEY_CURRENT_USER


def variantes_windows() -> list[dict]:
    """Windows : profils dans %APPDATA% ; toutes ces variantes lisent la même
    clé de registre (LibreWolf compris, vérifié le 13/12/2026). Le Firefox du
    Microsoft Store a ses profils dans un dossier virtualisé."""
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    store = sorted((local / "Packages").glob("Mozilla.Firefox_*/LocalCache/Roaming/Mozilla/Firefox/Profiles"))
    return [
        {"nom": "Firefox", "profils": [appdata / "Mozilla/Firefox/Profiles"], "hotes": [CLE_REGISTRE]},
        {"nom": "Firefox (Microsoft Store)", "profils": store, "hotes": [CLE_REGISTRE]},
        {"nom": "LibreWolf", "profils": [appdata / "librewolf/Profiles"], "hotes": [CLE_REGISTRE]},
        {"nom": "Floorp", "profils": [appdata / "Floorp/Profiles"], "hotes": [CLE_REGISTRE]},
        {"nom": "Zen", "profils": [appdata / "zen/Profiles"], "hotes": [CLE_REGISTRE]},
        {"nom": "Waterfox", "profils": [appdata / "Waterfox/Profiles"], "hotes": [CLE_REGISTRE]},
    ]


def variantes() -> list[dict]:
    """Les variantes de Firefox connues : où sont leurs profils, où elles
    cherchent les hôtes natifs, et si elles sont enfermées (Flatpak : elles
    ne lancent le pont qu'avec xdg-native-messaging-proxy, réglé à la main ;
    sinon, boucle locale). Sources vérifiées le 11/12/2026 (code de chacune)."""
    if WINDOWS:
        return variantes_windows()
    m, c, app = Path.home(), dossier_xdg("XDG_CONFIG_HOME", ".config"), Path.home() / ".var" / "app"
    firefox = dossiers_hotes_firefox()
    return [
        {"nom": "Firefox", "profils": [m / ".mozilla/firefox", c / "mozilla/firefox"], "hotes": firefox},
        {"nom": "Firefox Snap", "profils": [m / "snap/firefox/common/.mozilla/firefox"], "hotes": firefox},
        {"nom": "Firefox Flatpak", "confine": True, "hotes": firefox,
         "profils": [app / "org.mozilla.firefox/.mozilla/firefox", app / "org.mozilla.firefox/config/mozilla/firefox"]},
        # LibreWolf lit son dossier puis ~/.mozilla (depuis 06/2025) : son dossier suffit
        {"nom": "LibreWolf", "profils": [m / ".librewolf", c / "librewolf/librewolf"],
         "hotes": [m / ".librewolf/native-messaging-hosts"]},
        {"nom": "LibreWolf Flatpak", "confine": True, "hotes": firefox,
         "profils": [app / "io.gitlab.librewolf-community/.librewolf"]},
        {"nom": "Floorp", "profils": [m / ".floorp", c / "floorp"], "hotes": firefox},
        {"nom": "Floorp Flatpak", "confine": True, "hotes": firefox,
         "profils": [app / "one.ablaze.floorp/.floorp", app / "one.ablaze.floorp/config/floorp"]},
        {"nom": "Zen", "profils": [m / ".zen", c / "zen"], "hotes": firefox},
        {"nom": "Zen Flatpak", "confine": True, "hotes": firefox,
         "profils": [app / "app.zen_browser.zen/.zen", app / "app.zen_browser.zen/config/zen"]},
        # Waterfox ne lit QUE son dossier
        {"nom": "Waterfox", "profils": [m / ".waterfox"], "hotes": [m / ".waterfox/native-messaging-hosts"]},
        {"nom": "Waterfox Flatpak", "confine": True, "hotes": firefox,
         "profils": [app / "net.waterfox.waterfox/.waterfox"]},
    ]


def goupil_dans(racine: Path) -> bool:
    """Goupil est-il installé dans un des profils rangés sous cette racine ?"""
    for liste in itertools.islice(racine.glob("*/extensions.json"), 50):
        try:
            if ID_EXTENSION in liste.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            continue
    return any(racine.glob(f"*/extensions/{ID_EXTENSION}.xpi"))


def variantes_trouvees() -> list[tuple[dict, bool]]:
    """Les variantes présentes sur ce compte (un dossier de profils existe),
    et pour chacune : Goupil y est-il installé ?"""
    trouvees = []
    for v in variantes():
        racines = [r for r in v["profils"] if r.is_dir()]
        if racines:
            trouvees.append((v, any(goupil_dans(r) for r in racines)))
    return trouvees


def dossiers_hotes_a_declarer() -> list[Cible]:
    """Seulement les variantes où Goupil est installé. Si on ne le trouve
    nulle part (profil ailleurs, extension temporaire…) : Firefox, comme avant."""
    dossiers: list[Cible] = []
    for v, avec_goupil in variantes_trouvees():
        if avec_goupil:
            dossiers += [d for d in v["hotes"] if d not in dossiers]
    if not dossiers:
        dire("ℹ️  Goupil n'apparaît dans aucun profil de Firefox (ni LibreWolf, Floorp, Zen, Waterfox) :")
        dire("   je le déclare à Firefox par défaut.")
        dossiers = dossiers_hotes_firefox()
    return dossiers


def variantes_sans_trajet_direct() -> list[str]:
    return [v["nom"] for v, avec_goupil in variantes_trouvees() if avec_goupil and v.get("confine")]


def seulement_enfermes(snap_refuse: bool = False) -> bool:
    """Goupil n'est-il installé QUE dans des Firefox qui ne lanceront pas le
    pont eux-mêmes ? (Flatpak sans proxy et, si « snap_refuse », un Snap à
    qui le système a refusé le lancement.) Le trajet direct est alors sans
    objet : tout passe par la boucle locale."""
    avec_goupil = [v for v, avec in variantes_trouvees() if avec]
    return bool(avec_goupil) and all(
        v.get("confine") or (snap_refuse and v["nom"] == "Firefox Snap") for v in avec_goupil)


def tous_dossiers_hotes() -> list[Cible]:
    dossiers: list[Cible] = []
    for v in variantes():
        dossiers += [d for d in v["hotes"] if d not in dossiers]
    return dossiers


# ---------------------------------------------------------------------------
#  Déclaration du pont à Firefox : un manifeste dans un dossier (Linux), ou
#  une clé du registre qui pointe vers le manifeste (Windows)
# ---------------------------------------------------------------------------
def module_registre() -> Any:
    import winreg   # Windows seulement (remplaçable dans les tests)
    return winreg


def manifeste_windows() -> Path:
    return dossier_windows() / f"{NOM_HOTE}.json"


ABSENTE = object()   # la clé du registre n'existe pas (≠ valeur illisible : None)


def valeur_registre(cle: str) -> Any:
    """La valeur par défaut d'une clé HKCU : ABSENTE, le texte, ou None si
    elle existe mais n'est pas un texte (on n'y touche alors pas)."""
    reg = module_registre()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, cle) as k:
            try:
                valeur = reg.QueryValueEx(k, "")[0]
            except FileNotFoundError:   # clé sans valeur par défaut
                return ABSENTE
    except FileNotFoundError:
        return ABSENTE
    except OSError:
        return None
    return valeur if isinstance(valeur, str) else None


def est_notre_manifeste(valeur: Any) -> bool:
    """La clé désigne-t-elle EXACTEMENT notre manifeste (casse indifférente) ?"""
    def forme(chemin: str) -> str:
        return chemin.replace("/", "\\").casefold()
    return isinstance(valeur, str) and forme(valeur) == forme(str(manifeste_windows()))


# Où déclarer le pont : un dossier de manifestes (Path, Linux) ou une clé du
# registre HKCU (str, Windows). Les trois fonctions suivantes font les deux.
Cible = Union[Path, str]


def declarer(cible: Cible, manifeste: str) -> str:
    """Déclare le pont à Firefox dans « cible ». Renvoie ce qu'il faut afficher."""
    if isinstance(cible, str):
        actuelle = valeur_registre(cible)
        if actuelle is None:
            raise ErreurPilote(f"la clé HKCU\\{cible} existe mais est illisible : je n'y touche pas")
        if actuelle is not ABSENTE and not est_notre_manifeste(actuelle):
            raise ErreurPilote(f"la clé HKCU\\{cible} désigne déjà un AUTRE programme (ou un ancien "
                               "dossier de Goupil) : je n'y touche pas")
        ecrire_fichier(manifeste_windows(), manifeste, 0o644)
        reg = module_registre()
        with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, cible, 0, reg.KEY_WRITE) as k:
            reg.SetValueEx(k, "", 0, reg.REG_SZ, str(manifeste_windows()))
        return f"registre HKCU\\{cible}"
    ecrire_fichier(cible / f"{NOM_HOTE}.json", manifeste, 0o644)
    return court(cible / f"{NOM_HOTE}.json")


def est_declare(cible: Cible) -> bool:
    if isinstance(cible, str):
        return est_notre_manifeste(valeur_registre(cible)) and manifeste_windows().is_file()
    return (cible / f"{NOM_HOTE}.json").exists()


def retirer_declaration(cible: Cible) -> None:
    if isinstance(cible, str):
        if est_notre_manifeste(valeur_registre(cible)):   # jamais la clé d'un autre programme
            reg = module_registre()
            try:
                reg.DeleteKey(reg.HKEY_CURRENT_USER, cible)
                dire(f"🗑️  Retiré : registre HKCU\\{cible}")
            except OSError as e:
                dire(f"⚠️  Clé HKCU\\{cible} pas retirée : {e}")
        return
    for nom in (f"{NOM_HOTE}.json", f"{NOM_HOTE}.json.tmp"):
        if (cible / nom).exists():
            (cible / nom).unlink()
            dire(f"🗑️  Retiré : {court(cible / nom)}")
    retirer_dossier_vide(cible)
    retirer_dossier_vide(cible.parent)   # ~/.mozilla ou ~/.config/mozilla, s'ils sont vides


# ---------------------------------------------------------------------------
#  Autorisation : un secret créé par l'hôte quand tu cliques « Autoriser »
#  dans Firefox. Sans lui, l'hôte demande ton accord avant de servir Claude.
# ---------------------------------------------------------------------------
def lire_autorisation() -> Optional[str]:
    try:
        valeur = fichier_autorisation().read_text(encoding="utf-8").strip()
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
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(valeur + "\n")
    os.replace(provisoire, chemin)
    return valeur


def revoquer_autorisation() -> None:
    try:
        fichier_autorisation().unlink()
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
#  Boucle locale : le secret de l'appairage
#
#  Chemin volontairement FIXE (~/.config/goupil/boucle, sans $XDG_CONFIG_HOME) :
#  un Claude en Flatpak a son propre $XDG_CONFIG_HOME, mais voit le même
#  dossier personnel qu'un Claude classique ; tous partagent ainsi un seul
#  appairage.
# ---------------------------------------------------------------------------
def fichier_cle_boucle() -> Path:
    if WINDOWS:
        return dossier_windows() / "boucle"
    return Path.home() / ".config" / "goupil" / "boucle"


def lire_cle_boucle() -> Optional[bytes]:
    try:
        valeur = bytes.fromhex(fichier_cle_boucle().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return valeur if len(valeur) == 32 else None


def ecrire_cle_boucle(cle: bytes) -> None:
    dossier_prive(fichier_cle_boucle().parent)
    ecrire_fichier(fichier_cle_boucle(), cle.hex() + "\n", 0o600)


def effacer_cle_boucle() -> None:
    try:
        fichier_cle_boucle().unlink()
    except FileNotFoundError:
        pass


def preuve(cle: bytes, etiquette: str, *morceaux: str) -> str:
    """HMAC-SHA256 de « etiquette|morceau|… » : prouve qu'on connaît le secret
    sans l'envoyer. L'étiquette dit QUI prouve à QUI : une preuve ne peut
    pas être renvoyée dans l'autre sens."""
    return hmac.new(cle, "|".join((etiquette,) + morceaux).encode(), hashlib.sha256).hexdigest()


def preuve_valide(cle: bytes, recue: Any, etiquette: str, *morceaux: str) -> bool:
    # En octets : compare_digest refuse les chaînes non ASCII (TypeError)
    return isinstance(recue, str) and hmac.compare_digest(
        preuve(cle, etiquette, *morceaux).encode(), recue.encode("utf-8", "replace"))


# ---------------------------------------------------------------------------
#  X25519 (RFC 7748, § 5) en Python pur : la bibliothèque standard n'a pas
#  de courbes elliptiques. Pas à temps constant, mais les clés ne servent
#  qu'une fois (un appairage) et ne quittent jamais la machine.
# ---------------------------------------------------------------------------
_P25519 = 2**255 - 19
BASE_X25519 = (9).to_bytes(32, "little")


def x25519(scalaire: bytes, point: bytes) -> bytes:
    k = bytearray(scalaire)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    n = int.from_bytes(bytes(k), "little")
    x1 = int.from_bytes(point, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, echange = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        bit = (n >> t) & 1
        if echange ^ bit:
            x2, x3, z2, z3 = x3, x2, z3, z2
        echange = bit
        a, b, c, d = x2 + z2, x2 - z2, x3 + z3, x3 - z3
        aa, bb = a * a % _P25519, b * b % _P25519
        e = aa - bb
        da, cb = d * a % _P25519, c * b % _P25519
        x3, z3 = (da + cb) ** 2 % _P25519, x1 * (da - cb) ** 2 % _P25519
        x2, z2 = aa * bb % _P25519, e * (aa + 121665 * e) % _P25519
    if echange:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P25519 - 2, _P25519) % _P25519).to_bytes(32, "little")


def code_de(trace: bytes, etiquette: bytes) -> str:
    """Un code à 6 chiffres (« 123 456 ») tiré de l'échange."""
    nombre = int.from_bytes(hashlib.sha256(etiquette + trace).digest()[:4], "big") % 1_000_000
    return f"{nombre // 1000:03d} {nombre % 1000:03d}"


def codes_et_cle(partage: bytes, cle_claude: bytes, cle_firefox: bytes,
                 alea_claude: bytes, alea_firefox: bytes) -> tuple[str, str, bytes]:
    """Les deux codes et le secret commun, tirés de l'échange (même calcul
    dans background.js) :
      - code de Claude : affiché par Claude, TAPÉ dans Firefox (Firefox sait
        ainsi qu'il parle au vrai Claude) ;
      - code de Firefox : affiché par Firefox une fois le premier bon, puis
        donné à Claude (Claude sait ainsi qu'un humain a vu la vraie fenêtre
        de Firefox). Un intermédiaire aurait un échange différent de chaque
        côté, donc d'autres codes (1 chance sur un million par essai)."""
    if not any(partage):
        raise ErreurPilote("Échange de clés invalide (point de faible ordre) : appairage refusé.")
    trace = cle_claude + cle_firefox + alea_claude + alea_firefox
    secret = hmac.new(partage, b"goupil-cle" + trace, hashlib.sha256).digest()
    return code_de(trace, b"goupil-code-claude"), code_de(trace, b"goupil-code-firefox"), secret


def meme_code(attendu: str, recu: Any) -> bool:
    """Compare un code tapé (espaces, tirets tolérés) à celui attendu."""
    chiffres = "".join(c for c in str(recu) if c.isdigit())[:12]
    return hmac.compare_digest(attendu.replace(" ", "").encode(), chiffres.encode())


# ---------------------------------------------------------------------------
#  WebSocket (RFC 6455), juste ce qu'il faut pour l'extension : messages
#  texte, fragments, ping, fermeture. L'extension masque ses trames (exigé
#  par la norme), la porte jamais.
# ---------------------------------------------------------------------------
GUID_WEBSOCKET = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def origine_extension(origine: str) -> bool:
    """Une page d'extension Firefox (« moz-extension://<uuid> »). Une page web
    ne peut pas mentir sur son origine ; un programme local, si : ce n'est
    qu'un premier filtre, l'appairage fait le reste."""
    debut = "moz-extension://"
    reste = origine[len(debut):] if origine.startswith(debut) else ""
    return 0 < len(reste) <= 64 and all(c in "0123456789abcdef-" for c in reste)


async def poignee_websocket(lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter,
                            premiere_ligne: bytes) -> bool:
    """Lit la demande d'ouverture et répond « 101 » si elle vient d'une
    extension Firefox ; « 403 » sinon."""
    entetes: dict = {}
    for _ in range(64):
        ligne = await asyncio.wait_for(lecteur.readline(), 5)
        if ligne in (b"\r\n", b"\n", b""):
            break
        nom, _, valeur = ligne.decode("latin-1").partition(":")
        entetes[nom.strip().lower()] = valeur.strip()
    cle = entetes.get("sec-websocket-key", "")
    if premiere_ligne.split(b" ")[:2] == [b"GET", b"/"] and "upgrade" not in entetes:
        # Simple sondage de l'extension (« quelqu'un est là ? ») : 204, sans
        # rien dire de plus (un 403 s'afficherait en rouge dans sa console)
        ecrivain.write(b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        return False
    valide = (premiere_ligne.split(b" ")[:2] == [b"GET", b"/"]
              and "websocket" in entetes.get("upgrade", "").lower()
              and origine_extension(entetes.get("origin", ""))
              and 16 <= len(cle) <= 64)
    if not valide:
        ecrivain.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        return False
    accepte = base64.b64encode(hashlib.sha1((cle + GUID_WEBSOCKET).encode()).digest()).decode()  # nosec B324
    ecrivain.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accepte}\r\n\r\n").encode())
    await ecrivain.drain()
    return True


def trame_websocket(code: int, donnees: bytes) -> bytes:
    n = len(donnees)
    if n < 126:
        tete = struct.pack("!BB", 0x80 | code, n)
    elif n < 65536:
        tete = struct.pack("!BBH", 0x80 | code, 126, n)
    else:
        tete = struct.pack("!BBQ", 0x80 | code, 127, n)
    return tete + donnees


def demasquer(donnees: bytes, masque: bytes) -> bytes:
    """XOR avec le masque de 4 octets, d'un seul coup (rapide même pour une
    capture de plusieurs Mo)."""
    n = len(donnees)
    if not n:
        return b""
    motif = (masque * (n // 4 + 1))[:n]
    return (int.from_bytes(donnees, "little") ^ int.from_bytes(motif, "little")).to_bytes(n, "little")


async def lire_websocket(lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter) -> Optional[dict]:
    """Le prochain message JSON de l'extension, ou None si la liaison est
    finie (fermeture, trame invalide, message trop gros)."""
    morceaux: list[bytes] = []
    total = 0
    while True:
        b1, b2 = await lecteur.readexactly(2)
        code, fin = b1 & 0x0F, b1 & 0x80
        if not b2 & 0x80:
            return None   # trame non masquée : interdit pour un client
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", await lecteur.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await lecteur.readexactly(8))[0]
        if total + n > TAILLE_MAX_MESSAGE:
            return None
        masque = await lecteur.readexactly(4)
        donnees = demasquer(await lecteur.readexactly(n), masque)
        if code == 0x8:        # fermeture
            return None
        if code == 0x9:        # ping → pong
            ecrivain.write(trame_websocket(0xA, donnees))
            continue
        if code == 0xA:        # pong
            continue
        if code not in (0x0, 0x1, 0x2):
            return None
        morceaux.append(donnees)
        total += n
        if fin:
            try:
                message = json.loads(b"".join(morceaux))
            except ValueError:
                morceaux, total = [], 0
                continue
            if isinstance(message, dict):
                return message
            morceaux, total = [], 0


def ecrire_websocket(ecrivain: asyncio.StreamWriter, message: dict) -> None:
    """Envoi d'un bloc (write est synchrone : deux envois ne s'entremêlent jamais)."""
    if not ecrivain.is_closing():
        ecrivain.write(trame_websocket(0x1, json.dumps(message, ensure_ascii=False).encode()))


# ---------------------------------------------------------------------------
#  Les outils proposés à Claude : mêmes noms et paramètres que l'extension
#  officielle « Claude in Chrome ». Chacun est exécuté par l'extension (code
#  écrit dans background.js et content.js, jamais reçu de l'extérieur).
# ---------------------------------------------------------------------------
OUTILS = json.loads(r"""[
 {
  "name": "tabs_context",
  "description": "Get context information about the current MCP tab group (a Firefox tab group named \"Claude\"). Returns all tab IDs inside the group if it exists. CRITICAL: You must get the context at least once before using other browser automation tools so you know what tabs exist. Each new conversation should create its own new tab (using tabs_create) rather than reusing existing tabs, unless the user explicitly asks to use an existing tab. The user can share one of their own tabs with you by dragging it into the \"Claude\" group.\n\ncreateIfEmpty: Creates a new \"Claude\" tab group with an empty background tab if none exists (where it opens is the user's choice in Goupil's options; it never takes focus). If the group already exists, this parameter has no effect.",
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
  "description": "Creates a new empty tab in the MCP tab group, in the background (never brought in front of the user; screenshots still work). CRITICAL: You must get the context using tabs_context at least once before using other browser automation tools so you know what tabs exist. Tabs you create are yours to clean up: close each one with tabs_close as soon as you no longer need it, and close any that remain before finishing your task. Leave a tab open only if the user asked to see it or wants it kept open.",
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
MAX_INCONNUS = 8          # prise TCP : visiteurs pas encore reconnus en même temps
TAILLE_LIGNE_COURTE = 512  # prise TCP : défi-réponse, avant toute preuve
DELAI_RECONNAISSANCE = 2   # prise TCP : secondes pour tout le défi-réponse (Claude : quelques ms)


async def ligne_courte(lecteur: asyncio.StreamReader) -> bytes:
    """Une ligne de TAILLE_LIGNE_COURTE octets au plus (ValueError au-delà)."""
    ligne = b""
    while not ligne.endswith(b"\n"):
        octet = await lecteur.read(1) if len(ligne) < TAILLE_LIGNE_COURTE else b""
        if not octet:
            raise ValueError("ligne trop longue ou coupée")
        ligne += octet
    return ligne


# =============================================================================
#  Mise à jour automatique du pont (à partir de la 0.6.0)
#
#  L'extension (signée par Mozilla) épingle la version du pont qu'elle
#  attend, son adresse et son empreinte SHA-256. Quand elle trouve un pont
#  plus ancien, elle lui demande de se mettre à jour : il télécharge CETTE
#  version, vérifie l'empreinte et remplace son propre fichier d'un coup.
#  Hôte lancé par Firefox (trajet direct) : il s'arrête aussitôt, Firefox le
#  relance avec la nouvelle version. Porte de la boucle locale (dans le
#  « goupil.py mcp » de Claude) : il continue de servir sa session (Claude ne
#  relance pas un serveur MCP arrêté) ; le prochain lancement sera neuf et
#  fera céder la vieille porte. Jamais de retour en arrière, jamais d'autre
#  adresse que les versions publiées du dépôt, jamais un fichier qu'on n'a
#  pas installé nous-mêmes (lien symbolique, installé par Nix ou un paquet,
#  dossier partagé avec d'autres comptes : on n'y touche pas).
#  Seul appel réseau du pont : vers raw.githubusercontent.com (GitHub voit
#  l'adresse IP), seulement quand l'extension le demande ; débrayable dans
#  les options de l'extension.
# =============================================================================
URL_PONT = re.compile(r"https://raw\.githubusercontent\.com/Skollforge/goupil/v(\d+\.\d+\.\d+)/pont/goupil\.py")
TAILLE_MAX_PONT = 2 * 1024 * 1024
# Refus de fond : plus jamais de tentative dans ce processus. Échec réseau
# (VPN qui monte, pas de Wi-Fi) : nouvel essai permis 10 min plus tard.
REFUS_DEFINITIFS = {"pas plus récente", "adresse refusée", "empreinte illisible", "pas la copie installée",
                    "fichier non modifiable", "empreinte différente", "version différente dans le fichier",
                    "fichier trop gros", "fait"}
_maj: dict = {"verrou": threading.Lock(), "fini": False, "pas_avant": 0.0, "raison": ""}


def version_tuple(version: Any) -> tuple:
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+){0,3}", version):
        return ()
    return tuple(int(n) for n in version.split("."))


def plus_recente(a: Any, b: Any) -> bool:
    """a strictement plus récente que b (fausse si l'une est illisible)."""
    ta, tb = version_tuple(a), version_tuple(b)
    return bool(ta) and bool(tb) and ta > tb


def mettre_a_jour_pont(demande: dict) -> str:
    """Remplace le pont installé par la version demandée. Renvoie « fait »,
    ou la raison du refus (jamais d'exception)."""
    version, empreinte, url = demande.get("version"), demande.get("sha256"), demande.get("url")
    if not plus_recente(version, VERSION):
        return "pas plus récente"
    trouve = URL_PONT.fullmatch(url) if isinstance(url, str) else None
    if not trouve or trouve.group(1) != version:
        return "adresse refusée"
    if not isinstance(empreinte, str) or not re.fullmatch(r"[0-9a-f]{64}", empreinte):
        return "empreinte illisible"
    cible = dossier_installation() / "goupil.py"
    try:
        if cible.is_symlink() or Path(__file__).resolve() != cible.resolve():
            return "pas la copie installée"
        if not WINDOWS:
            # Fichier et dossier à nous seuls (un dossier partagé laisserait un
            # autre compte glisser son code entre la vérification et le lancement)
            for chemin in (cible, cible.parent):
                infos = chemin.stat()
                if infos.st_uid != os.getuid() or infos.st_mode & 0o022:
                    return "pas la copie installée"
    except OSError:
        return "pas la copie installée"
    if not (os.access(cible, os.W_OK) and os.access(cible.parent, os.W_OK)):
        return "fichier non modifiable"
    import urllib.request
    try:
        # User-Agent neutre : ni la version de Python, ni rien d'autre
        requete = urllib.request.Request(url, headers={"User-Agent": "goupil"})
        with urllib.request.urlopen(requete, timeout=30) as reponse:  # nosec B310 : https imposé par URL_PONT
            contenu = reponse.read(TAILLE_MAX_PONT + 1)
    except (OSError, ValueError) as e:
        return f"téléchargement impossible ({type(e).__name__})"
    if len(contenu) > TAILLE_MAX_PONT:
        return "fichier trop gros"
    if not hmac.compare_digest(hashlib.sha256(contenu).hexdigest(), empreinte):
        return "empreinte différente"
    if f'VERSION = "{version}"'.encode() not in contenu:
        return "version différente dans le fichier"
    try:
        # D'un coup (jamais de fichier à moitié écrit), sans suivre de lien posé
        # à la place du fichier provisoire ; ni setuid ni écriture pour les autres
        ecrire_fichier(cible, contenu, stat.S_IMODE(cible.stat().st_mode) & 0o755)
    except OSError as e:
        return f"écriture impossible ({type(e).__name__})"
    return "fait"


# Échecs que l'utilisateur doit voir (badge « ! »), en codes stables que
# l'extension traduit. Pas les autres : réseau (nouvel essai dans 10 min),
# copie pas installée par nous ou non modifiable (paquet, Nix, lien : voulu).
CODES_ECHEC = {"adresse refusée": "publication", "empreinte illisible": "publication",
               "empreinte différente": "publication", "version différente dans le fichier": "publication",
               "fichier trop gros": "publication"}


def mettre_a_jour_en_fond(demande: dict, arreter: bool, prevenir: Any = None) -> None:
    """Une tentative à la fois ; « arreter » : hôte lancé par Firefox, qui le
    relancera avec le nouveau fichier ; « prevenir(raison) » : dit l'échec à
    l'extension, qui propose de refaire la connexion."""
    with _maj["verrou"]:
        if _maj["fini"] or time.monotonic() < _maj["pas_avant"]:
            # Déjà tenté : pas de nouveau téléchargement, mais l'extension
            # (rebranchée entre-temps) doit encore savoir que ça a échoué
            resultat = _maj.get("raison", "")
            if resultat in CODES_ECHEC and prevenir is not None:
                prevenir(CODES_ECHEC[resultat])
            return
        resultat = mettre_a_jour_pont(demande)
        _maj["raison"] = resultat
        if resultat in REFUS_DEFINITIFS:
            _maj["fini"] = True
        else:
            _maj["pas_avant"] = time.monotonic() + 600
    if resultat == "fait":
        if arreter:
            os._exit(0)
        return
    if resultat in CODES_ECHEC and prevenir is not None:
        prevenir(CODES_ECHEC[resultat])
    if resultat not in ("pas plus récente", "pas la copie installée", "fichier non modifiable"):
        # Seulement les vrais échecs (le succès se voit dans le badge)
        print(f"Goupil : mise à jour du pont impossible : {resultat}", file=sys.stderr)


class Hote:
    def __init__(self) -> None:
        self.compteur = itertools.count(1)
        self.attentes: dict[int, asyncio.Future] = {}
        self.demande: Optional[asyncio.Future] = None   # accord en attente
        self.cle_prise: Optional[bytes] = None           # prise TCP : clé de ce lancement
        self.inconnus = 0                                # prise TCP : visiteurs pas encore reconnus
        self.arreter_apres_maj = True                    # hôte de Firefox : relancé par lui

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
            if isinstance(message, dict):
                self.recevoir(message)

    def recevoir(self, message: dict) -> None:
        """Un message de l'extension : réponse à une action, accord, révocation."""
        if message.get("type") == "accord":
            if self.demande and not self.demande.done():
                self.demande.set_result(message.get("accepte") is True)
        elif message.get("type") == "revoquer":
            revoquer_autorisation()   # les deux secrets, quel que soit le trajet
            effacer_cle_boucle()
        elif message.get("type") == "mettre-a-jour":
            # Dans un fil : le téléchargement ne doit pas bloquer les actions
            boucle = asyncio.get_running_loop()

            def prevenir(code: str) -> None:
                # Depuis le fil de la mise à jour : on repasse par la boucle asyncio
                try:
                    boucle.call_soon_threadsafe(self.vers_extension, {"type": "maj-echec", "raison": code})
                except RuntimeError:
                    pass   # Firefox parti entre-temps : boucle fermée, plus personne à prévenir
            threading.Thread(target=mettre_a_jour_en_fond, args=(message, self.arreter_apres_maj, prevenir),
                             daemon=True, name="goupil-maj").start()
        elif isinstance(message.get("id"), int):
            attente = self.attentes.pop(message["id"], None)
            if attente and not attente.done():
                attente.set_result(message)

    def pret(self) -> bool:
        """L'extension est-elle là pour exécuter une action ? (Toujours, ici :
        c'est Firefox qui a lancé l'hôte.)"""
        return True

    async def appeler(self, methode: str, params: dict) -> dict:
        """Envoie une action à l'extension et attend sa réponse."""
        if not self.pret():
            return {"error": "Firefox s'est déconnecté : réessaie dans quelques secondes."}
        ident = next(self.compteur)
        message = {"id": ident, "method": methode, "params": params}
        # Firefox coupe la liaison si un message du pont dépasse 1 Mo : on
        # refuse proprement avant
        if len(json.dumps(message, ensure_ascii=False).encode()) > TAILLE_MAX_VERS_FIREFOX:
            return {"error": "Demande trop grosse pour Firefox (plus de 1 Mo) : découpe-la."}
        attente = asyncio.get_running_loop().create_future()
        self.attentes[ident] = attente
        self.vers_extension(message)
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
            # 0. Seul un programme de ton compte est servi : vérifié par le
            #    noyau (socket Unix), ou par la clé du fichier privé (TCP),
            #    AVANT tout le reste : sans elle, aucune fenêtre d'accord
            if PRISE_TCP:
                if not await self.reconnaitre(lecteur, repondre):
                    return
            elif uid_du_pair(ecrivain.get_extra_info("socket")) != os.getuid():
                return
            # 1. Présentation : Claude montre son autorisation, ou on demande ton accord
            bonjour = json.loads(await asyncio.wait_for(lecteur.readline(), 10))
            attendue = lire_autorisation()
            montree = bonjour.get("autorisation") if isinstance(bonjour, dict) else None
            if attendue and isinstance(montree, str) and hmac.compare_digest(
                    attendue.encode(), montree.encode("utf-8", "replace")):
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
            await self.servir_demandes(lecteur, repondre)
        except (asyncio.TimeoutError, ValueError, OSError, AttributeError):
            pass
        finally:
            ecrivain.close()

    async def reconnaitre(self, lecteur: asyncio.StreamReader, repondre: Any) -> bool:
        """Prise TCP : défi-réponse sur la clé de ce lancement (rangée dans
        prise.json, que seul ton compte peut lire). Chacun prouve qu'il la
        connaît, sans jamais l'envoyer."""
        cle = self.cle_prise
        # N'importe quel compte de l'ordinateur peut frapper au port : peu de
        # visiteurs inconnus à la fois, et des lignes courtes (pas de quoi
        # remplir la mémoire avant d'avoir prouvé quoi que ce soit), et
        # DELAI_RECONNAISSANCE en tout pour chacun : un intrus qui occupe
        # toutes les places doit sans cesse se reconnecter
        if cle is None or self.inconnus >= MAX_INCONNUS:
            return False

        async def poignee_de_main() -> bool:
            bonjour = json.loads(await ligne_courte(lecteur))
            alea = str(bonjour.get("alea", ""))[:64]
            if bonjour.get("type") != "prise" or len(alea) < 32:
                return False
            alea_hote = secrets.token_hex(16)
            await repondre({"type": "defi", "alea": alea_hote,
                            "preuve": preuve(cle, "hote>claude", alea, alea_hote)})
            reponse = json.loads(await ligne_courte(lecteur))
            return isinstance(reponse, dict) and preuve_valide(
                cle, reponse.get("preuve"), "claude>hote", alea, alea_hote)

        self.inconnus += 1
        try:
            return await asyncio.wait_for(poignee_de_main(), DELAI_RECONNAISSANCE)
        except (asyncio.TimeoutError, ValueError, AttributeError, TypeError, OSError):
            return False
        finally:
            self.inconnus -= 1

    async def servir_demandes(self, lecteur: asyncio.StreamReader, repondre: Any,
                              autre: Any = None) -> None:
        """Les demandes d'un client Claude déjà reconnu, traitées en parallèle
        (un message JSON par ligne). « autre » reçoit les messages qui ne
        sont pas des actions (appairage, côté boucle locale)."""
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
            if not isinstance(demande, dict):
                continue
            if "method" not in demande:
                if autre is not None:
                    await autre(demande)
                continue
            tache = asyncio.ensure_future(traiter(demande))
            taches.add(tache)
            tache.add_done_callback(taches.discard)
        if taches:
            await asyncio.gather(*taches, return_exceptions=True)


def uid_du_pair(s: socket.socket) -> int:
    """Le compte Unix du programme à l'autre bout de la prise, d'après le
    noyau (impossible à falsifier)."""
    brut = s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", brut)[1]   # (pid, uid, gid)


def processus_vivant(pid: int) -> bool:
    """Ce processus existe-t-il encore ? (Windows : jamais os.kill, qui y
    TUERAIT le processus ; on demande au système son code de sortie.)"""
    if pid <= 0:
        return False
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            return True   # il existe, sous un autre compte
        return True
    import ctypes
    noyau = ctypes.WinDLL("kernel32", use_last_error=True)
    noyau.OpenProcess.restype = ctypes.c_void_p
    poignee = noyau.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not poignee:
        return ctypes.get_last_error() == 5   # accès refusé : il existe (autre compte)
    try:
        code = ctypes.c_ulong()
        noyau.GetExitCodeProcess(ctypes.c_void_p(poignee), ctypes.byref(code))
        return code.value == 259   # STILL_ACTIVE
    finally:
        noyau.CloseHandle(ctypes.c_void_p(poignee))


def lire_prise(chemin: Path) -> Optional[tuple[int, bytes]]:
    """Prise TCP : (port, clé) du lancement en cours, d'après prise.json.
    Un fichier laissé par un hôte arrêté brutalement (Firefox tué, PC
    éteint) est ignoré, sans attendre un port mort. Jamais effacé ici : un
    nouvel hôte a pu le remplacer entre-temps ; c'est lui qui le réécrit."""
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
        port, cle, pid = int(donnees["port"]), bytes.fromhex(donnees["cle"]), int(donnees["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not processus_vivant(pid):
        return None
    return (port, cle) if 0 < port < 65536 and len(cle) == 32 else None


def connecter_prise(chemin: Path, delai: float) -> socket.socket:
    """Se branche sur la prise de l'hôte et vérifie qui tient l'autre bout :
    le noyau (socket Unix) ou la preuve de la clé (TCP). OSError si
    personne n'écoute ; ErreurPilote si l'autre bout n'est pas notre hôte."""
    if not PRISE_TCP:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(delai)
        try:
            s.connect(str(chemin))
        except OSError:
            s.close()
            raise
        if uid_du_pair(s) != os.getuid():   # l'autre bout tourne sous ton compte
            s.close()
            raise ErreurPilote("Refus par prudence : la prise de Goupil est tenue par un autre compte.")
        return s
    prise = lire_prise(chemin)
    if prise is None:
        raise ConnectionRefusedError("pas de prise.json")
    port, cle = prise
    # Un hôte vivant répond en moins d'une milliseconde : délais courts
    s = socket.create_connection(("127.0.0.1", port), timeout=1)
    s.settimeout(2)
    try:
        fichier = s.makefile("rwb")
        alea = secrets.token_hex(16)
        envoyer_ligne(fichier, {"type": "prise", "alea": alea})
        defi = lire_ligne(fichier)
        alea_hote = str(defi.get("alea", ""))
        if defi.get("type") != "defi" or not preuve_valide(cle, defi.get("preuve"), "hote>claude", alea, alea_hote):
            # Un programme a repris le port d'un hôte arrêté : on ne lui dit rien
            raise ConnectionRefusedError("pas notre hôte")
        envoyer_ligne(fichier, {"preuve": preuve(cle, "claude>hote", alea, alea_hote)})
        fichier.close()   # la prise elle-même reste ouverte
    except BaseException:
        s.close()
        raise
    s.settimeout(delai)
    return s


def prise_occupee(chemin: Path) -> bool:
    """Un autre hôte (un autre Firefox, un autre profil) répond-il déjà ?"""
    try:
        connecter_prise(chemin, 2).close()
        return True
    except (OSError, ErreurPilote):
        return False


def lire_stdin_en_fil(lecteur: asyncio.StreamReader, boucle: asyncio.AbstractEventLoop) -> None:
    """Windows : asyncio ne sait pas lire le tuyau anonyme que Firefox
    branche sur l'entrée standard. Un fil le lit et passe les octets à la
    boucle d'événements."""
    def lire() -> None:
        while True:
            try:
                morceau = os.read(0, 65536)
            except OSError:
                morceau = b""
            if not morceau:
                boucle.call_soon_threadsafe(lecteur.feed_eof)
                return
            boucle.call_soon_threadsafe(lecteur.feed_data, morceau)
    threading.Thread(target=lire, daemon=True, name="goupil-stdin").start()


def prise_ecoute(port: int = 0) -> socket.socket:
    """Une prise d'écoute sur 127.0.0.1 (jamais 0.0.0.0). Sous Windows,
    SO_REUSEADDR laisserait un autre programme prendre le MÊME port en
    même temps : on exige au contraire l'usage exclusif."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # redémarrage rapide ; pas de partage
        s.bind(("127.0.0.1", port))
        s.listen(16)
    except OSError:
        s.close()
        raise
    return s


async def role_hote() -> None:
    hote = Hote()
    boucle = asyncio.get_running_loop()
    if WINDOWS:   # tuyaux de Firefox en binaire : jamais de \r\n glissé dans un message
        import msvcrt
        for fd in (0, 1):
            msvcrt.setmode(fd, os.O_BINARY)
    lecteur = asyncio.StreamReader(limit=2**26)
    if PRISE_TCP:   # Windows (et tests) : lecture par un fil
        lire_stdin_en_fil(lecteur, boucle)
    else:
        await boucle.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(lecteur), sys.stdin.buffer)

    prise = chemin_prise()
    dossier_prive(prise.parent)
    if prise_occupee(prise):
        # Un autre Firefox tient déjà la prise : on le dit à l'extension, puis
        # on surveille. Dès que l'autre se ferme, on s'arrête : l'extension
        # relance aussitôt un pont, qui prendra la prise libérée.
        hote.vers_extension({"type": "bonjour", "version": VERSION, "occupe": True})

        async def attendre_liberation() -> None:
            while prise_occupee(prise):
                await asyncio.sleep(5)

        taches = [asyncio.ensure_future(hote.ecouter_extension(lecteur)),
                  asyncio.ensure_future(attendre_liberation())]
        await asyncio.wait(taches, return_when=asyncio.FIRST_COMPLETED)
        for tache in taches:
            tache.cancel()
        return
    if PRISE_TCP:
        await servir_prise_tcp(hote, lecteur, prise)
        return
    try:
        prise.unlink()   # reste d'un Firefox arrêté brutalement
    except FileNotFoundError:
        pass
    serveur = await asyncio.start_unix_server(hote.servir_claude, path=str(prise), limit=TAILLE_MAX_VERS_FIREFOX * 2)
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


async def servir_prise_tcp(hote: Hote, lecteur: asyncio.StreamReader, prise: Path) -> None:
    """Prise TCP : un port libre au hasard sur 127.0.0.1, une clé neuve à
    chaque lancement ; les deux sont rangés dans prise.json (privé), que
    « goupil.py mcp » lit pour se présenter."""
    hote.cle_prise = secrets.token_bytes(32)
    ecoute = prise_ecoute(0)
    contenu = json.dumps({"port": ecoute.getsockname()[1], "cle": hote.cle_prise.hex(), "pid": os.getpid()}) + "\n"
    serveur = await asyncio.start_server(hote.servir_claude, sock=ecoute, limit=TAILLE_MAX_VERS_FIREFOX * 2)
    try:
        ecrire_fichier(prise, contenu, 0o600)
        hote.vers_extension({"type": "bonjour", "version": VERSION, "occupe": False})
        await hote.ecouter_extension(lecteur)
    finally:
        serveur.close()
        try:
            if prise.read_text(encoding="utf-8") == contenu:   # on n'efface que NOTRE prise
                prise.unlink()
        except OSError:
            pass


# =============================================================================
#  La « porte » : la boucle locale (127.0.0.1), tenue par un « goupil.py mcp »
#  quand Firefox ne peut pas lancer l'hôte lui-même (Flatpak, Snap…)
#
#  Deux sortes de visiteurs sur le même port, reconnus à leur première ligne :
#    - l'extension (WebSocket : « GET / HTTP/1.1 ») ;
#    - les « goupil.py mcp » (un message JSON par ligne), y compris celui
#      qui tient la porte.
#  Chacun prouve qu'il connaît le secret de l'appairage (défi-réponse), et
#  la porte aussi : un programme qui aurait pris le port avant nous ne
#  peut se faire passer ni pour Claude, ni pour Firefox.
#  Sans appairage, une seule chose passe : l'appairage lui-même, que la
#  porte relaie sans pouvoir s'en mêler (code calculé aux deux bouts).
# =============================================================================
CHAMPS_APPAIRAGE = {   # ce que la porte relaie, champ par champ (rien d'autre)
    "appairage1": ("engagement",),        # Claude → Firefox
    "appairage2": ("cle", "alea"),        # Firefox → Claude
    "appairage3": ("cle", "alea"),        # Claude → Firefox
    "appairage4": ("preuve",),            # Firefox → Claude (code de Claude bien tapé dans Firefox)
    "appairage-refus": (),                # dans les deux sens : abandon
    "appairage-fini": (),                 # Claude → Firefox (code de Firefox bien donné, secret enregistré)
}
VERS_FIREFOX = {"appairage1", "appairage3", "appairage-refus", "appairage-fini"}
VERS_CLAUDE = {"appairage2", "appairage4", "appairage-refus"}
ATTENTE_MAX = 60.0   # une extension non appairée qui traîne cède sa place au nouveau venu


def filtrer_appairage(message: dict) -> dict:
    type_ = message.get("type")
    return {"type": type_, **{c: str(message.get(c, ""))[:200] for c in CHAMPS_APPAIRAGE.get(type_, ())}}


class Porte(Hote):
    def __init__(self, port: int) -> None:
        super().__init__()
        # Le port entre dans chaque preuve : un relais posé sur un autre port
        # (qui ferait passer les preuves sans les comprendre) est démasqué
        self.port = str(port)
        self.lien: Optional[asyncio.StreamWriter] = None      # extension reconnue
        self.attente: Optional[asyncio.StreamWriter] = None   # extension pas (encore) appairée
        self.attente_depuis = 0.0
        self.relais: Any = None                # client Claude qui mène l'appairage en cours
        self.relais_jusqua = 0.0               # … jusqu'à cette heure au plus (pas de blocage sans fin)
        self.appairages_jusqua = 0.0           # pas de nouvel appairage avant cette heure
        self.changement = asyncio.Event()      # une extension arrive ou s'en va
        self.serveur: Any = None               # asyncio.Server qui tient le port
        self.arreter_apres_maj = False         # dans le processus MCP de Claude : on continue

    def pret(self) -> bool:
        return self.lien is not None and not self.lien.is_closing()

    def ceder(self) -> None:
        """Un pont plus récent veut la porte : on lâche le port et toutes les
        liaisons. Firefox et les autres Claude se rebranchent sur la nouvelle."""
        if self.serveur is not None:
            self.serveur.close()
            if hasattr(self.serveur, "close_clients"):   # Python ≥ 3.13
                self.serveur.close_clients()
        for ecrivain in (self.lien, self.attente):
            if ecrivain is not None:
                ecrivain.close()
        with _porte_verrou:
            _porte_ouverte[0] = False   # ce processus pourra en rouvrir une plus tard

    def relais_actif(self) -> Any:
        if self.relais is not None and time.monotonic() > self.relais_jusqua:
            self.relais = None
        return self.relais

    def etat_firefox(self) -> str:
        if self.pret():
            return "pret"
        if self.attente is not None and not self.attente.is_closing():
            return "non-appaire"
        return "absent"

    def vers_extension(self, message: dict) -> None:
        if self.lien is not None:
            ecrire_websocket(self.lien, message)

    def signaler(self) -> None:
        self.changement.set()
        self.changement = asyncio.Event()

    async def attendre_firefox(self, delai: float) -> None:
        limite = time.monotonic() + delai
        while self.etat_firefox() == "absent" and time.monotonic() < limite:
            try:
                await asyncio.wait_for(self.changement.wait(), limite - time.monotonic())
            except asyncio.TimeoutError:
                return

    async def accueillir(self, lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter) -> None:
        try:
            premiere = await asyncio.wait_for(lecteur.readline(), 10)
            if premiere.startswith(b"GET "):
                if await poignee_websocket(lecteur, ecrivain, premiere):
                    await self.servir_extension(lecteur, ecrivain)
            elif premiere.startswith(b"{"):
                await self.servir_claude_boucle(lecteur, ecrivain, premiere)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ValueError, OSError):
            pass
        finally:
            ecrivain.close()

    async def servir_extension(self, lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter) -> None:
        bonjour = await asyncio.wait_for(lire_websocket(lecteur, ecrivain), 10)
        if not bonjour or bonjour.get("type") != "bonjour":
            return
        alea_firefox = str(bonjour.get("alea", ""))
        if not 32 <= len(alea_firefox) <= 128:
            return
        # 1. La porte prouve qu'elle a le secret (si elle l'a), puis l'extension
        cle = lire_cle_boucle()
        alea = secrets.token_hex(16)
        ecrire_websocket(ecrivain, {"type": "defi", "alea": alea, "preuve":
                                    preuve(cle, "porte>firefox", self.port, alea_firefox, alea) if cle else None})
        reponse = await asyncio.wait_for(lire_websocket(lecteur, ecrivain), 10)
        reconnue = bool(cle) and isinstance(reponse, dict) and preuve_valide(
            cle, reponse.get("preuve"), "firefox>porte", self.port, alea_firefox, alea)
        if reconnue:
            # Une seule extension reconnue : si la place est tenue par une
            # liaison vivante (un autre Firefox, un autre profil), le nouveau
            # venu attend son tour sans éjecter l'autre (sinon ils se
            # chasseraient en boucle)
            if self.pret():
                return
            self.lien = ecrivain
            ecrire_websocket(ecrivain, {"type": "bonjour", "version": VERSION, "occupe": False})
        else:
            # Place d'attente : une vraie extension se rebranche toutes les
            # 30 s ; celle qui la garde plus d'une minute hors appairage (un
            # programme qui squatte) cède la place
            ancien = self.attente
            if ancien is not None and not ancien.is_closing():
                if self.relais_actif() is not None or time.monotonic() - self.attente_depuis < ATTENTE_MAX:
                    return
                ancien.close()
            self.attente = ecrivain
            self.attente_depuis = time.monotonic()
            ecrire_websocket(ecrivain, {"type": "non-appaire", "version": VERSION})
        self.signaler()
        try:
            while True:
                message = await lire_websocket(lecteur, ecrivain)
                if message is None:
                    return
                type_ = message.get("type")
                if reconnue and type_ == "revoquer":
                    # Les deux secrets : tous les Claude devront redemander
                    effacer_cle_boucle()
                    revoquer_autorisation()
                    return
                if reconnue and type_ != "accord":
                    self.recevoir(message)
                elif not reconnue and type_ in VERS_CLAUDE and self.relais_actif() is not None:
                    await self.relais(filtrer_appairage(message))
        finally:
            if self.lien is ecrivain:
                self.lien = None
                # Les actions en cours n'auront jamais de réponse : on le dit tout de suite
                for attente in list(self.attentes.values()):
                    if not attente.done():
                        attente.set_result({"error": "Firefox s'est déconnecté pendant l'action."})
            if self.attente is ecrivain:
                self.attente = None
                if self.relais_actif() is not None:
                    await self.relais({"type": "appairage-refus"})
                    self.relais = None
            self.signaler()

    async def servir_claude_boucle(self, lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter,
                                   premiere: bytes) -> None:
        verrou = asyncio.Lock()

        async def repondre(message: dict) -> None:
            async with verrou:
                ecrivain.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
                await ecrivain.drain()

        bonjour = json.loads(premiere)
        if not isinstance(bonjour, dict) or bonjour.get("type") != "bonjour":
            return
        alea_claude = str(bonjour.get("alea", ""))
        if not 32 <= len(alea_claude) <= 128:
            return
        # 1. La porte prouve qu'elle a le secret ; Claude prouve qu'il l'a aussi.
        #    Sans secret : rien à prouver, et seul l'appairage est permis.
        cle = lire_cle_boucle()
        alea = secrets.token_hex(16)
        await repondre({"type": "defi", "goupil": VERSION, "alea": alea, "preuve":
                        preuve(cle, "porte>claude", self.port, alea_claude, alea) if cle else None})
        if cle:
            reponse = json.loads(await asyncio.wait_for(lecteur.readline(), 10))
            if not isinstance(reponse, dict) or not preuve_valide(
                    cle, reponse.get("preuve"), "claude>porte", self.port, alea_claude, alea):
                await repondre({"ok": False, "erreur": "Ce Claude n'a pas le secret de l'appairage : refus."})
                return
            # Un pont plus récent (et qui a le secret) demande la porte : on la
            # lui laisse, sinon les vieux processus gardent Firefox pour eux
            if reponse.get("ceder") is True and plus_recente(bonjour.get("version"), VERSION):
                await repondre({"ok": False, "cede": True})
                self.ceder()
                return

        # 2. Firefox est-il là ? (on lui laisse le temps de frapper à la porte)
        attendre = bonjour.get("attendre")
        if isinstance(attendre, (int, float)) and attendre > 0:
            await self.attendre_firefox(min(float(attendre), DELAI_ATTENTE_FIREFOX))
        await repondre({"ok": True, "version": VERSION, "firefox": self.etat_firefox()})

        # 3. L'appairage, relayé tel quel entre ce Claude et l'extension
        async def appairage(message: dict) -> None:
            type_ = message.get("type")
            if type_ == "appairage1":
                if self.relais_actif() is not None:
                    raison = "en-cours"
                elif time.monotonic() < self.appairages_jusqua:
                    raison = "trop-tot"   # pas une rafale de fenêtres dans Firefox
                elif self.attente is None or self.attente.is_closing():
                    raison = "deja-appaire" if self.pret() else "absent"
                else:
                    self.appairages_jusqua = time.monotonic() + 20
                    self.relais = repondre
                    self.relais_jusqua = time.monotonic() + DELAI_APPAIRAGE + 30
                    ecrire_websocket(self.attente, filtrer_appairage(message))
                    return
                await repondre({"type": "appairage-impossible", "raison": raison})
            elif type_ in VERS_FIREFOX and self.relais is repondre:
                if self.attente is not None:
                    ecrire_websocket(self.attente, filtrer_appairage(message))
                if type_ in ("appairage-fini", "appairage-refus"):
                    self.relais = None
                if type_ == "appairage-fini":
                    self.appairages_jusqua = 0.0   # réussi : pas de pause

        try:
            if cle:
                await self.servir_demandes(lecteur, repondre, appairage)
            else:
                while True:
                    ligne = await lecteur.readline()
                    if not ligne:
                        break
                    message = json.loads(ligne)
                    if isinstance(message, dict) and "method" not in message:
                        await appairage(message)
                    elif isinstance(message, dict):
                        await repondre({"id": message.get("id"), "error": "Pas encore appairé."})
        finally:
            if self.relais is repondre:
                self.relais = None
                if self.attente is not None and not self.attente.is_closing():
                    ecrire_websocket(self.attente, {"type": "appairage-refus"})


def ouvrir_porte(port: int) -> bool:
    """Tient la porte sur ce port, dans un fil à part du « goupil.py mcp »
    courant. False si le port est déjà pris (par un autre Claude, en général)."""
    try:
        s = prise_ecoute(port)   # la boucle locale, jamais 0.0.0.0
    except OSError:
        return False

    async def principal() -> None:
        porte = Porte(port)
        serveur = await asyncio.start_server(porte.accueillir, sock=s, limit=TAILLE_MAX_VERS_FIREFOX * 2)
        porte.serveur = serveur
        async with serveur:
            try:
                await serveur.serve_forever()
            except asyncio.CancelledError:
                pass   # porte cédée à un pont plus récent

    threading.Thread(target=lambda: asyncio.run(principal()), daemon=True, name="goupil-porte").start()
    return True


# =============================================================================
#  Rôle « mcp » : lancé par Claude Code (MCP sur l'entrée/sortie standard,
#  un message JSON-RPC par ligne)
# =============================================================================
class FirefoxAbsent(ErreurPilote):
    """Personne n'écoute sur la prise : Firefox fermé, en pause, pas installé."""


def commande_diagnostic() -> str:
    """La commande de diagnostic à proposer. Elle finit dans la conversation
    avec Claude : jamais le nom du compte (chemin complet) dedans."""
    if WINDOWS:
        return 'py "$env:LOCALAPPDATA\\Goupil\\goupil.py" etat'   # PowerShell
    script = dossier_installation() / "goupil.py"
    return f"python3 {court(script)} etat" if script.exists() else "goupil etat"


def en_ligne(commande: list[str]) -> str:
    """Une commande à afficher (ou à recopier) dans le terminal du système."""
    return subprocess.list2cmdline(commande) if WINDOWS else " ".join(shlex.quote(m) for m in commande)


def hote_joignable() -> bool:
    """La prise du trajet direct répond-elle ? (Sans se présenter : aucune
    demande d'accord n'est déclenchée.)"""
    try:
        connecter_prise(chemin_prise(), 1).close()
        return True
    except (OSError, ErreurPilote):
        return False


def joindre_hote(delai: float) -> tuple[socket.socket, Any, dict]:
    """Ouvre la prise et se présente. Renvoie (prise, fichier, accueil)."""
    chemin = chemin_prise()
    # Avant tout envoi : le dossier de la prise doit être à toi et fermé aux
    # autres (sinon, en repli dans /tmp, un autre compte pourrait y avoir
    # posé une fausse prise)
    try:
        infos = None if WINDOWS else os.lstat(chemin.parent)
    except OSError:
        infos = None
    if infos is not None:
        prive = stat.S_ISDIR(infos.st_mode) and infos.st_uid == os.getuid()
        prive = prive and not infos.st_mode & 0o077
    if infos is not None and not prive:
        raise ErreurPilote(f"Refus par prudence : {chemin.parent} n'est pas un dossier privé à toi.")
    try:
        s = connecter_prise(chemin, delai)   # et l'autre bout est bien notre hôte
    except OSError:
        raise FirefoxAbsent(
            "Firefox n'est pas joignable : est-il ouvert ? L'extension Goupil est-elle "
            f"installée et pas en pause (badge II) ? Diagnostic : {commande_diagnostic()}"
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
    return s, fichier, accueil


def demander_a_firefox(methode: str, params: dict) -> Any:
    """Trajet direct (hôte lancé par Firefox) d'abord, boucle locale sinon."""
    try:
        s, fichier, _ = joindre_hote(DELAI_ACTION + DELAI_AUTORISATION + 5)
    except FirefoxAbsent:
        s, fichier, accueil = joindre_porte(DELAI_ATTENTE_FIREFOX)
        if accueil.get("firefox") == "non-appaire" and accueil.get("reconnu"):
            # Juste après un appairage, Firefox se rebranche (reconnu cette
            # fois) : on lui laisse un instant avant d'en conclure qu'il a
            # oublié le secret
            s.close()
            time.sleep(2)
            s, fichier, accueil = joindre_porte(DELAI_ATTENTE_FIREFOX)
        if accueil.get("firefox") == "non-appaire":
            code = lancer_appairage(s, fichier)
            raise ErreurPilote(
                "🔐 Premier branchement de Goupil par la boucle locale (Firefox en Flatpak ou en "
                "Snap). Firefox ouvre une fenêtre « Goupil » qui demande un code. Donne à "
                f"l'utilisateur ce code, à taper dans cette fenêtre : {code}. Firefox lui demandera "
                "aussi d'accepter la lecture des pages (sans elle, Goupil ne peut rien faire). Dis-lui de "
                "vérifier que c'est bien une fenêtre de FIREFOX (bandeau orange « Firefox · "
                "Goupil », adresse moz-extension://…/appairer.html en haut) : une fenêtre "
                "qui ne vient pas de Firefox est un piège, il doit la fermer sans rien taper. "
                "Firefox lui affichera alors un second code : demande-le-lui, puis appelle "
                "l'outil goupil_appairer avec ce code (ne l'invente jamais). Si aucune "
                "fenêtre n'apparaît dans Firefox, ou si elle refuse le code, abandonne : un "
                "autre programme s'interpose.")
        if accueil.get("firefox") != "pret" or not accueil.get("reconnu"):
            s.close()
            raise FirefoxAbsent(
                "Firefox n'est pas joignable : est-il ouvert ? L'extension Goupil est-elle installée "
                "et pas en pause (badge II) ? (Ni par le trajet direct, ni par la boucle locale "
                f"127.0.0.1:{PORTS_BOUCLE[0]}.) Diagnostic : {commande_diagnostic()}")
    s.settimeout(DELAI_ACTION + 5)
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


# ---------------------------------------------------------------------------
#  Boucle locale, côté Claude : trouver la porte (ou l'ouvrir), se présenter,
#  et mener l'appairage la première fois
# ---------------------------------------------------------------------------
def envoyer_ligne(fichier: Any, message: dict) -> None:
    fichier.write(json.dumps(message).encode() + b"\n")
    fichier.flush()


def lire_ligne(fichier: Any) -> dict:
    try:
        message = json.loads(fichier.readline() or b"{}")
    except ValueError:
        return {}
    return message if isinstance(message, dict) else {}


def se_presenter(s: socket.socket, port: int, attendre: float,
                 demander_cession: bool = True) -> Optional[tuple[socket.socket, Any, dict]]:
    """Défi-réponse avec la porte. None si ce n'est pas une porte Goupil, ou
    si elle n'a pas NOTRE secret (programme qui squatte le port, relais).
    « reconnu » est calculé ici, jamais cru sur parole."""
    cle = lire_cle_boucle()
    fichier = s.makefile("rwb")
    alea = secrets.token_hex(16)
    try:
        s.settimeout(3)
        envoyer_ligne(fichier, {"type": "bonjour", "alea": alea, "attendre": attendre, "version": VERSION})
        defi = lire_ligne(fichier)
        if defi.get("type") != "defi" or "goupil" not in defi:
            raise ValueError("pas une porte Goupil")
        alea_porte = str(defi.get("alea"))
        if cle:
            # Déjà appairé : la porte DOIT prouver le secret, sur ce port précis
            if not preuve_valide(cle, defi.get("preuve"), "porte>claude", str(port), alea, alea_porte):
                raise ValueError("pas notre secret")
            # Porte tenue par un pont plus ancien : on lui demande de céder
            ceder = demander_cession and plus_recente(VERSION, defi.get("goupil"))
            envoyer_ligne(fichier, {"preuve": preuve(cle, "claude>porte", str(port), alea, alea_porte),
                                    "ceder": ceder})
        elif defi.get("preuve") is not None:
            raise ValueError("porte d'un autre appairage")
        s.settimeout(attendre + 5)
        accueil = lire_ligne(fichier)
        if accueil.get("cede") is True:
            s.close()
            return CEDEE
        if not accueil.get("ok"):
            raise ValueError("refus")
        accueil["reconnu"] = bool(cle)
        return s, fichier, accueil
    except (OSError, ValueError):
        s.close()
        return None


CEDEE: Any = "cédée"   # se_presenter : la vieille porte vient de nous laisser le port
_porte_verrou = threading.Lock()
_porte_ouverte = [False]   # ce processus tient-il déjà une porte ? (jamais deux)


def joindre_porte(attendre: float, cessions: int = 2) -> tuple[socket.socket, Any, dict]:
    """La première porte Goupil qui répond, dans l'ordre des ports ; s'il n'y
    en a aucune, on l'ouvre nous-mêmes sur le premier port libre."""
    for essai in range(2):
        libres = []
        for port in PORTS_BOUCLE:
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=3)
            except ConnectionRefusedError:
                libres.append(port)
                continue
            except OSError:
                continue
            trouve = se_presenter(s, port, attendre, demander_cession=cessions > 0)
            if trouve is CEDEE:
                # Le vieux pont lâche le port : on le reprend aussitôt
                for _ in range(20):
                    with _porte_verrou:
                        if not _porte_ouverte[0] and ouvrir_porte(port):
                            _porte_ouverte[0] = True
                    if _porte_ouverte[0]:
                        break
                    time.sleep(0.1)
                return joindre_porte(attendre, cessions - 1)   # borné : pas de ping-pong sans fin
            if trouve is not None:
                return trouve
        if essai == 0:
            with _porte_verrou:   # deux actions lancées ensemble n'ouvrent qu'une porte
                if not _porte_ouverte[0]:
                    _porte_ouverte[0] = any(ouvrir_porte(p) for p in libres)
            if not _porte_ouverte[0]:
                break
    raise FirefoxAbsent(
        "Firefox n'est pas joignable, et la boucle locale non plus (ports "
        f"{PORTS_BOUCLE[0]}–{PORTS_BOUCLE[-1]} pris par d'autres programmes ?). "
        f"Diagnostic : {commande_diagnostic()}")


def preparer_porte() -> None:
    """Au démarrage de « goupil.py mcp » : si le trajet direct ne répond pas
    (Firefox en Flatpak/Snap, ou pas encore ouvert), on ouvre la porte tout
    de suite. L'extension a ainsi le temps de s'y brancher avant la première
    action de Claude."""
    if hote_joignable():
        return
    try:
        s, _, _ = joindre_porte(0)
        s.close()
    except ErreurPilote:
        pass


class Appairage:
    """L'appairage en cours dans ce processus (un seul à la fois)."""

    def __init__(self, s: socket.socket, fichier: Any, code_claude: str, code_firefox: str,
                 secret: bytes) -> None:
        self.s, self.fichier = s, fichier
        self.code_claude, self.code_firefox, self.secret = code_claude, code_firefox, secret
        self.confirme = False            # Firefox a reçu le bon code de Claude
        self.essais = ESSAIS_CODE        # fautes de frappe permises sur le code de Firefox
        self.fin = time.monotonic() + DELAI_APPAIRAGE
        self.termine = False


_appairage_verrou = threading.Lock()
_appairage: list = [None]
RAISONS_APPAIRAGE = {
    "en-cours": "un autre appairage est déjà en cours, réessaie dans quelques minutes.",
    "trop-tot": "un appairage vient d'être tenté, réessaie dans 20 secondes.",
    "deja-appaire": "Firefox est déjà appairé avec un autre secret (relance Claude).",
    "absent": "Firefox n'est pas joignable.",
}


def terminer_appairage(a: Appairage, message: Optional[dict] = None) -> None:
    """(Sous _appairage_verrou.) Prévient Firefox si besoin et ferme la liaison."""
    if a.termine:
        return
    a.termine = True
    try:
        if message:
            envoyer_ligne(a.fichier, message)
        a.s.shutdown(socket.SHUT_RDWR)   # débloque le fil qui écoute Firefox
    except OSError:
        pass
    a.s.close()
    if _appairage[0] is a:
        _appairage[0] = None


def appairage_en_cours() -> Optional[Appairage]:
    """(Sous _appairage_verrou.)"""
    a = _appairage[0]
    if a is not None and not a.termine and time.monotonic() > a.fin:
        terminer_appairage(a, {"type": "appairage-refus"})
    a = _appairage[0]
    return a if a is not None and not a.termine else None


def lancer_appairage(s: socket.socket, fichier: Any) -> str:
    """Étapes 1 à 3 de l'appairage, puis écoute Firefox dans un fil à part.
    Renvoie le code de Claude (à taper dans Firefox).

    1. Claude → Firefox : engagement = SHA-256(clé publique + aléa), sans les
       dévoiler : Claude ne peut plus changer de clé après avoir vu celle de
       Firefox (sinon un intermédiaire pourrait chercher des codes identiques) ;
    2. Firefox → Claude : sa clé publique et son aléa ;
    3. Claude → Firefox : sa clé et son aléa (Firefox vérifie l'engagement) ;
    4. Firefox → Claude, une fois le code de Claude bien tapé : preuve qu'il a
       le même secret. Firefox affiche alors son propre code ;
    5. l'utilisateur donne ce code à Claude (outil goupil_appairer) : Claude
       enregistre le secret et répond « appairage-fini » ; Firefox l'enregistre
       à son tour.
    """
    with _appairage_verrou:
        a = appairage_en_cours()
        if a is not None:
            s.close()
            return a.code_claude
        try:
            s.settimeout(15)
            prive = secrets.token_bytes(32)
            publique = x25519(prive, BASE_X25519)
            alea = secrets.token_bytes(16)
            envoyer_ligne(fichier, {"type": "appairage1",
                                    "engagement": hashlib.sha256(publique + alea).hexdigest()})
            reponse = lire_ligne(fichier)
            if reponse.get("type") == "appairage-impossible":
                # Jamais le texte de la porte (pas encore authentifiée) : un
                # message à nous, choisi d'après un mot-clé connu
                raise ErreurPilote("Appairage impossible : " + RAISONS_APPAIRAGE.get(
                    reponse.get("raison"), "la porte a refusé."))
            if reponse.get("type") == "appairage-refus":
                raise ErreurPilote("Firefox refuse un nouvel appairage pour l'instant (un appairage vient "
                                   "d'être abandonné) : réessaie dans une minute.")
            if reponse.get("type") != "appairage2":
                raise ErreurPilote("Firefox n'a pas répondu à la demande d'appairage.")
            cle_firefox = bytes.fromhex(str(reponse.get("cle")))
            alea_firefox = bytes.fromhex(str(reponse.get("alea")))
            if len(cle_firefox) != 32 or len(alea_firefox) != 16:
                raise ErreurPilote("Réponse d'appairage invalide.")
            code_claude, code_firefox, secret = codes_et_cle(
                x25519(prive, cle_firefox), publique, cle_firefox, alea, alea_firefox)
            envoyer_ligne(fichier, {"type": "appairage3", "cle": publique.hex(), "alea": alea.hex()})
        except (OSError, ValueError) as e:
            s.close()
            raise ErreurPilote(f"Appairage interrompu : {e}")
        except ErreurPilote:
            s.close()
            raise
        a = Appairage(s, fichier, code_claude, code_firefox, secret)
        _appairage[0] = a
    trace = (publique + cle_firefox + alea + alea_firefox).hex()

    def ecouter_firefox() -> None:
        # « appairage4 » : le code de Claude a été bien tapé. Tout le reste
        # (refus, fenêtre fermée, message invalide) arrête l'appairage.
        try:
            s.settimeout(DELAI_APPAIRAGE + 10)
            while True:
                m = lire_ligne(fichier)
                with _appairage_verrou:
                    if a.termine:
                        return
                    if (m.get("type") == "appairage4" and not a.confirme
                            and preuve_valide(secret, m.get("preuve"), "confirme", trace)):
                        a.confirme = True
                        continue
                    terminer_appairage(a)
                    return
        except (OSError, ValueError):
            with _appairage_verrou:
                terminer_appairage(a)

    threading.Thread(target=ecouter_firefox, daemon=True, name="goupil-appairage").start()
    return code_claude


def appairer(code: Any) -> str:
    """Outil goupil_appairer : le code affiché par Firefox, donné par
    l'utilisateur. Le secret n'est enregistré qu'ici."""
    with _appairage_verrou:
        a = appairage_en_cours()
        if a is None:
            raise ErreurPilote("Aucun appairage en cours (ou délai dépassé) : relance une action "
                               "dans Firefox pour en démarrer un.")
        if not a.confirme:
            raise ErreurPilote(
                f"Firefox n'a pas encore reçu le bon code. L'utilisateur doit d'abord taper {a.code_claude} "
                "dans la fenêtre « Goupil » de Firefox ; Firefox lui affichera alors un second code.")
        if not meme_code(a.code_firefox, code):
            a.essais -= 1
            if a.essais <= 0:
                terminer_appairage(a, {"type": "appairage-refus"})
                raise ErreurPilote("Code faux trop de fois : appairage annulé par prudence. "
                                   "Relance une action dans Firefox pour recommencer.")
            raise ErreurPilote(f"Ce n'est pas le code affiché par Firefox. Encore {a.essais} essai(s).")
        ecrire_cle_boucle(a.secret)
        terminer_appairage(a, {"type": "appairage-fini"})
    return ("✅ Goupil est appairé : ce Claude et ce Firefox se reconnaissent désormais "
            "(Firefox ferme sa fenêtre). Relance l'action.")


OUTIL_APPAIRER = {
    "name": "goupil_appairer",
    "description": ("Finish pairing Goupil with Firefox over the local loopback, only when a Firefox "
                    "action asked for it. Pass the 6-digit code that Firefox shows to the user, exactly "
                    "as the user gives it to you. Never guess or invent it."),
    "inputSchema": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
}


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
    # Le protocole est en UTF-8, un message par ligne terminée par \n, quel
    # que soit le système (Windows : cp1252 et \r\n sinon)
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    verrou = threading.Lock()

    def repondre(message: dict) -> None:
        with verrou:
            sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def outil(ident: Any, params: dict) -> None:
        nom = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if nom == OUTIL_APPAIRER["name"]:   # traité ici, jamais envoyé à Firefox
                reponse = {"content": en_contenu(appairer(arguments.get("code", ""))), "isError": False}
            elif nom not in NOMS_OUTILS:
                raise ErreurPilote(f"Outil inconnu : {nom}")
            else:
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
    # Firefox en Flatpak/Snap : la porte est ouverte dès maintenant, pas à la
    # première action (l'extension a le temps de s'y brancher)
    threading.Thread(target=preparer_porte, daemon=True, name="goupil-preparer").start()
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
            succes(ident, {"tools": OUTILS + [OUTIL_APPAIRER], **CACHE_OUTILS})
        elif methode == "tools/call":
            if params.get("name") not in NOMS_OUTILS | {OUTIL_APPAIRER["name"]}:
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
def version_de(chemin: Path) -> tuple:
    """« 2.1.335 » → (2, 1, 335), pour trier les CLI embarquées par version."""
    morceaux = []
    for m in chemin.name.split("."):
        morceaux.append(int(m) if m.isdigit() else -1)
    return tuple(morceaux)


def trouver_claude() -> Optional[str]:
    """La commande « claude » de Claude Code : celle du système d'abord, sinon
    celle qu'embarque Claude Desktop installé (onglet Code), la plus récente. Elle
    écrit dans ~/.claude.json, que lisent la CLI ET l'onglet Code."""
    exe = ".exe" if WINDOWS else ""
    candidats = [shutil.which("claude"),
                 str(Path.home() / ".local" / "bin" / f"claude{exe}"),
                 str(Path.home() / ".claude" / "local" / f"claude{exe}")]
    for c in candidats:
        if c and os.path.isabs(c) and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    # La CLI embarquée par Claude Desktop installé SUR LE SYSTÈME seulement :
    # jamais un programme rangé sous ~/.var/app, qu'un bac à sable peut écrire
    embarquees = []
    for base in dossiers_claude_desktop(flatpak=False):
        for c in (base / "claude-code").glob("*/*/claude.exe" if WINDOWS else "*/*/claude"):
            if os.access(c, os.X_OK):
                embarquees.append((version_de(c.parent.parent), str(c)))
    return max(embarquees)[1] if embarquees else None


def claude_cmd(claude: str, *arguments: str) -> subprocess.CompletedProcess:
    """Lance une commande « claude mcp … » (jamais plus de 60 s)."""
    try:
        return subprocess.run([claude, "mcp", *arguments], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess([claude], 1, "", str(e))


def entree_claude(claude: str) -> Optional[bool]:
    """L'entrée « firefox » de Claude Code : None si absente, True si c'est
    celle de Goupil, False si c'est un AUTRE programme (on n'y touche pas)."""
    r = claude_cmd(claude, "get", NOM_MCP)
    if r.returncode != 0:
        return None
    # Même règle que est_goupil, sur la commande et les arguments affichés
    commande = re.search(r"^\s*Command:\s*(.+?)\s*$", r.stdout, re.MULTILINE)
    arguments = re.search(r"^\s*Args:\s*(.*?)\s*$", r.stdout, re.MULTILINE)
    ligne = arguments.group(1) if arguments else ""
    # Les arguments sont affichés séparés par des espaces : un chemin à espace
    # (ancienne forme « python3 …/goupil/goupil.py mcp ») se lit sur la ligne entière
    premier = re.search(r"^(.*[/\\][Gg]oupil[/\\]goupil\.py)(\s|$)", ligne)
    return est_goupil({"command": commande.group(1) if commande else "",
                       "args": [premier.group(1)] if premier else ligne.split()})


# Claude Desktop en Flatpak : SEULEMENT ces identifiants. Toute appli Flatpak,
# même sans aucun droit, peut écrire dans son propre ~/.var/app/<id>/config :
# un joker laisserait n'importe laquelle se faire passer pour Claude Desktop.
IDS_CLAUDE_DESKTOP_FLATPAK = ("io.github.Skollforge.ClaudeDesktop", "com.anthropic.Claude")


def sans_lien(chemin: Path, depuis: Path) -> bool:
    """Aucun élément de « chemin », à partir de « depuis », n'est un lien
    symbolique (sinon une appli enfermée pourrait nous renvoyer ailleurs)."""
    courant = depuis
    for morceau in chemin.relative_to(depuis).parts:
        courant = courant / morceau
        try:
            if stat.S_ISLNK(os.lstat(courant).st_mode):
                return False
        except OSError:
            return False
    return True


def claude_desktop_installe() -> bool:
    """Claude Desktop est-il installé hors Flatpak (paquet, AppImage
    intégrée) ? Son programme dans le PATH, ou son raccourci de menu. Sans
    ça, ~/.config/Claude n'est que le reste d'une ancienne installation
    (passée au Flatpak, par exemple) : on n'y touche pas."""
    if WINDOWS:
        return True   # sous Windows, ses dossiers ne servent qu'à lui (voir dossiers_claude_desktop)
    if shutil.which("claude-desktop"):
        return True
    dossiers = [dossier_xdg("XDG_DATA_HOME", ".local/share")]
    dossiers += [Path(d) for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    for d in dossiers:
        if "flatpak" in d.parts:   # raccourcis exportés par les Flatpak : comptés à part
            continue
        try:
            raccourcis = list((d / "applications").glob("*.desktop"))
        except OSError:
            continue
        for r in raccourcis:
            if "claude" in r.stem.lower() and r.stem not in IDS_CLAUDE_DESKTOP_FLATPAK and raccourci_claude_desktop(r):
                return True
    return False


def raccourci_claude_desktop(raccourci: Path) -> bool:
    """Un raccourci de menu est-il celui de Claude Desktop ? Son nom de
    fichier (claude-desktop.desktop) ou, pour une AppImage intégrée
    (appimagekit_<hash>-Claude.desktop), sa ligne Name=. Rien n'est exécuté."""
    nom = raccourci.stem.lower().replace("_", "-")
    if "claude-desktop" in nom or nom == "claude":
        return True
    try:
        with open(raccourci, encoding="utf-8", errors="replace") as f:
            lignes = f.read(65536).splitlines()
    except OSError:
        return False
    return any(ligne.strip().lower() in ("name=claude", "name=claude desktop") for ligne in lignes)


def dossiers_claude_desktop(flatpak: bool = True) -> list[Path]:
    """Les dossiers de Claude Desktop : appli installée (~/.config/Claude) et,
    si « flatpak », les applis Flatpak connues. Seulement ceux où Claude
    Desktop a déjà tourné (config.json présent) et, hors Flatpak, seulement
    si l'appli est encore installée."""
    bases = []
    if WINDOWS:
        bases += dossiers_claude_desktop_windows()
    elif claude_desktop_installe():
        bases += [dossier_xdg("XDG_CONFIG_HOME", ".config") / "Claude", Path.home() / ".config" / "Claude"]
    if flatpak:
        app = Path.home() / ".var" / "app"
        bases += [app / i / "config" / "Claude" for i in IDS_CLAUDE_DESKTOP_FLATPAK
                  if sans_lien(app / i / "config" / "Claude", Path.home())]
    vus, trouves = set(), []
    for b in bases:
        try:
            infos = b.stat()
        except OSError:
            continue
        a_tourne = (b / "config.json").is_file() or (WINDOWS and (b / "claude_desktop_config.json").is_file())
        if (infos.st_dev, infos.st_ino) in vus or not a_tourne:
            continue
        vus.add((infos.st_dev, infos.st_ino))
        trouves.append(b)
    return trouves


def dossiers_claude_desktop_windows() -> list[Path]:
    """Claude Desktop sous Windows range sa config selon sa version :
    installeur classique (%APPDATA%\\Claude), paquet du Store (dossier
    virtualisé sous Packages), ou Claude-Data (versions récentes). On les
    prend tous : seuls ceux où Claude Desktop a déjà tourné seront gardés."""
    bases = []
    appdata, local = os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")
    if appdata and os.path.isabs(appdata):
        bases.append(Path(appdata) / "Claude")
    if local and os.path.isabs(local):
        # Seulement les paquets signés par Anthropic (famille = nom + éditeur) :
        # un autre paquet nommé « Claude_… » n'est pas le nôtre
        familles = {f.casefold() for f in FAMILLES_CLAUDE}   # Windows : casse indifférente
        for parent, suite in (("Packages", ("LocalCache", "Roaming", "Claude")), ("Claude-Data", ())):
            try:
                dossiers = sorted((Path(local) / parent).iterdir())
            except OSError:
                continue
            bases += [d.joinpath(*suite) for d in dossiers if d.name.casefold() in familles]
    # Jamais à travers un lien ou une jonction sous AppData : on écrirait
    # ailleurs (au-dessus, un profil déplacé par jonction reste accepté)
    racines = [Path(r) for r in (appdata, local) if r and os.path.isabs(r)]
    return [b for b in bases
            if not any(est_lien(d) for d in (b, *b.parents) if any(r in d.parents for r in racines))]


# Familles des paquets Windows (Store, MSIX) de Claude Desktop
FAMILLES_CLAUDE = ("Claude_pzs8sxrjxfjjc", "AnthropicPBC.Claude_fnn82j28hfe8t")


def est_lien(chemin: Path) -> bool:
    """Lien symbolique, jonction ou autre point d'analyse Windows."""
    try:
        infos = os.lstat(chemin)
    except OSError:
        return False
    return stat.S_ISLNK(infos.st_mode) or bool(getattr(infos, "st_file_attributes", 0) & 0x400)


def configs_mcp() -> list[tuple[str, Path]]:
    """Les fichiers de configuration MCP à tenir à jour : (nom affiché, chemin)."""
    def nom(b: Path) -> str:
        if ".var" in b.parts:
            return b.parent.parent.name
        if WINDOWS and "Packages" in b.parts:
            return "Store"
        if WINDOWS and "Claude-Data" in b.parts:
            return "Claude-Data"
        return "appli"
    configs = [(f"Claude Desktop ({nom(b)})", b / "claude_desktop_config.json") for b in dossiers_claude_desktop()]
    return configs


def est_goupil(entree: Any) -> bool:
    """L'entrée MCP est-elle celle de Goupil ? Reconnue à sa commande exacte
    (lanceur goupil-mcp, ancien « python goupil.py mcp », commande « goupil »
    du paquet NixOS), jamais à un simple mot : une autre entrée « firefox »
    qui contiendrait « goupil » ne doit pas être écrasée."""
    if not isinstance(entree, dict):
        return False
    commande = str(entree.get("command", ""))
    arguments = entree.get("args") or []
    premier = str(arguments[0]) if isinstance(arguments, list) and arguments else ""
    if WINDOWS:   # chemins Windows : « \\ » et casse indifférente
        commande, premier = commande.replace("\\", "/").lower(), premier.replace("\\", "/").lower()
    return (commande.endswith("/goupil/goupil-mcp") or commande == "goupil" or commande.endswith("/bin/goupil")
            or premier.endswith("/goupil/goupil.py"))


TAILLE_MAX_CONFIG = 2**26   # 64 Mo : une config Claude n'en fait que quelques centaines de Ko


def ouvrir_dossier(dossier: Path) -> int:
    """Ouvre le dossier d'une config SANS suivre aucun lien, depuis le dossier
    personnel, chaque étape devant être à nous. Toute la suite (lecture,
    écriture, renommage) passe par ce descripteur : une appli enfermée qui
    remplacerait un dossier par un lien entre deux étapes ne peut plus nous
    faire lire ici et écrire ailleurs. Lève OSError en cas de doute."""
    maison = Path.home()
    applis = maison / ".var" / "app"
    if applis not in dossier.parents:
        # Hors des dossiers d'applis Flatpak (~/.config, ~, système) : personne
        # d'autre n'y écrit ; un ~/.config en lien (stow, autre disque) est permis.
        fd = os.open(dossier, os.O_RDONLY | os.O_DIRECTORY)
        if maison in dossier.parents and os.fstat(fd).st_uid != os.getuid():
            os.close(fd)
            raise PermissionError(f"{dossier} n'est pas à toi")
        return fd
    fd = os.open(maison, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for morceau in dossier.relative_to(maison).parts:
            suivant = os.open(morceau, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = suivant
            if os.fstat(fd).st_uid != os.getuid():
                raise PermissionError(f"{dossier} : un dossier n'est pas à toi")
        return fd
    except BaseException:
        os.close(fd)
        raise


def lire_config(dossier_fd: int, nom: str) -> tuple[Optional[dict], int]:
    """Une config JSON et ses droits : ({}, 0600) si le fichier n'existe pas,
    (None, 0) s'il est illisible, trop gros, n'est pas un fichier ordinaire à
    nous, ou est un lien (on n'y touche alors pas : un lien posé par une appli
    enfermée nous ferait recopier un secret chez elle). O_NONBLOCK : un tube
    nommé posé à la place ne nous bloque pas."""
    try:
        fd = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dossier_fd)
    except FileNotFoundError:
        return {}, 0o600
    except OSError:
        return None, 0
    with os.fdopen(fd, "rb") as f:
        infos = os.fstat(f.fileno())
        if not stat.S_ISREG(infos.st_mode) or infos.st_uid != os.getuid() or infos.st_size > TAILLE_MAX_CONFIG:
            return None, 0
        try:
            donnees = json.loads(f.read(TAILLE_MAX_CONFIG + 1).decode("utf-8"))
        except (OSError, ValueError):
            return None, 0
    if not isinstance(donnees, dict) or not isinstance(donnees.get("mcpServers", {}), dict):
        return None, 0
    return donnees, stat.S_IMODE(infos.st_mode)


def ecrire_config(dossier_fd: int, nom: str, donnees: dict, mode: int) -> None:
    """Réécrit une config d'un coup (fichier provisoire puis renommage, dans
    le même dossier ouvert), en gardant ses droits. Pas de copie de
    l'ancienne : elle garderait pour toujours les jetons des autres serveurs.
    En cas d'échec, le fichier provisoire (qui les contient) est effacé."""
    provisoire = nom + ".goupil.tmp"
    try:
        os.unlink(provisoire, dir_fd=dossier_fd)
    except FileNotFoundError:
        pass
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=dossier_fd)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(donnees, indent=2, ensure_ascii=False) + "\n")
            os.fchmod(f.fileno(), mode)
        os.replace(provisoire, nom, src_dir_fd=dossier_fd, dst_dir_fd=dossier_fd)
    except BaseException:
        try:
            os.unlink(provisoire, dir_fd=dossier_fd)
        except OSError:
            pass
        raise


def lire_config_windows(chemin: Path) -> Optional[dict]:
    """Windows : pas de bac à sable qui écrirait dans nos dossiers ni de
    descripteurs de dossier ; on refuse seulement ce qui n'est pas un fichier
    ordinaire (lien, jonction), trop gros ou illisible. {} s'il est absent."""
    try:
        if os.path.islink(chemin) or (chemin.exists() and not chemin.is_file()):
            return None
        if chemin.stat().st_size > TAILLE_MAX_CONFIG:
            return None
        donnees = json.loads(chemin.read_bytes().decode("utf-8-sig"))   # un BOM laissé par un éditeur passe
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    if not isinstance(donnees, dict) or not isinstance(donnees.get("mcpServers", {}), dict):
        return None
    return donnees


def ecrire_config_windows(chemin: Path, donnees: dict) -> None:
    """Réécrit d'un coup (ecrire_fichier : provisoire puis remplacement)."""
    ecrire_fichier(chemin, json.dumps(donnees, indent=2, ensure_ascii=False) + "\n", 0o600)


def lire_json(chemin: Path) -> Optional[dict]:
    if WINDOWS:
        return lire_config_windows(chemin)
    try:
        fd = ouvrir_dossier(chemin.parent)
    except OSError:
        return None
    try:
        return lire_config(fd, chemin.name)[0]
    finally:
        os.close(fd)


def enregistrer_json(chemin: Path, commande: list[str], avec_type: bool) -> str:
    """Pose l'entrée « firefox » dans une config MCP. Renvoie « ajoute »,
    « deja », « autre » (un AUTRE programme : on n'y touche pas) ou
    « illisible »."""
    if WINDOWS:
        try:
            donnees = lire_config_windows(chemin)
            if donnees is None:
                return "illisible"
            resultat = poser_entree(donnees, commande, avec_type)
            if resultat == "ajoute":
                ecrire_config_windows(chemin, donnees)
            return resultat
        except (OSError, ValueError):
            return "illisible"
    try:
        dossier_fd = ouvrir_dossier(chemin.parent)
    except OSError:
        return "illisible"
    try:
        donnees, mode = lire_config(dossier_fd, chemin.name)
        if donnees is None:
            return "illisible"
        resultat = poser_entree(donnees, commande, avec_type)
        if resultat == "ajoute":
            ecrire_config(dossier_fd, chemin.name, donnees, mode)
        return resultat
    except (OSError, ValueError):   # ValueError : caractère invalide impossible à réécrire
        return "illisible"
    finally:
        os.close(dossier_fd)


def poser_entree(donnees: dict, commande: list[str], avec_type: bool) -> str:
    """Pose l'entrée dans la config lue (en mémoire) : « ajoute » (à
    réécrire), « deja » ou « autre »."""
    serveurs = donnees.setdefault("mcpServers", {})
    voulue = {"type": "stdio"} if avec_type else {}
    voulue.update({"command": commande[0], "args": commande[1:]})
    actuelle = serveurs.get(NOM_MCP)
    if actuelle is not None and not est_goupil(actuelle):
        return "autre"
    if actuelle == voulue:
        return "deja"
    serveurs[NOM_MCP] = voulue
    return "ajoute"


def retirer_json(chemin: Path) -> bool:
    if WINDOWS:
        try:
            donnees = lire_config_windows(chemin)
            if not donnees or not est_goupil(donnees.get("mcpServers", {}).get(NOM_MCP, "")):
                return False
            del donnees["mcpServers"][NOM_MCP]
            ecrire_config_windows(chemin, donnees)
            return True
        except (OSError, ValueError):
            return False
    try:
        dossier_fd = ouvrir_dossier(chemin.parent)
    except OSError:
        return False
    try:
        donnees, mode = lire_config(dossier_fd, chemin.name)
        if not donnees or not est_goupil(donnees.get("mcpServers", {}).get(NOM_MCP, "")):
            return False
        del donnees["mcpServers"][NOM_MCP]
        ecrire_config(dossier_fd, chemin.name, donnees, mode)
        return True
    except (OSError, ValueError):
        return False
    finally:
        os.close(dossier_fd)


def interpreteur() -> str:
    """Le Python du système, en chemin absolu : le pont installé ne doit pas
    dépendre d'un environnement passager (venv, pipx, uv, nix-shell).
    Windows : celui qui tourne (python.exe, jamais pythonw.exe, qui n'a pas
    d'entrée ni de sortie standard)."""
    if WINDOWS:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
            exe = exe.parent / "python.exe"
        return str(exe)
    for chemin in ("/usr/bin/python3", "/run/current-system/sw/bin/python3"):
        if os.access(chemin, os.X_OK):
            return chemin
    trouve = shutil.which("python3")
    if trouve and os.path.isabs(trouve):
        return trouve
    return sys.executable


def python_du_store(python: str) -> bool:
    """Windows : le Python du Microsoft Store écrit dans une copie privée du
    registre et d'AppData : Firefox ne verrait jamais la déclaration."""
    return "windowsapps" in python.replace("/", "\\").lower().split("\\")


def chemin_pour_bat(chemin: str) -> str:
    """Un chemin à écrire dans un .bat. cmd.exe lit le .bat dans la page de
    code OEM : un accent (C:\\Users\\Zoé) y serait cassé. Le début du chemin
    est donc remplacé par %LOCALAPPDATA%, %APPDATA% ou %USERPROFILE%, que
    cmd.exe développe lui-même ; ce qui reste doit être en ASCII."""
    texte = chemin.replace("%", "%%")
    for variable in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        valeur = (os.environ.get(variable) or "").rstrip("\\")
        if valeur and texte.lower().startswith(valeur.replace("%", "%%").lower() + "\\"):
            texte = f"%{variable}%" + texte[len(valeur.replace("%", "%%")):]
            break
    if not texte.isascii():
        raise ValueError(chemin)
    return texte


def lanceur_hote_windows(python: str) -> str:
    """Le lanceur que Firefox exécute (le manifeste n'accepte pas
    d'arguments) : ASCII seul, fins de ligne Windows."""
    return ("@echo off\r\n"
            "rem Goupil : pont lance par Firefox (native messaging)\r\n"
            f'"{chemin_pour_bat(python)}" "%~dp0goupil.py" hote\r\n')


def python_du_lanceur(lanceur: Path) -> Optional[Path]:
    """Windows : le Python inscrit dans goupil-hote.bat (None si illisible)."""
    try:
        trouve = re.search(r'^"([^"]+)" "%~dp0goupil\.py" hote', lanceur.read_text(encoding="ascii"), re.MULTILINE)
    except (OSError, UnicodeDecodeError):
        return None
    if not trouve:
        return None
    # Seulement ce que chemin_pour_bat écrit : %LOCALAPPDATA%, %APPDATA%,
    # %USERPROFILE% en tête, et « %% » pour un « % » du chemin
    texte = trouve.group(1)
    for variable in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        if texte.startswith(f"%{variable}%") and os.environ.get(variable):
            texte = os.environ[variable].rstrip("\\").replace("%", "%%") + texte[len(variable) + 2:]
            break
    return Path(texte.replace("%%", "%"))


def dans_paquet_windows() -> bool:
    """Lancé depuis une appli en paquet MSIX (Claude Desktop du Store…) :
    ses écritures dans AppData et HKCU peuvent finir dans une copie privée,
    que Firefox ne verrait jamais."""
    import ctypes
    longueur = ctypes.c_uint32(0)
    try:
        code = ctypes.WinDLL("kernel32").GetCurrentPackageFullName(ctypes.byref(longueur), None)
    except (OSError, AttributeError):
        return False
    return code != 15700   # APPMODEL_ERROR_NO_PACKAGE : processus ordinaire


def en_administrateur_windows() -> bool:
    import ctypes
    try:
        return bool(ctypes.WinDLL("shell32").IsUserAnAdmin())
    except (OSError, AttributeError):
        return False


def dans_flatpak() -> bool:
    return os.path.exists("/.flatpak-info")


def systeme_joignable() -> bool:
    """Dans un bac à sable Flatpak : a-t-on le droit de lancer un programme
    sur le système (flatpak-spawn --host) ?"""
    if not shutil.which("flatpak-spawn"):
        return False
    try:
        return subprocess.run(["flatpak-spawn", "--host", "true"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def ecrire_fichier(chemin: Path, contenu: Any, mode: int) -> None:
    """Écrit (texte en UTF-8, ou octets tels quels) de façon atomique, sans
    jamais suivre un lien symbolique posé à la place du fichier provisoire.
    Les fins de ligne sont écrites telles quelles (pas de \r\n ajouté)."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(chemin.name + ".tmp")
    try:
        os.unlink(provisoire)
    except FileNotFoundError:
        pass
    drapeaux = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(provisoire, drapeaux, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu if isinstance(contenu, bytes) else contenu.encode("utf-8"))
            if not WINDOWS:
                os.fchmod(f.fileno(), mode)   # au cas où l'umask aurait rogné les droits
        os.replace(provisoire, chemin)
    except BaseException:
        provisoire.unlink(missing_ok=True)
        raise


def lanceur_mcp(python: str, script: Path) -> str:
    """Le lanceur du serveur MCP, le même pour tous les clients Claude. Un
    client dans un bac à sable Flatpak (Claude Desktop en Flatpak, son
    onglet Code) ne voit ni le Python du système ni la prise de Firefox :
    s'il en a le droit, le pont tourne alors sur le système."""
    py, sc = shlex.quote(python), shlex.quote(str(script))
    return ("#!/bin/sh\n"
            "# Goupil : serveur MCP « firefox », lancé par Claude (CLI, Desktop, Flatpak)\n"
            "if [ -f /.flatpak-info ] && flatpak-spawn --host true 2>/dev/null; then\n"
            f"  exec flatpak-spawn --host --watch-bus {py} {sc} mcp\n"
            "fi\n"
            f"if [ -x {py} ]; then exec {py} {sc} mcp; fi\n"
            f"exec python3 {sc} mcp\n")


# --- Le portail WebExtensions (Firefox Snap d'Ubuntu) ------------------------
#  Firefox Snap demande au système de lancer le pont. La première fois, le
#  système (pas Firefox) demande « Autoriser Firefox à lancer goupil ? ». Un
#  refus est retenu pour toujours, sans rien dire : on le détecte ici.
MAGASIN = ["--dest", "org.freedesktop.impl.portal.PermissionStore",
           "--object-path", "/org/freedesktop/impl/portal/PermissionStore"]


def firefox_snap() -> bool:
    return os.path.exists("/snap/bin/firefox") or (Path.home() / "snap" / "firefox").is_dir()


def refus_portail() -> list[str]:
    """Les applis (« snap.firefox »…) à qui le portail a refusé de lancer Goupil."""
    if not shutil.which("gdbus"):
        return []
    try:
        r = subprocess.run(["gdbus", "call", "--session", *MAGASIN, "--method",
                            "org.freedesktop.impl.portal.PermissionStore.Lookup", "webextensions", NOM_HOTE],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                           encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    # Réponse du genre : ({'snap.firefox': ['no']}, <byte 0x00>)
    # Seulement Firefox Snap : un refus donné à une autre appli ne nous regarde pas
    return [appli for appli, rep in re.findall(r"'([^']+)': \['(yes|no|ask)'\]", r.stdout)
            if rep == "no" and appli == "snap.firefox"]


def effacer_refus_portail(appli: str) -> bool:
    try:
        return subprocess.run(["gdbus", "call", "--session", *MAGASIN, "--method",
                               "org.freedesktop.impl.portal.PermissionStore.DeletePermission",
                               "webextensions", NOM_HOTE, appli],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def court(chemin: Any) -> str:
    """Un chemin à afficher : « ~ » plutôt que le dossier personnel (ces
    messages finissent dans la conversation avec Claude). Windows : casse
    indifférente (C:\\users\\… = C:\\Users\\…)."""
    texte, maison = str(chemin), str(Path.home())
    t, m = (texte.lower(), maison.lower()) if WINDOWS else (texte, maison)
    return "~" + texte[len(maison):] if t == m or t.startswith(m + os.sep) else texte


def passer_sur_le_systeme(*arguments: str) -> None:
    """Lancé depuis un bac à sable Flatpak (Claude Desktop en Flatpak) :
    Firefox, lui, trouve le pont sur le système, et le bac à sable ne voit
    ni les mêmes ~/.local/share ni les mêmes ~/.config. On continue donc sur
    le système quand c'est permis ; sinon on le dit et on reste ici."""
    if not dans_flatpak():
        return
    source = Path(__file__).resolve()
    if systeme_joignable() and Path.home() in source.parents:
        dire("ℹ️  Lancé depuis un bac à sable Flatpak : je continue sur le système.")
        try:
            os.execvp("flatpak-spawn", ["flatpak-spawn", "--host", "--watch-bus",
                                        "python3", str(source), *arguments])
        except OSError as e:
            dire(f"⚠️  Impossible de passer sur le système ({e}) : je continue ici.")
    dire("❌ Lancé depuis un bac à sable Flatpak sans accès au système : je ne vois pas les mêmes")
    dire("   dossiers que Firefox. Lance plutôt cette commande dans un terminal ordinaire.")
    sys.exit(1)


def abandonner_installation(fichier: Path, dossier: Path) -> None:
    """Installation refusée : rien ne doit rester (le fichier téléchargé ou
    copié, puis le dossier s'il est vide), sauf une installation antérieure
    qui marchait (on ne retire alors que le .new)."""
    dossier_r = dossier.resolve()   # Windows : casse réelle, noms courts développés
    for f in (fichier, dossier / "goupil.py.new"):
        if f.resolve().parent == dossier_r and (f.name == "goupil.py.new"
                                                or not (dossier / "goupil-hote.bat").exists()):
            f.unlink(missing_ok=True)
    retirer_dossier_vide(dossier)


def installer(sans_claude: bool, effacer_refus: bool = False) -> int:
    if not (sys.platform.startswith("linux") or WINDOWS):
        dire("❌ Goupil ne s'installe pour l'instant que sous Linux et Windows (macOS : bientôt).")
        return 1
    if (en_administrateur_windows() if WINDOWS else os.geteuid() == 0):
        if WINDOWS:
            abandonner_installation(Path(__file__).resolve(), dossier_installation())
        dire("❌ Pas en administrateur : lance l'installation sous ton compte habituel, dans un")
        dire("   terminal ordinaire (sinon Firefox, lancé sans droits d'administrateur, ne trouverait rien).")
        return 1
    if WINDOWS and dans_paquet_windows():
        abandonner_installation(Path(__file__).resolve(), dossier_installation())
        dire("❌ Lancé depuis une appli du Microsoft Store (Claude Desktop…) : Windows range ses écritures")
        dire("   dans une copie privée, que Firefox ne verrait jamais. Lance cette commande dans un")
        dire("   terminal ordinaire (PowerShell ouvert depuis le menu Démarrer).")
        return 1
    passer_sur_le_systeme("installer", *(["--sans-claude"] if sans_claude else []),
                          *(["--effacer-refus"] if effacer_refus else []))
    source = Path(__file__).resolve()
    dossier = dossier_installation()
    script = dossier / "goupil.py"
    lanceur = dossier / "goupil-hote"
    lanceur_claude = dossier / "goupil-mcp"
    python = interpreteur()
    if WINDOWS and python_du_store(python):
        abandonner_installation(source, dossier)
        dire("❌ Ce Python vient du Microsoft Store : il range ses écritures (registre, AppData) dans une")
        dire("   copie privée, que Firefox ne verrait jamais. Installe Python depuis python.org (ou le")
        dire("   « Python install manager » : winget install 9NQ7512CXL7T, puis py install 3), puis")
        dire("   relance l'installation avec « py ».")
        return 1
    if python.startswith("/nix/store/") or sys.prefix != sys.base_prefix:
        dire(f"⚠️  Python pris dans un environnement passager ({court(python)}) : si celui-ci disparaît,")
        dire("   Firefox ne pourra plus lancer le pont (relance alors l'installation).")

    # 1. Le pont, copié à demeure. Le prompt le télécharge sous « goupil.py.new »
    #    et ne le lance qu'une fois l'empreinte vérifiée : on le met en place
    #    ici, puis on efface le fichier téléchargé.
    if source != script.resolve():
        ecrire_fichier(script, source.read_bytes(), 0o755)   # copie à l'octet près
        if source.name == "goupil.py.new":   # le fichier vérifié par le prompt, désormais inutile
            source.unlink()
    # Lanceurs, chemins absolus et protégés pour le shell : pour Firefox, et pour Claude
    if WINDOWS:
        lanceur = dossier / "goupil-hote.bat"
        try:
            ecrire_fichier(lanceur, lanceur_hote_windows(python), 0o755)
        except ValueError:
            abandonner_installation(script, dossier)
            dire(f"❌ Le chemin de Python contient des caractères qu'un .bat ne sait pas lire : {court(python)}")
            dire("   Installe Python dans un dossier au nom simple (lettres sans accents), puis relance.")
            return 1
        commande_claude = [python, str(script), "mcp"]   # python.exe direct : jamais de .bat pour Claude
    else:
        ecrire_fichier(lanceur, f'#!/bin/sh\nexec {shlex.quote(python)} {shlex.quote(str(script))} hote "$@"\n', 0o755)
        ecrire_fichier(lanceur_claude, lanceur_mcp(python, script), 0o755)
        commande_claude = [str(lanceur_claude)]
    dire(f"✅ Pont installé : {court(script)}")

    # 2. Déclaration aux Firefox : « l'extension Goupil, et elle seule, peut lancer ce programme »
    manifeste = json.dumps({
        "name": NOM_HOTE,
        "description": "Goupil : pont entre Claude et Firefox",
        # Windows : chemin relatif au manifeste (rangé à côté du lanceur)
        "path": lanceur.name if WINDOWS else str(lanceur),
        "type": "stdio",
        "allowed_extensions": [ID_EXTENSION],
    }, indent=2) + "\n"
    for d in dossiers_hotes_a_declarer():
        try:
            dire(f"✅ Déclaré à Firefox : {declarer(d, manifeste)}")
        except ErreurPilote as e:
            dire(f"⚠️  {e}")
    for variante in variantes_sans_trajet_direct():
        dire(f"ℹ️  {variante} : il ne peut pas lancer le pont lui-même, il passera par la boucle locale.")

    # 3. Enregistrement dans chaque client Claude (même lanceur pour tous)
    enregistre = enregistrer_dans_claude(commande_claude, sans_claude)
    relance = ("Relance Claude (ou tape /mcp)" if enregistre
               else "Enregistre Goupil dans Claude (voir plus haut), puis lance Claude")

    # 4. Ton accord, dans Firefox
    refus = refus_portail() if firefox_snap() else []
    for appli in refus:
        # Un refus est une décision de l'utilisateur : on ne l'efface que s'il
        # le demande lui-même (Claude peut relancer l'installation de son chef)
        if not effacer_refus:
            dire("⚠️  Le système a déjà REFUSÉ à Firefox Snap de lancer le pont : Goupil passera par la")
            dire("   boucle locale. Pour lui permettre le trajet direct, c'est à toi de décider :")
            dire(f"   python3 {court(script)} installer --effacer-refus")
        elif effacer_refus_portail(appli):
            dire(f"ℹ️  Refus du système pour {appli} effacé, à ta demande. Redémarre Firefox maintenant :")
            dire("   la question reviendra tout de suite (sinon, Firefox peut attendre quelques minutes).")
    # Goupil seulement dans des Firefox enfermés (Flatpak) : ils ne lanceront
    # pas le pont, inutile d'attendre ni d'annoncer une fenêtre « Autoriser »
    enfermes = seulement_enfermes()
    if not enfermes:
        if firefox_snap():
            dire("⏳ Firefox Snap : une fenêtre du SYSTÈME (pas de Firefox) va demander si Firefox peut")
            dire("   lancer « goupil ». Clique « Autoriser » à la souris (la touche Entrée refuse).")
        dire(("⏳ Puis une" if firefox_snap() else "⏳ Une") + " fenêtre Goupil s'ouvre dans Firefox : clique « Autoriser »")
        dire("   puis accepte la lecture des pages quand Firefox la demande (Firefox doit être")
        dire("   ouvert ; si rien ne se passe, redémarre Firefox).")
    accueil = attendre_accord(0 if enfermes else DELAI_ATTENTE_HOTE)
    if accueil is None:
        return 1
    if accueil.get("boucle"):
        if enfermes:
            dire("ℹ️  Goupil passera par la boucle locale (127.0.0.1, joignable de ce seul ordinateur).")
        else:
            dire("ℹ️  Firefox n'a pas lancé le pont lui-même (Firefox en Flatpak, Snap dont le système a")
            dire("   refusé ou pas encore autorisé le lancement, ou Firefox fermé). Pas grave : Goupil")
            dire("   passera par la boucle locale (127.0.0.1, joignable de ce seul ordinateur).")
        dire(f"🦊 Terminé. {relance}, Firefox ouvert, puis demande une action")
        dire("   Firefox : la première fois, Claude te donne un code à taper dans une fenêtre de")
        dire("   Firefox (qui demande aussi la lecture des pages), puis Firefox t'en donne un autre")
        dire("   à lui transmettre.")
        return 0
    dire("✅ Autorisé dans Firefox.")
    if accueil.get("version") != VERSION:
        dire(f"⚠️  Firefox fait encore tourner l'ancien pont ({accueil.get('version')}) :")
        dire("   redémarre Firefox pour passer au nouveau.")
    dire(f"🦊 Terminé. {relance} : les outils Firefox apparaissent.")
    return 0


def enregistrer_dans_claude(lanceur: Any, sans_claude: bool) -> bool:
    """Le serveur « firefox » dans chaque client Claude trouvé. Claude Code
    (CLI et onglet Code de Claude Desktop : ~/.claude.json) par sa propre
    commande « claude mcp add », ou à la main si elle est introuvable ; la
    conversation de Claude Desktop par son claude_desktop_config.json.
    Renvoie True si Goupil est enregistré dans au moins un client Claude.
    « lanceur » : la commande (liste), ou le seul lanceur (chaîne)."""
    commande = [lanceur] if isinstance(lanceur, str) else list(lanceur)
    # Affiché (peut finir dans la conversation) : jamais le nom du compte
    affichee = ('py "$env:LOCALAPPDATA\\Goupil\\goupil.py" mcp' if WINDOWS
                else " ".join(shlex.quote(court(m)) if m.startswith(str(Path.home())) else shlex.quote(m)
                              for m in commande))
    a_la_main = f"claude mcp add --scope user {NOM_MCP} -- {affichee}"
    if sans_claude:
        dire("ℹ️  À enregistrer dans ton client Claude (serveur MCP « stdio ») :")
        dire(f"   {a_la_main}")
        return False
    claude = trouver_claude()
    trouve = bool(claude) or (Path.home() / ".claude.json").is_file()   # un client existe
    enregistre = False                                                  # Goupil y est
    if claude:
        existante = entree_claude(claude)
        if existante is False:
            dire(f"⚠️  Claude Code a déjà un serveur « {NOM_MCP} » qui n'est pas Goupil : je n'y touche pas.")
        else:
            if existante:   # ancienne entrée de Goupil : on la remplace
                claude_cmd(claude, "remove", "--scope", "user", NOM_MCP)
            r = claude_cmd(claude, "add", "--scope", "user", NOM_MCP, "--", *commande)
            if r.returncode == 0:
                enregistre = True
                dire(f"✅ Enregistré dans Claude Code (serveur « {NOM_MCP} »)")
            else:
                dire(f"⚠️  Claude Code a refusé l'enregistrement : {r.stderr.strip()}")
                dire(f"   À la main : {a_la_main}")
    elif (Path.home() / ".claude.json").is_file():   # Claude Code a déjà tourné, sans commande trouvée
        enregistre |= afficher_enregistrement("Claude Code", Path.home() / ".claude.json",
                                              enregistrer_json(Path.home() / ".claude.json", commande, True),
                                              commande)
    for nom, chemin in configs_mcp():
        trouve = True
        enregistre |= afficher_enregistrement(nom, chemin, enregistrer_json(chemin, commande, False), commande)
    if not trouve:
        dire("⚠️  Aucun Claude trouvé ici (ni Claude Code, ni Claude Desktop). Une fois installé,")
        dire("   enregistre Goupil (serveur MCP « stdio ») :")
        dire(f"   {a_la_main}")
        dire(f"   ou, dans claude_desktop_config.json : \"mcpServers\": {{\"{NOM_MCP}\": "
             f"{{\"command\": {json.dumps(commande[0])}, \"args\": {json.dumps(commande[1:])}}}}}")
        dire("   puis relance l'installation : elle le fera pour toi.")
    return enregistre


def afficher_enregistrement(nom: str, chemin: Path, resultat: str, commande: list[str]) -> bool:
    """Dit le résultat ; True si Goupil est bien enregistré dans ce client."""
    dire({"ajoute": f"✅ Enregistré dans {nom} ({court(chemin)})",
          "deja": f"✅ Déjà enregistré dans {nom}",
          "autre": f"⚠️  {nom} a déjà un serveur « {NOM_MCP} » qui n'est pas Goupil : je n'y touche pas.",
          "illisible": f"⚠️  {court(chemin)} est illisible (ou c'est un lien, ou il n'est pas à toi) : "
                       "je n'y touche pas."}[resultat])
    if resultat == "illisible":
        dire(f'   À ajouter à la main dans « mcpServers » : "{NOM_MCP}": {{"command": {json.dumps(commande[0])}, '
             f'"args": {json.dumps(commande[1:])}}}')
    return resultat in ("ajoute", "deja")


def attendre_accord(delai: float = DELAI_ATTENTE_HOTE) -> Optional[dict]:
    """Attend que Firefox lance le pont, puis se présente (ce qui ouvre la
    fenêtre « Autoriser » si besoin). Renvoie l'accueil du pont, {"boucle":
    True} si Firefox ne l'a pas lancé (la boucle locale prendra le relais),
    ou None en cas de refus."""
    limite = time.monotonic() + delai
    while not prise_occupee(chemin_prise()):
        if time.monotonic() > limite:
            return {"boucle": True}
        time.sleep(1)
    try:
        s, _, accueil = joindre_hote(DELAI_AUTORISATION + 10)
        s.close()
        return accueil
    except ErreurPilote as e:
        dire(f"❌ {e}")
        return None


def etat_hote() -> str:
    """« ok », « absent » (Firefox pas joignable) ou « refuse »."""
    if not lire_autorisation():
        # Pas d'autorisation : on ne déclenche pas de fenêtre depuis un diagnostic
        return "refuse" if prise_occupee(chemin_prise()) else "absent"
    try:
        s, _, _ = joindre_hote(5)
        s.close()
        return "ok"
    except FirefoxAbsent:
        return "absent"
    except ErreurPilote:
        return "refuse"


def etat() -> int:
    print(f"Goupil {VERSION}")
    script = dossier_installation() / "goupil.py"
    if script.exists():
        print(f"✅ Pont installé : {court(script)}")
    else:
        # Pont fourni par un paquet (NixOS…) : c'est le paquet qui le déclare à Firefox
        print(f"ℹ️  Pont lancé depuis {court(Path(__file__).resolve())} (pas d'installation dans {court(script.parent)})")
    if WINDOWS and python_du_store(interpreteur()):
        print("⚠️  Python du Microsoft Store : Firefox ne voit pas ses déclarations (installer celui de python.org)")
    if WINDOWS and script.exists():
        python = python_du_lanceur(script.parent / "goupil-hote.bat")
        if python is None or not python.is_file():
            print("❌ Le Python inscrit dans le lanceur de Firefox a disparu (Python désinstallé ou mis à "
                  "jour ?) : relance l'installation")
    for v, avec_goupil in variantes_trouvees():
        declare = all(est_declare(d) for d in v["hotes"])
        if not avec_goupil:
            continue   # navigateurs sans Goupil : ça ne regarde pas le diagnostic
        if v.get("confine"):
            print(f"ℹ️  {v['nom']} : Goupil installé ; passe par la boucle locale (sauf proxy de native messaging réglé)")
        else:
            print(("✅" if declare else "❌") + f" {v['nom']} : Goupil installé, pont "
                  + ("déclaré" if declare else "PAS déclaré (relance l'installation)"))
    refus = refus_portail() if firefox_snap() else []
    for appli in refus:
        print(f"ℹ️  Le système a refusé à {appli} de lancer le pont (boucle locale à la place). "
              "Pour revenir sur ce choix : « installer --effacer-refus », puis « Autoriser »")
    claude = trouver_claude()
    if claude:
        entree = entree_claude(claude)
        print({True: "✅ Enregistré dans Claude Code", None: "❌ Pas enregistré dans Claude Code",
               False: "⚠️  Le serveur « firefox » de Claude Code n'est pas Goupil"}[entree] + f" (« {NOM_MCP} »)")
    elif (Path.home() / ".claude.json").is_file():
        entree = (lire_json(Path.home() / ".claude.json") or {}).get("mcpServers", {}).get(NOM_MCP)
        print(("✅ Enregistré" if entree and est_goupil(entree) else "❌ Pas enregistré")
              + " dans Claude Code (~/.claude.json ; commande « claude » introuvable)")
    else:
        print("ℹ️  Claude Code introuvable (commande « claude »)")
    for nom, chemin in configs_mcp():
        entree = (lire_json(chemin) or {}).get("mcpServers", {}).get(NOM_MCP)
        print(("✅ Enregistré dans " if entree and est_goupil(entree) else "❌ Pas enregistré dans ") + nom)
    hote = etat_hote()
    if hote != "ok" and seulement_enfermes(snap_refuse=bool(refus)):
        # Firefox en Flatpak (ou Snap refusé) : il ne lancera jamais le pont,
        # deux ❌ feraient croire à une panne alors que la boucle locale suffit
        print("ℹ️  Trajet direct : sans objet (boucle locale)")
    else:
        print(("✅" if lire_autorisation() else "❌") + " Autorisé dans Firefox (trajet direct)")
        print({"ok": "✅ Trajet direct : Firefox ouvert, extension connectée et autorisée",
               "absent": "❌ Trajet direct : Firefox fermé, en Flatpak ou Snap, extension en pause, ou pont pas "
                         "encore déclaré (redémarrer Firefox)",
               "refuse": "❌ Trajet direct : Firefox joignable mais connexion pas autorisée (relancer « installer »)"
               }[hote])
    if lire_cle_boucle():
        print(f"✅ Appairé par la boucle locale ({court(fichier_cle_boucle())})")
    elif hote == "ok":
        print("ℹ️  Pas appairé par la boucle locale : inutile tant que le trajet direct marche")
    else:
        print("❌ Pas appairé par la boucle locale : la première action Firefox le proposera (deux codes)")
    boucle = etat_boucle()
    print({"pret": "✅ Boucle locale : Firefox branché et reconnu",
           "non-appaire": "⚠️  Boucle locale : Firefox branché mais pas appairé (demande une action Firefox à Claude)",
           "absent": "❌ Boucle locale : porte ouverte par Claude, mais Firefox ne s'y est pas branché",
           "ferme": "ℹ️  Boucle locale : aucune porte ouverte (normal si aucun Claude n'utilise Goupil en ce moment)"
           }[boucle])
    return 0 if hote == "ok" or boucle == "pret" else 1


def etat_boucle() -> str:
    """État de la boucle locale, sans jamais ouvrir de porte ni d'appairage."""
    for port in PORTS_BOUCLE:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=3)
        except OSError:
            continue
        trouve = se_presenter(s, port, 0)
        if trouve is not None:
            trouve[0].close()
            return trouve[2].get("firefox", "absent")
    return "ferme"


def retirer_dossier_vide(dossier: Path) -> None:
    try:
        dossier.rmdir()   # n'efface QUE s'il est vide
        dire(f"🗑️  Retiré (vide) : {court(dossier)}")
    except OSError:
        pass


def desinstaller() -> int:
    passer_sur_le_systeme("desinstaller")
    for d in tous_dossiers_hotes():
        retirer_declaration(d)
    claude = trouver_claude()
    if claude and entree_claude(claude):
        r = claude_cmd(claude, "remove", "--scope", "user", NOM_MCP)
        dire(f"🗑️  Retiré de Claude Code (« {NOM_MCP} »)" if r.returncode == 0
             else f"⚠️  Claude Code n'a pas pu retirer « {NOM_MCP} » : {r.stderr.strip()}")
    elif not claude and retirer_json(Path.home() / ".claude.json"):
        dire(f"🗑️  Retiré de Claude Code (« {NOM_MCP} »)")
    for nom, chemin in configs_mcp():
        if retirer_json(chemin):
            dire(f"🗑️  Retiré de {nom} (« {NOM_MCP} »)")
    # Les secrets, ceux d'aujourd'hui et ceux de la 0.2 (jeton, cle-extension),
    # dans les deux dossiers possibles (~/.config/goupil et $XDG_CONFIG_HOME/goupil)
    dossiers = sorted({fichier_autorisation().parent, fichier_cle_boucle().parent})
    for dossier_secrets in dossiers:
        for nom in ("autorisation", "boucle", "jeton", "cle-extension"):
            for chemin in (dossier_secrets / nom, dossier_secrets / f"{nom}.tmp"):
                try:
                    chemin.unlink()
                    dire(f"🗑️  Retiré : {court(chemin)}")
                except FileNotFoundError:
                    pass
        retirer_dossier_vide(dossier_secrets)
    # Firefox Snap : la réponse donnée à la fenêtre du système (oui ou non) est
    # gardée par le portail ; on l'efface aussi (la question reviendra)
    if firefox_snap() and shutil.which("gdbus") and effacer_refus_portail("snap.firefox"):
        dire("🗑️  Retiré : la réponse du système à « Firefox peut-il lancer goupil ? » (Firefox Snap)")
    dossier = dossier_installation()
    if dossier.is_dir():
        # Windows : un fichier encore ouvert (Firefox lancé) ne part pas ; on le dit
        restes: list[str] = []
        noter = {("onexc" if sys.version_info >= (3, 12) else "onerror"):
                 lambda _f, chemin, _e: restes.append(chemin)}
        shutil.rmtree(dossier, **noter)
        if restes:
            dire(f"⚠️  {len(restes)} fichier(s) encore utilisé(s) dans {court(dossier)} : ferme Firefox,")
            dire("   puis relance la désinstallation.")
        else:
            dire(f"🗑️  Retiré : {court(dossier)}")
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

    # Messages en UTF-8 quoi qu'il arrive (Windows : cp1252 sinon, et les
    # émojis feraient planter le programme quand la sortie est capturée)
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    analyse = argparse.ArgumentParser(
        prog="goupil",
        description="Goupil : pont entre Claude et Firefox (https://github.com/Skollforge/goupil)",
    )
    analyse.add_argument("--version", action="version", version=f"Goupil {VERSION}")
    commandes = analyse.add_subparsers(dest="commande")
    inst = commandes.add_parser("installer", help="installe le pont, le déclare à Firefox et à Claude Code")
    inst.add_argument("--sans-claude", action="store_true",
                      help="ne pas toucher à Claude Code (affiche seulement la commande)")
    inst.add_argument("--effacer-refus", action="store_true",
                      help="Firefox Snap : effacer ton ancien refus, pour que le système repose la question")
    commandes.add_parser("etat", help="diagnostic : qu'est-ce qui est en place ?")
    commandes.add_parser("desinstaller", help="retire tout ce que « installer » a posé")
    commandes.add_parser("mcp", help="serveur MCP « stdio » (lancé par Claude Code)")
    options = analyse.parse_args()

    if options.commande == "installer":
        sys.exit(installer(options.sans_claude, options.effacer_refus))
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
