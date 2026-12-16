// =============================================================================
//  options.js — page d'options : connexion à Claude (bouton « Copier le
//  prompt »), sites interdits, pause, onglets Paramètres / À propos / Infos,
//  textes FR ou EN. Les réglages vivent dans storage.local ; background.js
//  les surveille.
// =============================================================================
"use strict";

// --- Le prompt à donner à Claude Code -------------------------------------------
// Des étapes fixes et vérifiables : Claude ne fait que les exécuter. Le gros
// du travail est fait par « goupil.py installer », toujours identique.
function prompt(fr, systeme) {
  if (systeme === "win") return promptWindows(fr);
  const { url, sha256 } = GOUPIL_PY;
  const fichier = "~/.local/share/goupil/goupil.py.new";   // provisoire tant que l'empreinte n'est pas vérifiée
  return fr ? `Relie-toi à mon Firefox grâce à l'extension Goupil, sur ce PC Linux. Exécute exactement ces étapes, sans rien improviser ni sauter :

1. Télécharge le pont de Goupil (avec curl, ou wget si curl est absent) :
   mkdir -p ~/.local/share/goupil && curl -fsSL -o ${fichier} ${url}

2. Vérifie son empreinte SHA-256. Si elle ne correspond pas, arrête tout, efface ce fichier .new sans le lancer et préviens-moi :
   echo "${sha256}  $HOME/.local/share/goupil/goupil.py.new" | sha256sum -c -

3. Lance l'installation (elle met le pont à sa place et efface le .new). Elle attend que je clique « Autoriser » (avec un Firefox Snap, d'abord dans une fenêtre du système) : laisse-lui jusqu'à 4 minutes (délai de la commande : 240 000 ms) et transmets-moi ses consignes.
   python3 ${fichier} installer
   Si python3 est introuvable et que tu tournes dans un bac à sable Flatpak, remplace « python3 » par « flatpak-spawn --host python3 ». Sinon, dis-moi d'installer Python 3 et arrête-toi.

4. Dis-moi ce qui s'est passé, puis demande-moi de te relancer (ou de taper /mcp) pour que les outils Firefox apparaissent.

Code source et explications : https://github.com/Skollforge/goupil (licence MIT).`
    : `Connect yourself to my Firefox through the Goupil extension, on this Linux PC. Run exactly these steps, without improvising or skipping any:

1. Download Goupil's bridge (with curl, or wget if curl is missing):
   mkdir -p ~/.local/share/goupil && curl -fsSL -o ${fichier} ${url}

2. Check its SHA-256 fingerprint. If it does not match, stop, delete that .new file without running it, and tell me:
   echo "${sha256}  $HOME/.local/share/goupil/goupil.py.new" | sha256sum -c -

3. Run the installer (it puts the bridge in place and deletes the .new file). It waits for me to click "Allow" (with a Snap Firefox, first in a system window): give it up to 4 minutes (command timeout: 240000 ms) and pass its instructions on to me.
   python3 ${fichier} installer
   If python3 is not found and you are running inside a Flatpak sandbox, replace "python3" with "flatpak-spawn --host python3". Otherwise, ask me to install Python 3 and stop.

4. Tell me what happened, then ask me to restart you (or type /mcp) so the Firefox tools show up.

Source code and explanations: https://github.com/Skollforge/goupil (MIT license).`;
}

