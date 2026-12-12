#!/usr/bin/env python3
# =============================================================================
#  outils/fiche-amo.py — met à jour la fiche de Goupil sur addons.mozilla.org
#
#  Pourquoi : « web-ext sign » n'envoie la fiche (résumé, description) qu'à la
#  création de l'extension ; pour une nouvelle version, il ne met à jour que
#  la version. La fiche du catalogue restait donc celle de la 0.2.
#  Ce script envoie docs/amo/metadata.json (résumé, description, liens, bouton
#  de don) par l'API officielle d'AMO :
#    PATCH /api/v5/addons/addon/<id>/  (authentification JWT HS256)
#  puis l'icône de la fiche (extension/icones/goupil-128.png) : sans elle,
#  AMO affiche sa pièce de puzzle par défaut, et Firefox la reprend dans le
#  gestionnaire d'extensions pour une extension installée depuis le catalogue.
#
#  Les clés API viennent de l'environnement (WEB_EXT_API_KEY et
#  WEB_EXT_API_SECRET), jamais d'un fichier ; elles ne sont jamais affichées.
#  Usage :
#    outils/fiche-amo.py --essai   montre ce qui serait envoyé, sans réseau
#    outils/fiche-amo.py           envoie la fiche (clés dans l'environnement)
# =============================================================================
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ID_EXTENSION = "goupil@skollforge.github.io"
API = f"https://addons.mozilla.org/api/v5/addons/addon/{ID_EXTENSION}/"
RACINE = Path(__file__).resolve().parent.parent
FICHE = RACINE / "docs" / "amo" / "metadata.json"
ICONE = RACINE / "extension" / "icones" / "goupil-128.png"
# contributions_url : le bouton de don natif d'AMO (Ko-fi est sur sa liste autorisée)
CHAMPS = ("summary", "description", "homepage", "support_url", "contributions_url")


def b64(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).rstrip(b"=").decode()


def jeton(cle: str, secret: str) -> str:
    """JWT HS256 valable 4 min (AMO accepte 5 min au plus) : marge si le réseau traîne
    (IPv6 bloqué par un VPN, par exemple : chaque adresse morte coûte un délai)."""
    maintenant = int(time.time())
    entete = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    charge = b64(json.dumps({"iss": cle, "jti": str(uuid.uuid4()),
                             "iat": maintenant, "exp": maintenant + 240}).encode())
    signature = hmac.new(secret.encode(), f"{entete}.{charge}".encode(), hashlib.sha256).digest()
    return f"{entete}.{charge}.{b64(signature)}"


def envoyer(cle: str, secret: str, donnees: bytes, type_contenu: str) -> dict | None:
    """PATCH de la fiche ; renvoie la réponse d'AMO, ou None après un message d'erreur."""
    requete = urllib.request.Request(
        API, method="PATCH", data=donnees,
        headers={"Authorization": f"JWT {jeton(cle, secret)}",
                 "Content-Type": type_contenu, "User-Agent": "goupil-fiche-amo"})
    try:
        # URL https constante (pas d'entrée utilisateur) ; un PATCH n'est jamais
        # suivi en cas de redirection, le jeton ne part donc pas ailleurs.
        with urllib.request.urlopen(requete, timeout=12) as reponse:  # nosec B310
            return json.load(reponse)
    except urllib.error.HTTPError as e:  # avant URLError, dont elle hérite
        print(f"❌ AMO a refusé ({e.code}) : {e.read().decode(errors='replace')[:800]}", file=sys.stderr)
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"❌ AMO injoignable (réseau, VPN ?) : {getattr(e, 'reason', e)}", file=sys.stderr)
    except json.JSONDecodeError:
        print("❌ Réponse d'AMO illisible : vérifie la fiche sur le site.", file=sys.stderr)
    return None


def formulaire_icone() -> tuple[bytes, str]:
    """Corps multipart/form-data avec le seul champ « icon » (exigé par AMO pour une image)."""
    frontiere = f"goupil-{uuid.uuid4().hex}"
    corps = (f"--{frontiere}\r\n"
             f'Content-Disposition: form-data; name="icon"; filename="{ICONE.name}"\r\n'
             "Content-Type: image/png\r\n\r\n").encode() + ICONE.read_bytes() + f"\r\n--{frontiere}--\r\n".encode()
    return corps, f"multipart/form-data; boundary={frontiere}"


def main() -> int:
    fiche = json.loads(FICHE.read_text(encoding="utf-8"))
    corps = {champ: fiche[champ] for champ in CHAMPS if champ in fiche}

    if "--essai" in sys.argv:
        print(json.dumps(corps, ensure_ascii=False, indent=2))
        print(f"Icône : {ICONE.relative_to(RACINE)} ({ICONE.stat().st_size} octets)")
        print(f"\n(essai : rien envoyé à {API})")
        return 0

    cle = os.environ.get("WEB_EXT_API_KEY", "")
    secret = os.environ.get("WEB_EXT_API_SECRET", "")
    if not cle or not secret:
        print("❌ Clés API absentes (WEB_EXT_API_KEY / WEB_EXT_API_SECRET) : définis-les dans l'environnement.",
              file=sys.stderr)
        return 1

    resultat = envoyer(cle, secret, json.dumps(corps).encode(), "application/json")
    if resultat is None:
        return 1
    resume = resultat.get("summary") or {}
    print("✅ Fiche AMO mise à jour.")
    print("   Résumé (en-US) :", (resume.get("en-US") if isinstance(resume, dict) else resume) or "?")

    if envoyer(cle, secret, *formulaire_icone()) is None:
        return 1
    print("✅ Icône envoyée (AMO la redimensionne en 32, 64 et 128 px, en quelques minutes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
