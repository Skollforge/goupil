#!/usr/bin/env python3
# =============================================================================
#  boucle.py — test de la boucle locale et de l'appairage, côté pont
#
#  Une fausse extension (WebSocket en Python) joue le rôle de Firefox ; le
#  pont tourne pour de vrai (porte sur 127.0.0.1). Rien n'est écrit hors
#  d'un dossier personnel temporaire (HOME détourné).
#  Usage : python3 tests/boucle.py
#  Vérifie :
#    - X25519 : vecteurs de la RFC 7748 ;
#    - une page web (origine https://…) est refusée (403) ;
#    - appairage complet : même code des deux côtés, secret enregistré,
#      puis une action passe ;
#    - une extension qui n'a pas le bon secret n'est pas reconnue ;
#    - un « Claude » sans le secret ne peut rien demander ;
#    - une fausse porte (sans le secret) est ignorée par Claude.
# =============================================================================
import base64
import hashlib
import hmac
import importlib.util
import json
import os
import secrets
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
os.environ["HOME"] = tempfile.mkdtemp(prefix="goupil-boucle-")
os.environ["XDG_RUNTIME_DIR"] = os.environ["HOME"]   # pas de vrai hôte natif joignable
spec = importlib.util.spec_from_file_location("goupil", RACINE / "pont" / "goupil.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("✅ " if condition else "❌ ") + nom + (f" ({detail})" if detail and not condition else ""))
    echecs += not condition


# --------------------------------------------------------------------------
#  Fausse extension : client WebSocket minimal (trames masquées)
# --------------------------------------------------------------------------
class FausseExtension:
    def __init__(self, port, origine="moz-extension://0123abcd-0000-4000-8000-00000000abcd"):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=10)
        cle = base64.b64encode(secrets.token_bytes(16)).decode()
        self.s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n"
                        f"Origin: {origine}\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        self.statut = self.f.readline().decode()
        while self.f.readline() not in (b"\r\n", b""):
            pass

    def envoyer(self, message):
        donnees = json.dumps(message).encode()
        masque = secrets.token_bytes(4)
        n = len(donnees)
        tete = struct.pack("!BB", 0x81, 0x80 | n) if n < 126 else struct.pack("!BBH", 0x81, 0x80 | 126, n)
        self.s.sendall(tete + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(donnees)))

    def lire(self):
        b1, b2 = self.f.read(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self.f.read(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self.f.read(8))[0]
        return json.loads(self.f.read(n))

    def fermer(self):
        self.s.close()


def preuve(cle, etiquette, *morceaux):
    return hmac.new(cle, "|".join((etiquette,) + morceaux).encode(), hashlib.sha256).hexdigest()


def se_brancher(port, cle):
    """Comme background.js : bonjour, puis défi-réponse si on a un secret."""
    ext = FausseExtension(port)
    alea = secrets.token_hex(16)
    ext.envoyer({"type": "bonjour", "alea": alea, "appaire": cle is not None})
    m = ext.lire()
    if m.get("type") == "defi":
        if not hmac.compare_digest(preuve(cle, "porte>firefox", alea, m["alea"]), m["preuve"]):
            return ext, "porte-inconnue"
        ext.envoyer({"type": "preuve", "preuve": preuve(cle, "firefox>porte", alea, m["alea"])})
        m = ext.lire()
    return ext, m.get("type")


def main():
    # 1. X25519 (RFC 7748 § 6.1)
    a = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
    b = bytes.fromhex("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
    A, B = g.x25519(a, g.BASE_X25519), g.x25519(b, g.BASE_X25519)
    verifier("X25519 : vecteurs de la RFC 7748",
             A.hex() == "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"
             and g.x25519(a, B).hex() == "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742")

    # 2. Claude ouvre la porte (aucune extension encore : « absent »)
    t0 = time.monotonic()
    s, _, accueil = g.joindre_porte(0)
    s.close()
    port = g.PORTS_BOUCLE[0]
    verifier("la porte s'ouvre sur 127.0.0.1", accueil.get("firefox") == "absent", accueil)

    # 3. Une page web ne passe pas
    page = FausseExtension(port, origine="https://exemple.org")
    verifier("une page web est refusée (403)", " 403 " in page.statut, page.statut.strip())
    page.fermer()

    # 4. L'extension arrive, sans secret
    ext, etat = se_brancher(port, None)
    verifier("extension sans secret : « non-appaire »", etat == "non-appaire", etat)

    # 5. Un Claude sans secret ne peut rien demander
    s, f, accueil = g.joindre_porte(0)
    g.envoyer_ligne(f, {"id": 1, "method": "tabs_context", "params": {}})
    verifier("Claude sans secret : action refusée", "error" in g.lire_ligne(f))
    s.close()

    # 6. Appairage : Claude lance (fil), l'extension répond comme background.js
    resultat = {}

    def cote_claude():
        try:
            g.demander_a_firefox("tabs_context", {})
        except g.ErreurPilote as e:
            resultat["texte"] = str(e)

    fil = threading.Thread(target=cote_claude)
    fil.start()
    m1 = ext.lire()
    prive_e = secrets.token_bytes(32)
    pub_e = g.x25519(prive_e, g.BASE_X25519)
    alea_e = secrets.token_bytes(16)
    ext.envoyer({"type": "appairage2", "cle": pub_e.hex(), "alea": alea_e.hex()})
    m3 = ext.lire()
    pub_c, alea_c = bytes.fromhex(m3["cle"]), bytes.fromhex(m3["alea"])
    verifier("engagement de Claude respecté", hashlib.sha256(pub_c + alea_c).hexdigest() == m1["engagement"])
    code_e, secret_e = g.code_et_cle(g.x25519(prive_e, pub_c), pub_c, pub_e, alea_c, alea_e)
    fil.join(10)
    verifier("Claude affiche le même code que Firefox", code_e in resultat.get("texte", ""),
             resultat.get("texte"))
    trace = (pub_c + pub_e + alea_c + alea_e).hex()
    ext.envoyer({"type": "appairage4", "preuve": preuve(secret_e, "confirme", trace)})
    fini = ext.lire()
    verifier("Claude confirme l'enregistrement du secret", fini.get("type") == "appairage-fini", fini)
    verifier("secret identique des deux côtés", g.lire_cle_boucle() == secret_e)
    verifier("fichier du secret en 600", (g.fichier_cle_boucle().stat().st_mode & 0o777) == 0o600)
    ext.fermer()

    # 7. Une extension avec un AUTRE secret n'est pas reconnue
    intrus, etat = se_brancher(port, secrets.token_bytes(32))
    verifier("extension au mauvais secret : pas reconnue", etat == "porte-inconnue", etat)
    intrus.fermer()

    # 8. Reconnexion avec le bon secret, puis une action de bout en bout
    ext, etat = se_brancher(port, secret_e)
    verifier("extension appairée : reconnue (bonjour)", etat == "bonjour", etat)

    def repondre_action():
        m = ext.lire()
        ext.envoyer({"id": m["id"], "result": "onglets : aucun"})

    threading.Thread(target=repondre_action, daemon=True).start()
    verifier("une action passe par la boucle", g.demander_a_firefox("tabs_context", {}) == "onglets : aucun")

    # 9. Une fausse porte (sans le secret) est ignorée par Claude
    faux = socket.socket()
    faux.bind(("127.0.0.1", 0))
    faux.listen(1)
    adresse = faux.getsockname()[1]

    def fausse_porte():
        c, _ = faux.accept()
        c.makefile("rb").readline()
        c.sendall(json.dumps({"type": "defi", "goupil": "0.4.0", "alea": "00" * 16,
                              "preuve": "ff" * 32}).encode() + b"\n")
        time.sleep(1)
        c.close()

    threading.Thread(target=fausse_porte, daemon=True).start()
    verifier("Claude ignore une porte qui n'a pas son secret",
             g.se_presenter(socket.create_connection(("127.0.0.1", adresse)), 0) is None)
    ext.fermer()
    print(f"\n{'✅ Tout passe' if not echecs else f'❌ {echecs} échec(s)'} ({time.monotonic() - t0:.1f} s)")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