// Windows : commandes PowerShell (toujours présent), Python via « py » ou
// « python ». Le Python du Microsoft Store est refusé par l'installeur lui-même.
function promptWindows(fr) {
  const { url, sha256 } = GOUPIL_PY;
  const dossier = "Join-Path $env:LOCALAPPDATA 'Goupil'";
  const fichier = "$env:LOCALAPPDATA\\Goupil\\goupil.py.new";   // provisoire tant que l'empreinte n'est pas vérifiée
  return fr ? `Relie-toi à mon Firefox grâce à l'extension Goupil, sur ce PC Windows. Exécute exactement ces étapes, sans rien improviser ni sauter. Ce sont des commandes PowerShell : lance-les dans PowerShell (depuis Git Bash : powershell -NoProfile -Command "…", en protégeant les $ du shell).

1. Télécharge le pont de Goupil :
   $d = ${dossier}; New-Item -ItemType Directory -Force $d | Out-Null; curl.exe -fsSL -o "${fichier}" '${url}'

2. Vérifie son empreinte SHA-256 : la commande doit afficher True. Sinon, arrête tout, efface ce fichier .new sans le lancer (et le dossier Goupil s'il est alors vide) et préviens-moi :
   (Get-FileHash -Algorithm SHA256 "${fichier}").Hash -eq '${sha256}'

3. Lance l'installation (elle met le pont à sa place et efface le .new). Elle attend que je clique « Autoriser » dans Firefox : laisse-lui jusqu'à 4 minutes (délai de la commande : 240 000 ms) et transmets-moi ses consignes.
   py -3 "${fichier}" installer
   Si « py » est introuvable, essaie « python » à la place. Si Python manque, ou si la commande ouvre le Microsoft Store, dis-moi d'installer Python depuis python.org (ou : winget install 9NQ7512CXL7T, puis py install 3) et arrête-toi.

4. Dis-moi ce qui s'est passé, puis demande-moi de te relancer (ou de taper /mcp) pour que les outils Firefox apparaissent.

Code source et explications : https://github.com/Skollforge/goupil (licence MIT).`
    : `Connect yourself to my Firefox through the Goupil extension, on this Windows PC. Run exactly these steps, without improvising or skipping any. These are PowerShell commands: run them in PowerShell (from Git Bash: powershell -NoProfile -Command "…", protecting the $ from the shell).

1. Download Goupil's bridge:
   $d = ${dossier}; New-Item -ItemType Directory -Force $d | Out-Null; curl.exe -fsSL -o "${fichier}" '${url}'

2. Check its SHA-256 fingerprint: the command must print True. Otherwise, stop, delete that .new file without running it (and the Goupil folder if it is then empty), and tell me:
   (Get-FileHash -Algorithm SHA256 "${fichier}").Hash -eq '${sha256}'

3. Run the installer (it puts the bridge in place and deletes the .new file). It waits for me to click "Allow" in Firefox: give it up to 4 minutes (command timeout: 240000 ms) and pass its instructions on to me.
   py -3 "${fichier}" installer
   If "py" is not found, try "python" instead. If Python is missing, or if the command opens the Microsoft Store, ask me to install Python from python.org (or: winget install 9NQ7512CXL7T, then py install 3) and stop.

4. Tell me what happened, then ask me to restart you (or type /mcp) so the Firefox tools show up.

Source code and explanations: https://github.com/Skollforge/goupil (MIT license).`;
}

