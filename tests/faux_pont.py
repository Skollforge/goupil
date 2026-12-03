#!/usr/bin/env python3
# =============================================================================
#  faux_pont.py — se fait passer pour le pont (sans connaître la clé) et
#  vérifie que l'extension refuse de lui obéir.
#
#  Lancé par tests/lancer.sh une fois le vrai pont arrêté, sur le même port.
#  Code de sortie 0 si l'extension a bien refusé, 1 sinon.
# =============================================================================
import asyncio
import json
import secrets
import sys

import websockets

PORT = int(sys.argv[1])
resultat = {"connexion": False, "preuve_recue": False, "a_obei": False}
fini = asyncio.Event()


async def accueil(ws):
    resultat["connexion"] = True
    try:
        await ws.send(json.dumps({"type": "defi", "nonce": secrets.token_hex(16)}))
        reponse = json.loads(await asyncio.wait_for(ws.recv(), 5))
        resultat["preuve_recue"] = reponse.get("type") == "preuve"
        # Fausse preuve du « pont », puis un ordre
        await ws.send(json.dumps({"type": "ok", "preuve": "0" * 64}))
        await ws.send(json.dumps({"id": 1, "method": "tabs_context", "params": {}}))
        reponse = await asyncio.wait_for(ws.recv(), 3)
        resultat["a_obei"] = True  # une réponse = l'extension a obéi
        print("Réponse inattendue :", reponse[:200])
    except (asyncio.TimeoutError, websockets.ConnectionClosed):
        pass
    finally:
        fini.set()


async def main():
    async with websockets.serve(accueil, "127.0.0.1", PORT):
        try:
            await asyncio.wait_for(fini.wait(), 40)  # l'extension se reconnecte en ≤ 10 s
        except asyncio.TimeoutError:
            pass
    ok = resultat["connexion"] and resultat["preuve_recue"] and not resultat["a_obei"]
    print(("OK    " if ok else "ÉCHEC ") + f"l'extension refuse d'obéir à un faux pont {resultat}")
    sys.exit(0 if ok else 1)


asyncio.run(main())
