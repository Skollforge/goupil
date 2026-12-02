#!/usr/bin/env python3
# =============================================================================
#  essai.py — test de bout en bout : se comporte comme Claude Code
#
#  Prérequis : le pont tourne, Firefox est connecté (badge ON) et la page de
#  test est servie sur http://127.0.0.1:47700/page.html
#     (python3 -m http.server 47700 --bind 127.0.0.1 -d tests)
#  Lancement : python3 essai.py [port_du_pont]
# =============================================================================
import asyncio
import base64
import re
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 47615
PAGE = "http://127.0.0.1:47700/page.html"
echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ÉCHEC ") + nom + (f"  → {detail[:300]}" if not condition and detail else ""))
    if not condition:
        echecs += 1


async def main():
    async with streamablehttp_client(f"http://127.0.0.1:{PORT}/mcp") as (lire, ecrire, _):
        async with ClientSession(lire, ecrire) as s:
            await s.initialize()

            async def appel(outil, **args):
                r = await s.call_tool(outil, args)
                texte = "\n".join(c.text for c in r.content if c.type == "text")
                images = [c for c in r.content if c.type == "image"]
                return r.isError, texte, images

            outils = {t.name for t in (await s.list_tools()).tools}
            verifier("13 outils exposés", len(outils) == 13, str(outils))

            err, t, _ = await appel("tabs_context", createIfEmpty=True)
            verifier("tabs_context", not err and "tabId" in t, t)
            tab = int(re.search(r"tabId (\d+)", t).group(1))

            err, t, _ = await appel("navigate", url=PAGE, tabId=tab)
            verifier("navigate", not err and "Banc d'essai" in t, t)

            err, t, _ = await appel("read_page", tabId=tab, filter="interactive")
            verifier("read_page interactive", not err and "textbox \"Nom\"" in t and "button \"Envoyer\"" in t, t)
            def ref_de(motif):
                m = re.search(motif + r'.*?\[(ref_\d+)\]', t)
                return m.group(1) if m else None
            ref_nom, ref_envoyer = ref_de('textbox "Nom"'), ref_de('button "Envoyer"')
            ref_pays, ref_accord = ref_de("combobox"), ref_de("checkbox")
            ref_carte = ref_de('clickable "Carte cliquable"')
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

            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="document.getElementById('nom').value + '/' + document.getElementById('pays').value")
            verifier("javascript_tool + valeurs posées", not err and "Zorglub/ca" in t, t)

            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="const a = 2\nawait new Promise(r => setTimeout(r, 50))\na * 21")
            verifier("javascript_tool await + dernière expression", not err and t.strip() == "42", t)

            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="window.wrappedJSObject.etatTest.soumis")
            verifier("javascript_tool variables de la page", not err and t.strip() == "false", t)

            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab, text="throw new Error('boum')")
            verifier("javascript_tool erreur", err and "boum" in t, t)

            err, t, _ = await appel("computer", action="left_click", ref=ref_carte, tabId=tab)
            verifier("clic par ref", not err, t)
            err, t, _ = await appel("computer", action="left_click", ref=ref_nom, tabId=tab)
            err, t, _ = await appel("computer", action="key", text="ctrl+a Backspace", tabId=tab)
            err, t, _ = await appel("computer", action="type", text="Bob", tabId=tab)
            verifier("type", not err, t)
            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="[document.getElementById('nom').value, window.wrappedJSObject.etatTest.clics, document.getElementById('journal').textContent]")
            verifier("saisie et clic vus par la page", '"Bob"' in t and ",1," in t, t)

            err, t, _ = await appel("computer", action="key", text="Enter", tabId=tab)
            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="window.wrappedJSObject.etatTest.soumis")
            verifier("Entrée soumet le formulaire", t.strip() == "true", t)

            err, t, imgs = await appel("computer", action="screenshot", tabId=tab)
            verifier("capture d'écran", not err and len(imgs) == 1, t)
            if imgs:
                with open("/tmp/goupil-capture.jpg", "wb") as f:
                    f.write(base64.b64decode(imgs[0].data))
                repere = re.search(r"repère (\d+)×(\d+)", t)
                print("      repère :", repere.group(0) if repere else "?")

            # Clic par coordonnées : on calcule le centre de la carte dans le repère
            err, t, _ = await appel("javascript_tool", action="javascript_exec", tabId=tab,
                                    text="const r = document.getElementById('carte').getBoundingClientRect(); [r.x + r.width/2, r.y + r.height/2, innerWidth, innerHeight]")
            import json
            cx, cy, w, h = json.loads(t)
            fw, fh = int(repere.group(1)), int(repere.group(2))
            err, t, _ = await appel("computer", action="left_click", coordinate=[cx * fw / w, cy * fh / h], tabId=tab)
            verifier("clic par coordonnées", not err and "Carte cliquable" in t, t)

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

            err, t, _ = await appel("navigate", url="back", tabId=tab)
            verifier("navigate back", not err, t)

            err, t, _ = await appel("tabs_create")
            verifier("tabs_create", not err and "Nouvel onglet" in t, t)
            nouveau = int(re.search(r"tabId (\d+)\.", t).group(1))
            err, t, _ = await appel("tabs_close", tabId=nouveau)
            verifier("tabs_close", not err, t)

            err, t, _ = await appel("read_page", tabId=999999)
            verifier("onglet hors groupe refusé", err, t)

    print(f"\n{'Tout est OK' if not echecs else f'{echecs} échec(s)'}")
    sys.exit(1 if echecs else 0)


asyncio.run(main())