// --- Traductions (français si Firefox est en français, anglais sinon) -------
const TEXTES = {
  fr: {
    ongletParametres: "Paramètres", ongletApropos: "À propos", ongletInfos: "Infos",
    connexion: "Connexion à Claude",
    connexionAide: "Une seule fois, en trois gestes :",
    etape1: "Clique « Copier le prompt » ci-dessous.",
    etape2: "Colle-le dans Claude Code (ou l'onglet Code de Claude Desktop) et laisse-le faire.",
    etape3: "Clique « Autoriser » dans la fenêtre Goupil qui s'ouvre (Firefox Snap : d'abord dans la fenêtre du système), accepte la lecture des pages quand Firefox la demande, puis relance Claude.",
    transparence: "Ce que ça installe : Claude Code télécharge goupil.py, un petit programme Python open source (licence MIT), depuis la page GitHub de Goupil, et le range dans ~/.local/share/goupil/. Son empreinte est gravée dans cette extension, signée par Mozilla : Claude Code la vérifie avant de lancer quoi que ce soit, et un fichier modifié est refusé. Ailleurs, seules de petites déclarations sont écrites : pour chaque Firefox où Goupil est installé, et pour chaque client Claude (Claude Code, Claude Desktop). Pas de mot de passe administrateur. Aucun port ouvert sur le réseau : quand Firefox ne peut pas lancer le pont (Flatpak, Snap) ou n'est pas encore ouvert, Claude ouvre un port sur la boucle locale (127.0.0.1, joignable depuis cet ordinateur uniquement) tant qu'il tourne, et le secret de l'appairage est gardé dans ~/.config/goupil/.",
    copier: "Copier le prompt", copie: "Copié ✔ — colle-le dans Claude.",
    voirPrompt: "Voir le prompt avant de le copier",
    manuel: "Tu préfères le faire toi-même ? Les mêmes commandes, à la main, sont dans le README (GitHub).",
    autreSysteme: "macOS : pas encore pris en charge, ça arrive. Goupil fonctionne aujourd'hui sous Linux et Windows.",
    etape3Win: "Clique « Autoriser » dans la fenêtre Goupil qui s'ouvre, accepte la lecture des pages quand Firefox la demande, puis relance Claude.",
    transparenceWin: "Ce que ça installe : Claude Code télécharge goupil.py, un petit programme Python open source (licence MIT), depuis la page GitHub de Goupil, et le range dans %LOCALAPPDATA%\\Goupil\\, avec tout le reste de Goupil (un lanceur, une déclaration, les secrets). Son empreinte est gravée dans cette extension, signée par Mozilla : Claude Code la vérifie avant de lancer quoi que ce soit, et un fichier modifié est refusé. Ailleurs, seules de petites déclarations sont écrites : une clé du registre (HKEY_CURRENT_USER) pour Firefox, et une entrée pour chaque client Claude (Claude Code, Claude Desktop). Pas de droits administrateur. Aucun port ouvert sur le réseau : Claude et Firefox se parlent sur la boucle locale (127.0.0.1, joignable depuis cet ordinateur uniquement), avec une clé neuve à chaque lancement que seul ton compte Windows peut lire. Si Firefox ne peut pas lancer le pont (Firefox du Microsoft Store), Claude passe par la même boucle locale avec un appairage par codes, dont le secret est gardé dans ce dossier (fichier « boucle »). Python 3 est nécessaire (python.org).",
    revoquer: "Retirer l'accès de Claude", revoque: "Accès retiré : Claude devra redemander ton accord.",
    revoqueImpossible: "Pont non connecté : rien à retirer pour l'instant.",
    lecture: "Lecture des pages",
    collecteOui: "✔ Accordée : Claude peut lire les pages du groupe « Claude » et savoir où il navigue.",
    collecteNon: "✘ Pas accordée : Claude ne peut rien faire dans Firefox.",
    accorderCollecte: "Accorder",
    retraitCollecte: "Pour la retirer : Modules complémentaires → Goupil → Permissions et données.",
    sites: "Sites interdits",
    sitesAide: "Un domaine par ligne (sous-domaines compris). Goupil n'y lit rien et n'y fait rien, même si l'onglet est dans le groupe « Claude ». Idéal pour la banque, les impôts, le gestionnaire de mots de passe…",
    ouverture: "Où Claude ouvre ses onglets",
    ouvertureCourante: "Dans ma fenêtre Firefox, en arrière-plan (groupe « Claude » replié)",
    ouvertureReduite: "Dans une fenêtre à part, réduite",
    ouvertureVisible: "Dans une fenêtre à part, laissée ouverte",
    ouvertureAide: "Claude ne met jamais ses onglets devant toi. Une fenêtre à part peut quand même prendre le focus en s'ouvrant : sous Wayland, c'est le bureau qui décide. Sans fenêtre ordinaire ouverte (seulement des fenêtres privées), Claude ouvre une fenêtre à part, réduite. Le réglage vaut pour le prochain groupe « Claude » créé.",
    majAuto: "Mettre à jour le pont tout seul quand l'extension change (il télécharge sa nouvelle version sur GitHub, qui voit alors ton adresse IP ; empreinte vérifiée)",
    general: "Général", pause: "En pause (Claude ne peut plus piloter Firefox)",
    enregistrer: "Enregistrer", enregistre: "Enregistré ✔",
    etatOn: "● Prêt : Claude peut piloter les onglets du groupe « Claude ».",
    parBoucle: " (par la boucle locale)",
    etatPause: "● En pause.",
    etatOff: "● Pas encore relié à Claude : voir « Connexion à Claude » ci-dessous.",
    etatAttente: "● Appairé avec Claude, en attente : aucun Claude n'utilise Goupil en ce moment (il se branchera tout seul à sa prochaine action dans Firefox).",
    etatRefaire: "● Le pont doit être mis à jour, et il ne le fera pas tout seul (pont d'avant la 0.6.0, ou mise à jour automatique décochée). Clique « Refaire la connexion », colle le prompt dans Claude et suis-le (codes d'appairage si on te les demande) : en quelques secondes, le pont est neuf.",
    etatPublication: "● Le pont a refusé la nouvelle version publiée : elle ne correspond pas à l'empreinte de l'extension. Ce n'est pas de ton fait : signale-le sur https://github.com/Skollforge/goupil/issues. Goupil continue de marcher avec le pont actuel.",
    refaire: "Refaire la connexion (copier le prompt)",
    etatMaj: "● Le pont doit être mis à jour. À partir de la 0.6.0, il le fait tout seul si la case « Mettre à jour le pont tout seul » est cochée (effet immédiat avec un Firefox ordinaire, au prochain lancement de Claude avec un Firefox Flatpak ou Snap). Sinon (pont plus ancien, case décochée, installé par un gestionnaire de paquets), refais la connexion ci-dessous : même prompt, il remplace l'ancien.",
    etatOccupe: "● Un autre Firefox (ou un autre profil) utilise déjà le pont : ferme-le pour utiliser celui-ci.",
    etatAppairer: "● Claude est là, par la boucle locale : demande-lui une action dans Firefox, puis tape dans la fenêtre « Goupil » le code que Claude affiche, et donne-lui en retour celui de Firefox.",
    aproposIntro: "Goupil laisse Claude piloter ton Firefox de tous les jours, à travers un petit programme local, le pont. Rien n'est envoyé au projet ; ce que Claude lit part chez le fournisseur de l'IA par ton propre client Claude.",
    version: "Version", auteur: "Auteur", licence: "Licence", code: "Code source", soutien: "Soutenir le projet",
    credits: "Le pont n'utilise que la bibliothèque standard de Python. Icônes : Skollforge.",
    nonAffilie: "Projet indépendant, non affilié à Anthropic ni à Mozilla. Extension signée par Mozilla.",
    badge: "Le badge de l'icône",
    badgeOn: "prêt : Claude peut agir", badgeOff: "pas encore relié à Claude (ou Firefox n'a pas pu lancer le pont)",
    badgePause: "en pause (clic sur l'icône pour reprendre)",
    badgeMaj: "le pont installé n'est pas celui qu'attend l'extension",
    badgeOccupe: "un autre Firefox utilise déjà le pont",
    badgeAppairer: "Claude est là (boucle locale), appairage à faire",
    fonctionnement: "Fonctionnement",
    fonctionnementTexte: "Firefox lance lui-même goupil.py (« native messaging ») et l'arrête en se fermant. Claude le joint par une prise privée, dans un dossier que seul ton compte peut ouvrir. Firefox en Flatpak ou en Snap : c'est Claude qui ouvre une porte sur la boucle locale (127.0.0.1, joignable seulement depuis cet ordinateur) ; la première fois, tu tapes dans Firefox le code affiché par Claude, puis tu donnes à Claude celui affiché par Firefox (vérifie que cette fenêtre est bien celle de Firefox). Aucun serveur, aucune donnée envoyée au projet.",
    securite: "Sécurité",
    securiteTexte: "Claude n'agit que dans le groupe d'onglets « Claude », jamais sur les sites interdits, et n'écrit jamais dans un champ de mot de passe. Aucun code venu de l'extérieur n'est exécuté. Un clic sur l'icône met tout en pause (pendant un appairage, il ramène sa fenêtre : refuse-le là). Le contenu des pages que Claude lit part chez le fournisseur de l'IA par ton propre client Claude, comme si tu l'y collais toi-même.",
    depannage: "Dépannage",
    empreinte: "Pont attendu : goupil.py {v}, SHA-256 {s}",
  },
  en: {
    ongletParametres: "Settings", ongletApropos: "About", ongletInfos: "Info",
    connexion: "Connect to Claude",
    connexionAide: "Only once, in three steps:",
    etape1: "Click “Copy the prompt” below.",
    etape2: "Paste it into Claude Code (or the Code tab of Claude Desktop) and let it work.",
    etape3: "Click “Allow” in the Goupil window that opens (Snap Firefox: first in the system window), accept page reading when Firefox asks, then restart Claude.",
    transparence: "What this installs: Claude Code downloads goupil.py, a small open source Python program (MIT license), from Goupil's GitHub page, and puts it in ~/.local/share/goupil/. Its fingerprint is built into this extension, which is signed by Mozilla: Claude Code checks it before running anything, and a modified file is refused. Elsewhere, only small declarations are written: for each Firefox where Goupil is installed, and for each Claude client (Claude Code, Claude Desktop). No administrator password. No port opened on the network: when Firefox cannot start the bridge (Flatpak, Snap) or is not open yet, Claude opens a port on the local loopback (127.0.0.1, reachable from this computer only) while it runs, and the pairing secret is kept in ~/.config/goupil/.",
    copier: "Copy the prompt", copie: "Copied ✔ — paste it into Claude.",
    voirPrompt: "See the prompt before copying it",
    manuel: "Prefer doing it yourself? The same commands, by hand, are in the README (GitHub).",
    autreSysteme: "macOS: not supported yet, coming soon. Goupil works on Linux and Windows today.",
    etape3Win: "Click “Allow” in the Goupil window that opens, accept page reading when Firefox asks for it, then restart Claude.",
    transparenceWin: "What this installs: Claude Code downloads goupil.py, a small open source Python program (MIT license), from Goupil's GitHub page, and puts it in %LOCALAPPDATA%\\Goupil\\, with everything else Goupil needs (a launcher, a declaration, the secrets). Its fingerprint is built into this extension, which is signed by Mozilla: Claude Code checks it before running anything, and a modified file is refused. Elsewhere, only small declarations are written: a registry key (HKEY_CURRENT_USER) for Firefox, and an entry for each Claude client (Claude Code, Claude Desktop). No administrator rights. No port opened on the network: Claude and Firefox talk over the local loopback (127.0.0.1, reachable from this computer only), with a fresh key at each launch that only your Windows account can read. If Firefox cannot start the bridge (Microsoft Store Firefox), Claude uses the same local loopback with a pairing by codes, whose secret is kept in that folder (file “boucle”). Python 3 is required (python.org).",
    revoquer: "Remove Claude's access", revoque: "Access removed: Claude will have to ask again.",
    revoqueImpossible: "Bridge not connected: nothing to remove right now.",
    lecture: "Page reading",
    collecteOui: "✔ Granted: Claude can read the pages of the “Claude” group and know where it browses.",
    collecteNon: "✘ Not granted: Claude cannot do anything in Firefox.",
    accorderCollecte: "Grant",
    retraitCollecte: "To withdraw it: Add-ons → Goupil → Permissions and data.",
    sites: "Blocked sites",
    sitesAide: "One domain per line (subdomains included). Goupil reads nothing and does nothing there, even if the tab is in the “Claude” group. Ideal for your bank, taxes, password manager…",
    ouverture: "Where Claude opens its tabs",
    ouvertureCourante: "In my Firefox window, in the background (“Claude” group collapsed)",
    ouvertureReduite: "In a separate window, minimized",
    ouvertureVisible: "In a separate window, left open",
    ouvertureAide: "Claude never brings its tabs in front of you. A separate window may still take focus when it opens: on Wayland, the desktop decides. With no regular window open (only private ones), Claude opens a separate, minimized window. The setting applies to the next “Claude” group created.",
    majAuto: "Update the bridge by itself when the extension changes (it downloads its new version from GitHub, which then sees your IP address; fingerprint checked)",
    general: "General", pause: "Paused (Claude can no longer drive Firefox)",
    enregistrer: "Save", enregistre: "Saved ✔",
    etatOn: "● Ready: Claude can drive the tabs of the “Claude” group.",
    parBoucle: " (through the local loopback)",
    etatPause: "● Paused.",
    etatOff: "● Not connected to Claude yet: see “Connect to Claude” below.",
    etatAttente: "● Paired with Claude, waiting: no Claude is using Goupil right now (it will connect by itself at its next Firefox action).",
    etatRefaire: "● The bridge needs an update and will not do it by itself (bridge older than 0.6.0, or automatic update unchecked). Click “Connect again”, paste the prompt into Claude and follow it (pairing codes if asked): within seconds, the bridge is new.",
    etatPublication: "● The bridge refused the newly published version: it does not match the extension's fingerprint. Not your fault: please report it at https://github.com/Skollforge/goupil/issues. Goupil keeps working with the current bridge.",
    refaire: "Connect again (copy the prompt)",
    etatMaj: "● The bridge needs an update. From 0.6.0 on, it does it by itself if “Update the bridge by itself” is checked (at once with a regular Firefox, at the next Claude start with a Flatpak or Snap Firefox). Otherwise (older bridge, box unchecked, installed by a package manager), connect again below: same prompt, it replaces the old one.",
    etatOccupe: "● Another Firefox (or profile) already uses the bridge: close it to use this one.",
    etatAppairer: "● Claude is here, through the local loopback: ask it for a Firefox action, then type in the “Goupil” window the code Claude shows, and give Claude back the one Firefox shows.",
    aproposIntro: "Goupil lets Claude drive your everyday Firefox through a small local program, the bridge. Nothing is sent to the project; what Claude reads goes to the AI provider through your own Claude client.",
    version: "Version", auteur: "Author", licence: "License", code: "Source code", soutien: "Support the project",
    credits: "The bridge only uses Python's standard library. Icons: Skollforge.",
    nonAffilie: "Independent project, not affiliated with Anthropic or Mozilla. Extension signed by Mozilla.",
    badge: "The icon badge",
    badgeOn: "ready: Claude can act", badgeOff: "not connected to Claude yet (or Firefox could not start the bridge)",
    badgePause: "paused (click the icon to resume)",
    badgeMaj: "the installed bridge is not the one this extension expects",
    badgeOccupe: "another Firefox already uses the bridge",
    badgeAppairer: "Claude is here (local loopback), pairing needed",
    fonctionnement: "How it works",
    fonctionnementTexte: "Firefox itself starts goupil.py (“native messaging”) and stops it when it closes. Claude reaches it through a private socket, in a folder only your account can open. Firefox as a Flatpak or Snap: Claude opens a door on the local loopback (127.0.0.1, reachable only from this computer); the first time, you type in Firefox the code Claude shows, then give Claude the one Firefox shows (check that this window really is Firefox's). No server, no data sent to the project.",
    securite: "Security",
    securiteTexte: "Claude only acts in the “Claude” tab group, never on blocked sites, and never types into a password field. No code from outside is ever executed. One click on the icon pauses everything (during a pairing, it brings its window back: refuse there). The content of pages Claude reads goes to the AI provider through your own Claude client, as if you had pasted it there yourself.",
    depannage: "Troubleshooting",
    empreinte: "Expected bridge: goupil.py {v}, SHA-256 {s}",
  },
};
const FR = (navigator.language || "").toLowerCase().startsWith("fr");
const T = FR ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = FR ? "fr" : "en";
for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t] ?? el.textContent;

const $ = (id) => document.getElementById(id);
const version = browser.runtime.getManifest().version;
$("version").textContent = "v" + version;
$("version2").textContent = version;
let SYSTEME = "linux";
$("prompt").textContent = prompt(FR, SYSTEME);
$("empreinte").textContent = T.empreinte.replace("{v}", GOUPIL_PY.version).replace("{s}", GOUPIL_PY.sha256);

// Linux et Windows ; macOS : pas encore
browser.runtime.getPlatformInfo().then(({ os }) => {
  SYSTEME = os;
  if (os === "win") {
    $("prompt").textContent = prompt(FR, SYSTEME);
    document.querySelector('[data-t="etape3"]').textContent = T.etape3Win;
    document.querySelector('[data-t="transparence"]').textContent = T.transparenceWin;
    $("depannageCommandes").textContent =
      'py "$env:LOCALAPPDATA\\Goupil\\goupil.py" etat\npy "$env:LOCALAPPDATA\\Goupil\\goupil.py" desinstaller';
  } else if (os !== "linux") {
    $("linux").hidden = true;
    $("autreSysteme").hidden = false;
  }
});

// --- Onglets -----------------------------------------------------------------
for (const bouton of document.querySelectorAll('[role="tab"]')) {
  bouton.addEventListener("click", () => {
    for (const b of document.querySelectorAll('[role="tab"]')) {
      const actif = b === bouton;
      b.setAttribute("aria-selected", String(actif));
      $(b.getAttribute("aria-controls")).hidden = !actif;
    }
  });
}

// --- État de la liaison --------------------------------------------------------
async function afficherEtat() {
  let e;
  try { e = await browser.runtime.sendMessage({ type: "etat" }); } catch { return; }
  const [texte, ok, refaire = false] = e.enPause ? [T.etatPause, false]
    : e.aAppairer ? [T.etatAppairer, false]
    : !e.connecte ? [e.appaire ? T.etatAttente : T.etatOff, false]
      : e.occupe ? [T.etatOccupe, false]
        : (plusRecenteOpt(e.versionPontAttendue, e.versionPont) || !e.versionPont) && e.majEchec
          ? [e.majEchec === "publication" ? T.etatPublication : T.etatRefaire, false, e.majEchec !== "publication"]
        : plusRecenteOpt(e.versionPontAttendue, e.versionPont) || !e.versionPont ? [T.etatMaj, false]
          : [T.etatOn + (e.boucle ? T.parBoucle : ""), true];
  $("etat").textContent = texte;
  $("etat").className = "etat " + (ok ? "ok" : "ko");
  $("refaire").hidden = !refaire;   // même cascade que le texte
  $("collecte").textContent = e.collecte ? T.collecteOui : T.collecteNon;
  $("accorderCollecte").hidden = !!e.collecte;
}

// « 0.10.0 » plus récente que « 0.9.2 » (même règle que background.js)
function plusRecenteOpt(a, b) {
  const pa = String(a).split(".").map(Number);
  const pb = String(b).split(".").map(Number);
  if (pa.some(Number.isNaN) || pb.some(Number.isNaN)) return false;
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0);
  }
  return false;
}

async function charger() {
  const r = await browser.storage.local.get(["pause", "sitesInterdits", "ouverture", "majAuto"]);
  $("pause").checked = !!r.pause;
  $("majAuto").checked = r.majAuto !== false;
  const choix = document.querySelector(`input[name=ouverture][value="${["courante", "reduite", "visible"].includes(r.ouverture) ? r.ouverture : "courante"}"]`);
  choix.checked = true;
  $("sites").value = (r.sitesInterdits || []).join("\n");
  afficherEtat();
}

// --- Connexion -------------------------------------------------------------------
// Mise à jour du pont ratée : même geste que « Copier le prompt », mis en avant
$("refaire").addEventListener("click", () => {
  $("copier").click();
  $("copier").scrollIntoView({ block: "center" });
});

$("copier").addEventListener("click", async () => {
  await navigator.clipboard.writeText(prompt(FR, SYSTEME));
  $("copie").textContent = T.copie;
  // Firefox réessaie aussitôt de lancer le pont (au lieu d'attendre 10 s)
  browser.runtime.sendMessage({ type: "reessayer" });
});

$("pourquoi").textContent = TEXTE_COLLECTE;
// Directement dans le clic : Firefox l'exige
$("accorderCollecte").addEventListener("click", () => demanderCollecte().then(afficherEtat));

$("revoquer").addEventListener("click", async () => {
  const fait = await browser.runtime.sendMessage({ type: "revoquer" });
  $("revoque").textContent = fait ? T.revoque : T.revoqueImpossible;
});

// --- Enregistrer ---------------------------------------------------------------
$("enregistrer").addEventListener("click", async () => {
  // Même forme que dans background.js : « https://*.banque.fr/x » → « banque.fr »
  const sitesInterdits = $("sites").value.split(/\s+/)
    .map((s) => s.trim().replace(/^[a-z]+:\/\//i, "").replace(/^\*\./, "").replace(/\/.*$/, ""))
    .map((s) => { try { return new URL("https://" + s).hostname.toLowerCase().replace(/\.$/, ""); } catch { return ""; } })
    .filter(Boolean);
  const ouverture = (document.querySelector("input[name=ouverture]:checked") || {}).value || "courante";
  await browser.storage.local.set({ pause: $("pause").checked, sitesInterdits, ouverture, majAuto: $("majAuto").checked });
  $("enregistre").textContent = T.enregistre;
  setTimeout(() => { $("enregistre").textContent = ""; afficherEtat(); }, 1500);
});

charger();
setInterval(afficherEtat, 3000);
