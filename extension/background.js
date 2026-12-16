// =============================================================================
//  background.js — page de fond (permanente) de Goupil
//
//  - lance le pont (goupil.py) par le « native messaging » de Firefox : c'est
//    Firefox qui démarre le programme déclaré pour Goupil, et lui seul. Pas
//    de port, pas de clé à coller : personne ne peut se faire passer pour le
//    pont ;
//  - à défaut (Firefox en Flatpak ou en Snap, qui ne peut pas lancer le
//    pont) : se branche à la « porte » que Claude ouvre sur 127.0.0.1, après
//    un appairage par deux codes tapés par l'utilisateur ;
//  - exécute les actions demandées par Claude à travers le pont : onglets,
//    navigation, captures d'écran, journal réseau ; délègue la lecture et les
//    actions dans la page à content.js ;
//  - ne laisse Claude agir que sur les onglets du groupe « Claude », hors
//    des sites interdits par l'utilisateur ;
//  - demande l'accord de l'utilisateur (fenêtre « Autoriser / Refuser »)
//    avant qu'un client Claude puisse s'en servir la première fois, et la
//    lecture des pages (collecte facultative de Firefox) : rien sans elle.
//
//  Aucun code reçu de l'extérieur n'est jamais exécuté : chaque action est
//  écrite ici ou dans content.js (règle de Mozilla, et sécurité).
// =============================================================================
"use strict";

const TITRE_GROUPE = "Claude";
const NOM_HOTE = "goupil";        // le nom déclaré à Firefox par « goupil.py installer »

// Taille maximale des captures renvoyées à Claude (au-delà, l'API les réduit
// de toute façon) : 1568 px sur le grand côté et ~1,15 mégapixel.
const COTE_MAX = 1568;
const PIXELS_MAX = 1.15e6;

// ---------------------------------------------------------------------------
//  Liaison avec le pont
// ---------------------------------------------------------------------------
let hote = null;              // liaison vers goupil.py : port natif, ou LienBoucle
let connecte = false;         // le pont a dit bonjour
let occupe = false;           // un autre Firefox (ou profil) tient déjà le pont
let aAppairer = false;        // branché à la boucle locale, mais pas encore appairé
let versionPont = "";
let enPause = false;
let delaiReconnexion = 2000;
let minuteurReconnexion = null;
let tentative = false;        // un essai de la boucle locale est en cours
let appaire = false;          // un secret de la boucle locale est enregistré (appairé avec Claude)
let natifSuspenduJusqua = 0;  // pont déclaré mais qui ne démarre pas (ou refusé par le système) : on le laisse tranquille
let echecsNatif = 0;          // … de plus en plus longtemps : 30 s, 1 min, 2 min, 4 min, puis 5 min au plus
let sitesInterdits = [];      // domaines où Goupil refuse d'agir

// Boucle locale (Firefox en Flatpak ou en Snap : il ne peut pas lancer le
// pont lui-même) : c'est Claude qui ouvre une porte sur 127.0.0.1, on s'y
// branche. Mêmes ports, même ordre que goupil.py.
const PORTS_BOUCLE = [47610, 47611, 47612, 47613];

const VERSION = browser.runtime.getManifest().version;
// Version du pont attendue (empreinte.js) : l'extension peut avancer sans que le pont change
const VERSION_PONT = GOUPIL_PY.version;

function majBadge() {
  const [texte, couleur, titre] = enPause
    ? ["II", "#b58900", "Goupil : en pause (clic pour reprendre)"]
    : fenetreAppairage() !== null
      ? ["?", "#1565c0", "Goupil : appairage en cours (clic pour afficher sa fenêtre)"]
    : aAppairer
      ? ["?", "#1565c0", "Goupil : Claude est là, appairage à faire (demande-lui une action dans Firefox)"]
      : !connecte
      ? ["OFF", "#9e9e9e", appaire
        ? "Goupil : appairé, en attente de Claude (aucun Claude n'utilise Goupil en ce moment)"
        : "Goupil : pas encore relié à Claude (voir les options de l'extension)"]
      : occupe
        ? ["2×", "#c62828", "Goupil : un autre Firefox utilise déjà le pont"]
        : majEchec && (plusRecente(VERSION_PONT, versionPont) || !versionPont)
          ? ["!", "#c62828", majEchec === "publication"
            ? "Goupil : la nouvelle version du pont publiée ne correspond pas à l'extension (voir les options)"
            : "Goupil : le pont doit être mis à jour : ouvre les options et clique « Refaire la connexion »"]
        : plusRecente(VERSION_PONT, versionPont) || !versionPont
          ? ["MAJ", "#e65100", "Goupil : le pont doit être mis à jour (voir les options)"]
          : ["ON", "#2e7d32", "Goupil : prêt pour Claude (clic pour mettre en pause)"];
  browser.browserAction.setBadgeText({ text: texte });
  browser.browserAction.setBadgeBackgroundColor({ color: couleur });
  browser.browserAction.setTitle({ title: titre });
}

function connecter() {
  clearTimeout(minuteurReconnexion);
  if (enPause || hote || tentative) return;
  if (Date.now() < natifSuspenduJusqua) {
    essayerBoucle();
    return;
  }
  // 1. Trajet direct : Firefox lance goupil.py s'il est déclaré. Sinon (pont
  //    pas installé, ou Firefox en Flatpak/Snap qui ne voit pas la
  //    déclaration) la liaison se coupe aussitôt : on passe à la boucle locale.
  const port = browser.runtime.connectNative(NOM_HOTE);
  let aDitBonjour = false;
  hote = port;
  port.onMessage.addListener((message) => {
    if (message && message.type === "bonjour") {
      aDitBonjour = true;
      echecsNatif = 0;
    }
    recevoir(port, message);
  });
  port.onDisconnect.addListener(() => {
    if (hote === port) hote = null;
    connecte = false;
    occupe = false;
    majBadge();
    if (enPause) return;
    if (aDitBonjour) {         // le pont a marché puis s'est arrêté : on le relance
      planifierReconnexion();
      return;
    }
    // Pont déclaré mais qui s'arrête aussitôt (Python disparu…), ou lancement
    // refusé par le système (portail du Snap) : on espace les essais, pour ne
    // pas lancer Python sans fin, sans attendre 5 min la première fois (le
    // refus du système peut avoir été levé entre-temps)
    const pasInstalle = /No such native application/i.test(String(port.error && port.error.message));
    if (!pasInstalle) {
      natifSuspenduJusqua = Date.now() + Math.min(30000 * 2 ** echecsNatif, 300000);
      echecsNatif += 1;
    }
    essayerBoucle();
  });
}

// 2. Boucle locale : on frappe à chaque porte ouverte, dans l'ordre. On
//    garde la première qui PROUVE avoir notre secret ; à défaut, la première
//    qui propose un appairage (protégé par les deux codes).
async function essayerBoucle() {
  if (enPause || hote || tentative) return;
  tentative = true;
  let candidat = null;
  try {
    const cle = await lireCleBoucle();
    // D'abord un simple fetch sur chaque port, en parallèle : un port fermé
    // échoue tout de suite, sans erreur rouge dans la console, et sans la
    // retenue que Firefox impose aux WebSocket qui échouent souvent vers une
    // même adresse (de plus en plus longue, ce qui retardait le branchement)
    const ouverts = (await Promise.all(PORTS_BOUCLE.map(porteOuverte))).filter((p) => p);
    for (const port of ouverts) {
      const r = await brancherBoucle(port, cle);
      if (!r) continue;
      if (r.reconnu) {
        if (candidat) candidat.disconnect();
        candidat = null;
        if (enPause || hote) r.lien.disconnect();
        else adopter(r.lien, true);
        return;
      }
      if (candidat) r.lien.disconnect();
      else candidat = r.lien;
    }
  } finally {
    tentative = false;
  }
  if (candidat && !enPause && !hote) adopter(candidat, false);
  else {
    if (candidat) candidat.disconnect();
    planifierReconnexion();
  }
}

// Quelqu'un écoute-t-il sur ce port ? (La porte répond 204 à un simple GET.)
async function porteOuverte(port) {
  try {
    await fetch(`http://127.0.0.1:${port}/`, { cache: "no-store", credentials: "omit",
      redirect: "error", signal: AbortSignal.timeout(3000) });
    return port;
  } catch {
    return null;
  }
}

// Une porte : bonjour, puis défi-réponse. La porte prouve d'abord qu'elle a
// le secret, pour CE port (un relais posé sur un autre port est démasqué) ;
// si elle ne le prouve pas (porte d'un autre appairage, programme qui
// squatte le port), on ne prouve rien en retour et elle peut seulement
// proposer un appairage. Aucune action n'est jamais acceptée d'elle.
function brancherBoucle(port, cle) {
  return new Promise((resoudre) => {
    let ws;
    try {
      ws = new WebSocket(`ws://127.0.0.1:${port}/`);
    } catch {
      resoudre(null);
      return;
    }
    const alea = hex(crypto.getRandomValues(new Uint8Array(16)));
    let fini = false;
    let reconnue = false;   // la porte a prouvé avoir notre secret
    const conclure = (resultat) => {
      if (fini) return;
      fini = true;
      clearTimeout(minuteur);
      if (resultat) {
        resultat.lien = new LienBoucle(ws, resultat.premier);
      } else {
        try { ws.close(); } catch { /* déjà fermée */ }
      }
      resoudre(resultat);
    };
    const minuteur = setTimeout(() => conclure(null), 4000);
    ws.onopen = () => ws.send(JSON.stringify({ type: "bonjour", alea }));
    ws.onerror = () => conclure(null);
    ws.onclose = () => conclure(null);
    ws.onmessage = async (evenement) => {
      let m;
      try { m = JSON.parse(evenement.data); } catch { conclure(null); return; }
      if (!m || typeof m !== "object") { conclure(null); return; }
      if (m.type === "defi") {
        const attendue = cle ? await hmacHex(cle, `porte>firefox|${port}|${alea}|${m.alea}`) : "";
        reconnue = !!cle && egal(attendue, String(m.preuve));
        ws.send(JSON.stringify({ type: "preuve",
          preuve: reconnue ? await hmacHex(cle, `firefox>porte|${port}|${alea}|${m.alea}`) : null }));
      } else if (m.type === "bonjour") {
        // « bonjour » sans preuve de la porte : on ne la croit pas sur parole
        conclure(reconnue ? { reconnu: true, premier: m } : null);
      } else if (m.type === "non-appaire") {
        conclure({ reconnu: false, premier: m });
      } else {
        conclure(null);
      }
    };
  });
}

// Une liaison WebSocket habillée comme un port natif (postMessage,
// onMessage, onDisconnect, disconnect) : le reste du code ne voit pas la
// différence.
class LienBoucle {
  constructor(ws, premier) {
    this.ws = ws;
    this.premier = premier;
    this.error = null;
    this.ferme = false;
    const ecouteurs = [];
    const fins = [];
    // Messages arrivés avant qu'on écoute (pendant qu'on essaie les autres
    // ports, Claude peut déjà lancer l'appairage) : gardés, puis remis
    let enAttente = [];
    this.onMessage = {
      addListener: (f) => {
        ecouteurs.push(f);
        const anciens = enAttente;
        enAttente = [];
        for (const m of anciens) f(m);
      },
    };
    this.onDisconnect = { addListener: (f) => fins.push(f) };
    ws.onmessage = (evenement) => {
      let m;
      try { m = JSON.parse(evenement.data); } catch { return; }
      if (!ecouteurs.length) enAttente.push(m);
      for (const f of ecouteurs) f(m);
    };
    ws.onerror = () => {};
    ws.onclose = () => {
      if (this.ferme) return;
      this.ferme = true;
      for (const f of fins) f(this);
    };
  }

  postMessage(message) {
    if (this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(message));
  }

  // Comme un port natif : fermer de notre côté ne déclenche pas onDisconnect
  disconnect() {
    this.ferme = true;
    clearInterval(this.minuteur);
    try { this.ws.close(); } catch { /* déjà fermée */ }
  }
}

function adopter(lien, reconnu) {
  hote = lien;
  if (reconnu) {
    lien.onMessage.addListener((message) => recevoir(lien, message));
  } else {
    // Pas appairé : seul l'appairage passe, aucune action n'est exécutée
    aAppairer = true;
    lien.onMessage.addListener((message) => recevoirAppairage(lien, message));
    // Toutes les 30 s (hors appairage en cours), on refait le tour des
    // portes : une autre, qui nous reconnaît, a pu s'ouvrir entre-temps
    lien.minuteur = setInterval(() => {
      if (hote === lien && !appairage) relancer(lien);
    }, 30000);
  }
  lien.onDisconnect.addListener(() => {
    clearInterval(lien.minuteur);
    if (hote !== lien) return;
    hote = null;
    connecte = false;
    aAppairer = false;
    if (appairage && appairage.lien === lien) finirAppairage(appairage);
    majBadge();
    planifierReconnexion();
  });
  if (reconnu) recevoir(lien, lien.premier);   // son « bonjour »
  majBadge();
}

// Ferme une liaison de la boucle et refait le tour des portes tout de suite
function relancer(lien) {
  clearInterval(lien.minuteur);
  if (appairage && appairage.lien === lien) finirAppairage(appairage);
  if (hote === lien) {
    hote = null;
    connecte = false;
    aAppairer = false;
    majBadge();
  }
  lien.disconnect();
  delaiReconnexion = 500;
  planifierReconnexion();
}

// ---------------------------------------------------------------------------
//  Appairage (boucle locale), même calcul que goupil.py :
//    1. Claude envoie un engagement (empreinte de sa clé publique et d'un aléa) ;
//    2. on répond avec notre clé publique X25519 et notre aléa ;
//    3. Claude dévoile sa clé et son aléa : on vérifie l'engagement. Deux
//       codes à 6 chiffres sont tirés de l'échange, des deux côtés ;
//    4. l'utilisateur TAPE dans notre fenêtre le code affiché par Claude :
//       bon code = c'est bien Claude, sans personne entre nous. On le prouve
//       à Claude (« appairage4 ») et on affiche NOTRE code ;
//    5. l'utilisateur le donne à Claude, qui enregistre le secret et répond
//       « appairage-fini » : on l'enregistre à notre tour.
//  Un intermédiaire aurait un échange différent de chaque côté, donc
//  d'autres codes (1 chance sur un million par essai, 3 essais).
// ---------------------------------------------------------------------------
const DELAI_APPAIRAGE = 300000;   // 5 minutes pour taper les deux codes
const ESSAIS_CODE = 3;
let appairage = null;   // { lien, engagement, paire, cle, alea, codeClaude, codeFirefox, secret, trace, … }
let appairageBloqueJusqua = 0;   // après un abandon : pas de nouvelle fenêtre tout de suite
let abandons = 0;                // abandons de suite : la pause s'allonge (20 s, 1 min, 5 min…)

function codeDe(empreinte) {
  const nombre = new DataView(empreinte.buffer).getUint32(0) % 1000000;
  return `${String(Math.floor(nombre / 1000)).padStart(3, "0")} ${String(nombre % 1000).padStart(3, "0")}`;
}

// Arrête l'appairage : prévient Claude si besoin, ferme la fenêtre
function finirAppairage(a, message = null) {
  if (appairage !== a) return;
  appairage = null;
  clearTimeout(a.minuteur);
  if (a.reussi) {
    abandons = 0;
  } else {
    appairageBloqueJusqua = Date.now() + [20000, 60000, 300000, 900000][Math.min(abandons, 3)];
    abandons += 1;
  }
  if (message && hote === a.lien) a.lien.postMessage(message);
  if (a.fenetreId !== null && a.fenetreId !== undefined) browser.windows.remove(a.fenetreId).catch(() => {});
  majBadge();
}

async function recevoirAppairage(lien, m) {
  if (!m || hote !== lien) return;
  if (m.type === "appairage1") {
    if (appairage || !/^[0-9a-f]{64}$/.test(String(m.engagement))) return;   // un seul à la fois
    if (Date.now() < appairageBloqueJusqua) {
      lien.postMessage({ type: "appairage-refus" });
      return;
    }
    const a = { lien, engagement: m.engagement, fenetreId: null };
    appairage = a;
    majBadge();
    a.minuteur = setTimeout(() => finirAppairage(a, { type: "appairage-refus" }), 30000);
    a.paire = await crypto.subtle.generateKey({ name: "X25519" }, false, ["deriveBits"]);
    a.cle = new Uint8Array(await crypto.subtle.exportKey("raw", a.paire.publicKey));
    a.alea = crypto.getRandomValues(new Uint8Array(16));
    if (appairage === a) lien.postMessage({ type: "appairage2", cle: hex(a.cle), alea: hex(a.alea) });
  } else if (m.type === "appairage3" && appairage && appairage.lien === lien && !appairage.codeClaude) {
    const a = appairage;
    clearTimeout(a.minuteur);
    try {
      const cleClaude = deHex(String(m.cle));
      const aleaClaude = deHex(String(m.alea));
      if (cleClaude.length !== 32 || aleaClaude.length !== 16
          || !egal(hex(await sha256(concat(cleClaude, aleaClaude))), a.engagement)) {
        throw new Error("engagement non tenu");
      }
      const publique = await crypto.subtle.importKey("raw", cleClaude, { name: "X25519" }, false, []);
      // deriveBits refuse de lui-même un secret nul (point de faible ordre)
      const partage = new Uint8Array(await crypto.subtle.deriveBits(
        { name: "X25519", public: publique }, a.paire.privateKey, 256));
      a.trace = concat(cleClaude, a.cle, aleaClaude, a.alea);
      a.codeClaude = codeDe(await sha256(concat(utf8("goupil-code-claude"), a.trace)));
      a.codeFirefox = codeDe(await sha256(concat(utf8("goupil-code-firefox"), a.trace)));
      a.secret = await hmac(partage, concat(utf8("goupil-cle"), a.trace));
    } catch {
      finirAppairage(a, { type: "appairage-refus" });
      return;
    }
    if (appairage !== a) return;
    a.essais = ESSAIS_CODE;
    a.minuteur = setTimeout(() => finirAppairage(a, { type: "appairage-refus" }), DELAI_APPAIRAGE);
    try {
      await ouvrirFenetreAppairage(a);
      majBadge();   // « clic pour afficher sa fenêtre »
    } catch {
      finirAppairage(a, { type: "appairage-refus" });   // impossible d'afficher la fenêtre
    }
  } else if (m.type === "appairage-fini" && appairage && appairage.lien === lien && appairage.confirme) {
    const a = appairage;
    a.reussi = true;
    await browser.storage.local.set({ cleBoucle: hex(a.secret) });
    appaire = true;
    finirAppairage(a);
    relancer(lien);   // on se rebranche, cette fois reconnus
  } else if (m.type === "appairage-refus" && appairage && appairage.lien === lien) {
    finirAppairage(appairage);   // Claude abandonne (code faux, délai dépassé)
  }
}

// La fenêtre « Appairage » (appairer.html) : l'utilisateur y tape le code de
// Claude. (« let » : les tests la remplacent pour taper à ta place.)
let ouvrirFenetreAppairage = async (a) => {
  const fenetre = await browser.windows.create({
    // Au premier plan seulement la première fois : des fenêtres qui volent
    // le focus en boucle habitueraient à taper sans lire
    url: browser.runtime.getURL("appairer.html"), type: "popup", width: 520, height: 620, focused: abandons === 0,
  });
  a.fenetreId = fenetre.id;
  if (appairage !== a) browser.windows.remove(fenetre.id).catch(() => {});
};

// La fenêtre de l'appairage en cours, ou null (pas d'appairage, ou fenêtre
// pas encore ouverte)
function fenetreAppairage() {
  return appairage && appairage.fenetreId !== null && appairage.fenetreId !== undefined
    ? appairage.fenetreId : null;
}

// Le code de Claude, tapé par l'utilisateur. Bon : on le prouve à Claude et
// on renvoie notre propre code, à lui donner.
async function saisirCodeClaude(a, code) {
  if (appairage !== a || a.confirme || !a.codeClaude) return { ok: false, reste: 0 };
  const chiffres = String(code).replace(/\D/g, "").slice(0, 12);
  if (!egal(chiffres, a.codeClaude.replace(" ", ""))) {
    a.essais -= 1;
    if (a.essais <= 0) finirAppairage(a, { type: "appairage-refus" });
    return { ok: false, reste: Math.max(a.essais, 0) };
  }
  a.confirme = true;
  a.lien.postMessage({ type: "appairage4", preuve: await hmacHex(a.secret, `confirme|${hex(a.trace)}`) });
  return { ok: true, codeFirefox: a.codeFirefox };
}

// Petits outils : octets, hexadécimal, SHA-256, HMAC, comparaison
function hex(octets) {
  return Array.from(octets, (o) => o.toString(16).padStart(2, "0")).join("");
}

function deHex(texte) {
  if (!/^(?:[0-9a-f]{2})*$/.test(texte)) return new Uint8Array(0);
  return Uint8Array.from(texte.match(/../g) || [], (h) => parseInt(h, 16));
}

function utf8(texte) {
  return new TextEncoder().encode(texte);
}

function concat(...morceaux) {
  const tout = new Uint8Array(morceaux.reduce((n, m) => n + m.length, 0));
  let i = 0;
  for (const m of morceaux) {
    tout.set(m, i);
    i += m.length;
  }
  return tout;
}

async function sha256(octets) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", octets));
}

async function hmac(cle, octets) {
  const k = await crypto.subtle.importKey("raw", cle, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, octets));
}

async function hmacHex(cle, texte) {
  return hex(await hmac(cle, utf8(texte)));
}

// Comparaison à temps constant (même longueur attendue)
function egal(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let difference = 0;
  for (let i = 0; i < a.length; i++) difference |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return difference === 0;
}

async function lireCleBoucle() {
  const { cleBoucle } = await browser.storage.local.get("cleBoucle");
  const valide = typeof cleBoucle === "string" && /^[0-9a-f]{64}$/.test(cleBoucle);
  if (appaire !== valide) {
    appaire = valide;
    majBadge();
  }
  return valide ? deHex(cleBoucle) : null;
}

function planifierReconnexion(delaiMax = 10000) {
  if (enPause) return;
  clearTimeout(minuteurReconnexion);
  minuteurReconnexion = setTimeout(connecter, delaiReconnexion);
  delaiReconnexion = Math.min(delaiReconnexion * 2, delaiMax); // 2 s, 4 s, 8 s… jusqu'au maximum
}

function deconnecter() {
  clearTimeout(minuteurReconnexion);
  if (hote) {
    const port = hote;
    hote = null;
    port.disconnect(); // Firefox arrête alors goupil.py (ou la porte nous oublie)
  }
  connecte = false;
  aAppairer = false;
  if (appairage) finirAppairage(appairage);
  majBadge();
}

// « 0.10.0 » plus récente que « 0.9.2 » (comparaison nombre par nombre)
function plusRecente(a, b) {
  const pa = String(a).split(".").map(Number);
  const pb = String(b).split(".").map(Number);
  if (pb.some(Number.isNaN) || pa.some(Number.isNaN)) return false;
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0);
  }
  return false;
}

function recevoir(port, message) {
  if (!message || typeof message !== "object") return;
  if (message.type === "bonjour") {
    connecte = true;
    occupe = !!message.occupe;
    versionPont = String(message.version || "");
    // Pont plus ancien qui ne se mettra pas à jour tout seul : on le dit
    // tout de suite (badge « ! », bouton « Refaire la connexion »)
    if (!plusRecente(VERSION_PONT, versionPont)) majEchec = "";
    else if (plusRecente(PONT_AUTO, versionPont)) majEchec = "ancien";
    else if (!majAuto) majEchec = "desactivee";
    delaiReconnexion = 2000;
    majBadge();
    // Pont plus ancien que celui que cette extension attend : il se met à
    // jour lui-même (à partir de la 0.6.0), avec l'adresse et l'empreinte
    // épinglées dans l'extension signée. Il vérifie tout, puis s'arrête pour
    // être relancé (par Firefox ou par Claude) avec la nouvelle version.
    if (majAuto && plusRecente(VERSION_PONT, versionPont)) {
      port.postMessage({ type: "mettre-a-jour", version: GOUPIL_PY.version, sha256: GOUPIL_PY.sha256, url: GOUPIL_PY.url });
    }
  } else if (message.type === "maj-echec") {
    // Le pont n'a pas pu se mettre à jour : l'utilisateur refait la connexion
    // (le prompt réinstalle le pont, l'appairage se refait si besoin)
    majEchec = message.raison === "publication" ? "publication" : "";
    majBadge();
  } else if (message.type === "accord") {
    demanderAccord().then((accepte) => {
      if (hote === port) port.postMessage({ type: "accord", accepte });
    });
  } else if (typeof message.id === "number") {
    traiter(port, message);
  }
}

async function traiter(port, requete) {
  const { id, method, params = {} } = requete;
  let reponse;
  try {
    const action = ACTIONS[method];
    if (!action) throw new Error(`Méthode inconnue : ${method}`);
    // Tous les outils renvoient une adresse, un titre ou le contenu d'une
    // page : rien sans la lecture des pages accordée (vérifiée à chaque
    // action, pour qu'un retrait dans about:addons compte tout de suite)
    if (!(await collecteAccordee())) {
      ouvrirFenetreCollecte();
      throw new Error("La lecture des pages n'est pas accordée dans Firefox. Demande à l'utilisateur de "
        + "l'accorder : bouton « Accorder » dans la fenêtre « Goupil » de Firefox, ou dans les options de "
        + "Goupil (Lecture des pages). Puis réessaie.");
    }
    if (fenetreCollecte !== null && fenetreCollecte !== -1) {
      // Accordée ailleurs (options, about:addons) : la fenêtre n'a plus lieu d'être
      browser.windows.remove(fenetreCollecte).catch(() => {});
    }
    reponse = { id, result: await action(params) };
  } catch (e) {
    reponse = { id, error: (e && e.message) || String(e) };
  }
  if (hote === port) port.postMessage(reponse);
}

// ---------------------------------------------------------------------------
//  Accord de l'utilisateur (trajet direct) : une petite fenêtre « Autoriser /
//  Refuser », ouverte quand un client Claude se présente pour la première
//  fois. (« let » : les tests remplacent cette fonction pour répondre à ta place.)
// ---------------------------------------------------------------------------
const DELAI_ACCORD = 120000;   // comme le pont : 2 minutes pour répondre
let accordEnCours = null;      // { promesse, conclure, fenetreId }

let demanderAccord = async () => {
  if (accordEnCours) return accordEnCours.promesse;
  let resoudre;
  const promesse = new Promise((r) => { resoudre = r; });
  const demande = { promesse, fenetreId: null };
  demande.conclure = (accepte) => {
    if (accordEnCours !== demande) return;
    accordEnCours = null;
    clearTimeout(demande.minuteur);
    resoudre(accepte);
    if (demande.fenetreId !== null) browser.windows.remove(demande.fenetreId).catch(() => {});
  };
  demande.minuteur = setTimeout(() => demande.conclure(false), DELAI_ACCORD);
  accordEnCours = demande;
  // Fenêtre visible et au premier plan : l'utilisateur doit la voir
  try {
    const fenetre = await browser.windows.create({
      url: browser.runtime.getURL("autoriser.html"), type: "popup", width: 500, height: 420, focused: true,
    });
    demande.fenetreId = fenetre.id;
    if (accordEnCours !== demande) browser.windows.remove(fenetre.id).catch(() => {});
  } catch {
    demande.conclure(false); // impossible d'afficher la question : on refuse
  }
  return promesse;
};

// ---------------------------------------------------------------------------
//  Lecture des pages (collecte facultative, voir donnees.js). La demande se
//  fait sur un clic, dans les fenêtres « Autoriser » et « Appairage » ; la
//  fenêtre « Lecture des pages » rattrape les autres cas (mise à jour depuis
//  la 0.5.0, accord retiré). (« let » : les tests remplacent ces fonctions.)
// ---------------------------------------------------------------------------
let collecteAccordee = collecteAccordeeParFirefox;
let fenetreCollecte = null;    // id de la fenêtre ouverte, -1 pendant son ouverture
let collecteRepousseeJusqua = 0;   // fermée sans accord (« Plus tard ») : on ne la rouvre pas tout de suite

let ouvrirFenetreCollecte = async () => {
  // Une seule à la fois, et pas de fenêtre qui revient voler le focus à
  // chaque essai de Claude : l'erreur qu'il reçoit dit déjà quoi faire
  if (fenetreCollecte !== null || Date.now() < collecteRepousseeJusqua) return;
  fenetreCollecte = -1;
  try {
    const fenetre = await browser.windows.create({
      url: browser.runtime.getURL("collecte.html"), type: "popup", width: 500, height: 400, focused: true,
    });
    fenetreCollecte = fenetre.id;
  } catch {
    fenetreCollecte = null;
  }
};

// Accordée depuis les options ou about:addons : la fenêtre se ferme tout de suite
browser.permissions.onAdded.addListener(async () => {
  if (fenetreCollecte !== null && fenetreCollecte !== -1 && await collecteAccordee()) {
    browser.windows.remove(fenetreCollecte).catch(() => {});
  }
});

// Fenêtre fermée sans répondre : c'est un refus
browser.windows.onRemoved.addListener((id) => {
  if (id === fenetreCollecte) {
    fenetreCollecte = null;
    // Fermée sans accord (« Plus tard ») : pas de nouvelle fenêtre avant 1 min
    collecteAccordee().then((accordee) => { if (!accordee) collecteRepousseeJusqua = Date.now() + 60000; });
  }
  if (accordEnCours && accordEnCours.fenetreId === id) accordEnCours.conclure(false);
  if (appairage && appairage.fenetreId === id) finirAppairage(appairage, { type: "appairage-refus" });
});

// Clic sur l'icône : pause / reprise (l'interrupteur de sécurité). Pendant
// un appairage, le clic ramène sa fenêtre au premier plan au lieu de tout
// couper : on clique sur le renard pour la retrouver, et la pause annulait
// l'appairage, sans moyen de rouvrir la fenêtre. Rien n'est exécuté tant que
// l'appairage n'est pas fini, et sa fenêtre a son propre bouton « Refuser ».
function clicIcone() {
  // Seulement si la fenêtre existe (donc un vrai code à taper) : sinon, un
  // programme qui lance des appairages sans les finir rendrait le clic muet
  const fenetre = fenetreAppairage();
  if (fenetre !== null && !enPause) {
    // Fenêtre disparue entre-temps : le clic redevient la pause
    browser.windows.update(fenetre, { focused: true, state: "normal" })
      .catch(() => browser.storage.local.set({ pause: true }).then(appliquerReglages));
    return;
  }
  browser.storage.local.set({ pause: !enPause }).then(appliquerReglages);
}
browser.browserAction.onClicked.addListener(clicIcone);

// Réglages : TOUJOURS relus dans le stockage (jamais pris d'un évènement),
// pour qu'une lecture lente au démarrage ne puisse pas écraser une valeur
// plus récente. Renvoie true si la liaison doit être refaite.
async function chargerReglages() {
  const r = await browser.storage.local.get(["pause", "sitesInterdits", "ouverture", "majAuto"]);
  const aRefaire = !!r.pause !== enPause;
  enPause = !!r.pause;
  sitesInterdits = normaliserSites(r.sitesInterdits);
  ouverture = OUVERTURES.includes(r.ouverture) ? r.ouverture : "courante";
  majAuto = r.majAuto !== false;   // oui par défaut
  // Case cochée ou décochée : l'état « ! » suit tout de suite
  if (versionPont && plusRecente(VERSION_PONT, versionPont) && !plusRecente(PONT_AUTO, versionPont)) {
    if (!majAuto && !majEchec) majEchec = "desactivee";
    else if (majAuto && majEchec === "desactivee") majEchec = "";
    majBadge();
  }
  return aRefaire;
}

async function appliquerReglages() {
  if (await chargerReglages()) {
    deconnecter();
    connecter();
  }
}

// Changement fait par la page d'options. (Firefox ne prévient pas la page
// qui a elle-même écrit : après une écriture d'ici, appeler appliquerReglages.)
browser.storage.onChanged.addListener((_changements, zone) => {
  if (zone === "local") appliquerReglages();
});

// Messages des pages de l'extension (options, fenêtre d'accord). On vérifie
// l'adresse de l'expéditeur : un script injecté dans une page web a l'adresse
// de cette page, jamais celle d'une page de l'extension.
browser.runtime.onMessage.addListener((message, expediteur) => {
  if (expediteur.id !== browser.runtime.id || !message) return undefined;
  const page = expediteur.url || "";
  if (!page.startsWith(browser.runtime.getURL(""))) return undefined;

  if (message.type === "etat") {
    return collecteAccordee().then((collecte) => ({ collecte, connecte, enPause, occupe, aAppairer, appaire,
      versionPont, version: VERSION, versionPontAttendue: VERSION_PONT, majEchec, boucle: hote instanceof LienBoucle }));
  }
  if (message.type === "reponseAccord" && page.split("?")[0] === browser.runtime.getURL("autoriser.html")) {
    if (accordEnCours) accordEnCours.conclure(message.accepte === true);
    return Promise.resolve(true);
  }
  // La fenêtre d'appairage : état, code tapé, abandon
  if (page.split("?")[0] === browser.runtime.getURL("appairer.html")) {
    const a = appairage;
    if (message.type === "appairageEtat") {
      return Promise.resolve(a ? { actif: true, essais: a.essais, codeFirefox: a.confirme ? a.codeFirefox : "" }
        : { actif: false });
    }
    if (message.type === "codeClaude" && a) return saisirCodeClaude(a, message.code);
    if (message.type === "appairageRefus" && a) {
      finirAppairage(a, { type: "appairage-refus" });
      return Promise.resolve(true);
    }
    return Promise.resolve(false);
  }
  if (message.type === "revoquer") {
    return (async () => {
      const avaitCle = !!(await lireCleBoucle());
      await browser.storage.local.remove("cleBoucle");   // la boucle locale devra refaire l'appairage
      appaire = false;
      majBadge();
      const etaitConnecte = connecte;
      if (hote && connecte) hote.postMessage({ type: "revoquer" });
      if (hote instanceof LienBoucle) relancer(hote);
      return etaitConnecte || avaitCle;
    })();
  }
  if (message.type === "reessayer") {
    delaiReconnexion = 2000;
    natifSuspenduJusqua = 0;   // demandé par l'utilisateur : on retente aussi le trajet direct
    connecter();
    return Promise.resolve(true);
  }
  return undefined;
});


// ---------------------------------------------------------------------------
//  Sites interdits : Goupil n'y lit rien et n'y fait rien
// ---------------------------------------------------------------------------
// Un nom de domaine sous sa forme canonique : minuscules, punycode pour les
// accents (bänk.de → xn--bnk-sna.de), sans port ni point final. Appliqué des
// deux côtés, sinon « mabanque.fr. » ou « MaBanque.fr:443 » passeraient.
function hoteCanonique(texte) {
  try {
    return new URL("https://" + texte).hostname.toLowerCase().replace(/\.$/, "");
  } catch {
    return "";
  }
}

function normaliserSites(liste) {
  return (Array.isArray(liste) ? liste : [])
    .map((s) => String(s).trim().replace(/^\*\./, "").replace(/^[a-z]+:\/\//i, "").replace(/\/.*$/, ""))
    .map(hoteCanonique)
    .filter(Boolean);
}

function siteInterdit(url) {
  let hote;
  try { hote = new URL(url).hostname.toLowerCase().replace(/\.$/, ""); } catch { return false; }
  return sitesInterdits.some((d) => hote === d || hote.endsWith("." + d));
}

const MESSAGE_INTERDIT = "Goupil refuse d'agir sur ce site : il figure dans la liste des sites interdits " +
  "de l'utilisateur. Demander à l'utilisateur de le faire lui-même.";

// ---------------------------------------------------------------------------
//  Outils divers
// ---------------------------------------------------------------------------
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

// Attend la fin du chargement d'un onglet (ou le délai max)
function attendreChargement(tabId, delaiMax = 30000) {
  return new Promise((resoudre) => {
    let fini = false;
    const terminer = () => {
      if (fini) return;
      fini = true;
      browser.tabs.onUpdated.removeListener(ecouteur);
      clearTimeout(minuteur);
      resoudre();
    };
    const ecouteur = (id, changement) => {
      if (id === tabId && changement.status === "complete") terminer();
    };
    const minuteur = setTimeout(terminer, delaiMax);
    browser.tabs.onUpdated.addListener(ecouteur);
    // Déjà chargé ? (l'évènement a pu passer avant l'écoute)
    browser.tabs.get(tabId).then((t) => { if (t.status === "complete") setTimeout(() => {
      browser.tabs.get(tabId).then((t2) => { if (t2.status === "complete") terminer(); }, terminer);
    }, 250); }, terminer);
  });
}

// ---------------------------------------------------------------------------
//  Groupe d'onglets « Claude »
//  Firefox ≥ 139 a les groupes d'onglets ; sinon on garde une simple liste.
// ---------------------------------------------------------------------------
const groupesDisponibles = !!(browser.tabGroups && browser.tabs.group);
const ongletsSansGroupe = new Set(); // repli si pas d'API de groupes

async function groupeClaude() {
  if (!groupesDisponibles) return null;
  const groupes = await browser.tabGroups.query({ title: TITRE_GROUPE });
  return groupes[0] || null;
}

async function ongletsDuGroupe() {
  if (!groupesDisponibles) {
    const onglets = [];
    for (const id of ongletsSansGroupe) {
      try { onglets.push(await browser.tabs.get(id)); } catch { ongletsSansGroupe.delete(id); }
    }
    return onglets;
  }
  const groupes = await browser.tabGroups.query({ title: TITRE_GROUPE });
  const onglets = [];
  for (const g of groupes) onglets.push(...(await browser.tabs.query({ groupId: g.id })));
  return onglets;
}

async function ajouterAuGroupe(tabId) {
  const avant = Date.now();
  if (!groupesDisponibles) {
    ongletsSansGroupe.add(tabId);
    entreeGroupe.set(tabId, { groupId: -2, t: avant });
    return;
  }
  const groupe = await groupeClaude();
  if (groupe) {
    await browser.tabs.group({ tabIds: [tabId], groupId: groupe.id });
    entreeGroupe.set(tabId, { groupId: groupe.id, t: avant });
  } else {
    const groupId = await browser.tabs.group({ tabIds: [tabId] });
    entreeGroupe.set(tabId, { groupId, t: avant });
    await browser.tabGroups.update(groupId, { title: TITRE_GROUPE, color: "orange" });
  }
}

// Quand chaque onglet est entré dans son groupe actuel : les journaux
// (réseau, console) d'avant ne sont JAMAIS remis à Claude. Sinon, un onglet
// ordinaire glissé dans le groupe livrerait tout ce qui s'y est passé avant
// (pages consultées, recherches). Onglet déjà dans le groupe quand
// l'extension démarre : depuis ce démarrage.
const DEMARRAGE = Date.now();
const entreeGroupe = new Map();   // tabId → { groupId, t }

function depuisEntree(tabId) {
  const e = entreeGroupe.get(tabId);
  return e ? e.t : DEMARRAGE;
}

browser.tabs.onUpdated.addListener((tabId, changement) => {
  if (changement.groupId === undefined) return;
  const e = entreeGroupe.get(tabId);
  // Déjà noté par ajouterAuGroupe (même groupe) : on garde l'instant d'avant
  if (!e || e.groupId !== changement.groupId) entreeGroupe.set(tabId, { groupId: changement.groupId, t: Date.now() });
});

// Un groupe existant renommé « Claude » : ses onglets deviennent accessibles
// à cet instant, rien de leur passé ne doit suivre
const titresGroupes = new Map();   // groupId → titre connu
if (groupesDisponibles) {
  browser.tabGroups.query({}).then((groupes) => {
    for (const g of groupes) titresGroupes.set(g.id, g.title);
  }, () => {});
  browser.tabGroups.onUpdated.addListener(async (g) => {
    const avant = titresGroupes.get(g.id);
    titresGroupes.set(g.id, g.title);
    if (g.title !== TITRE_GROUPE || avant === TITRE_GROUPE) return;
    const maintenant = Date.now();
    for (const o of await browser.tabs.query({ groupId: g.id })) {
      entreeGroupe.set(o.id, { groupId: g.id, t: maintenant });
    }
  });
  browser.tabGroups.onRemoved.addListener((g) => titresGroupes.delete(g.id));
}

// Vérifie qu'un onglet appartient au groupe (et n'affiche pas un site
// interdit, sauf { memeInterdit: true } pour le fermer ou en partir)
async function ongletAutorise(tabId, { memeInterdit = false } = {}) {
  if (typeof tabId !== "number") throw new Error("tabId manquant : appeler tabs_context d'abord.");
  let onglet;
  try {
    onglet = await browser.tabs.get(tabId);
  } catch {
    throw new Error(`L'onglet ${tabId} n'existe pas (fermé ?). Appeler tabs_context.`);
  }
  const autorise = groupesDisponibles
    ? onglet.groupId !== -1 && (await browser.tabGroups.get(onglet.groupId)).title === TITRE_GROUPE
    : ongletsSansGroupe.has(tabId);
  if (!autorise) {
    throw new Error(`L'onglet ${tabId} n'est pas dans le groupe « ${TITRE_GROUPE} ». ` +
      "Créer un onglet avec tabs_create, ou demander à l'utilisateur de glisser le sien dans le groupe.");
  }
  if (!memeInterdit && siteInterdit(onglet.url)) throw new Error(MESSAGE_INTERDIT);
  return onglet;
}

// Description d'un onglet : rien d'autre que le domaine pour un site interdit
// (le titre d'une page de banque peut déjà en dire trop)
function decrireOnglet(t) {
  if (siteInterdit(t.url)) {
    let hote = "";
    try { hote = new URL(t.url).hostname; } catch {}
    return `[site interdit] ${hote}`;
  }
  return `"${t.title || ""}" — ${masquerUrl(t.url)}`;
}

function decrireOnglets(onglets) {
  if (!onglets.length) return `Aucun onglet dans le groupe « ${TITRE_GROUPE} ». Utiliser tabs_context avec createIfEmpty:true ou tabs_create.`;
  const lignes = onglets.map((t) =>
    `- tabId ${t.id}${t.active ? " (actif)" : ""} : ${decrireOnglet(t)}`);
  return `Onglets du groupe « ${TITRE_GROUPE} » :\n${lignes.join("\n")}`;
}

// Où Claude ouvre ses onglets (options) : jamais au premier plan, jamais
// en volant le focus à l'utilisateur.
//   courante : dans la fenêtre de l'utilisateur, en arrière-plan, groupe replié
//   reduite  : fenêtre à part, réduite aussitôt
//   visible  : fenêtre à part, laissée ouverte
// Sous Wayland, c'est le compositeur qui décide du focus d'une NOUVELLE
// fenêtre (KWin la met devant malgré focused: false) : seul « courante »
// garantit de ne rien voler. Et Firefox n'y apprend jamais qu'une fenêtre est
// réduite : la promesse de windows.update({ state: "minimized" }) ne se
// résout pas, d'où le « sans attendre ».
const OUVERTURES = ["courante", "reduite", "visible"];
let ouverture = "courante";
let majAuto = true;   // le pont se met à jour tout seul (options)
// Pourquoi le pont n'est pas à jour et ne le sera pas tout seul : « ancien »
// (avant la 0.6.0, il ne sait pas se mettre à jour), « desactivee » (case
// décochée), « publication » (le pont a refusé le fichier publié)
let majEchec = "";
const PONT_AUTO = "0.6.0";   // premier pont qui sait se mettre à jour

// La fenêtre ordinaire (pas privée) où l'utilisateur travaille, s'il y en a une
async function fenetreUtilisateur() {
  try {
    const f = await browser.windows.getLastFocused({ windowTypes: ["normal"] });
    if (f && f.type === "normal" && !f.incognito) return f;
  } catch { /* aucune fenêtre */ }
  const toutes = await browser.windows.getAll({ windowTypes: ["normal"] });
  return toutes.find((f) => !f.incognito) || null;
}

async function nouvelOngletDans(windowId) {
  return browser.tabs.create({ windowId, url: "about:blank", active: false });
}

// Premier onglet de Claude (le groupe n'existe pas encore)
async function creerOngletGroupe() {
  let onglet;
  const fenetre = ouverture === "courante" ? await fenetreUtilisateur() : null;
  if (fenetre) {
    onglet = await nouvelOngletDans(fenetre.id);
  } else {
    const nouvelle = await browser.windows.create({ url: "about:blank", focused: false });
    onglet = nouvelle.tabs[0];
    // « courante » sans fenêtre ordinaire (seulement des fenêtres privées, où
    // Claude n'entre jamais) : fenêtre à part, réduite, pour déranger le moins
    if (ouverture !== "visible") {
      browser.windows.update(nouvelle.id, { state: "minimized" }).catch(() => {});   // sans attendre
    }
  }
  await ajouterAuGroupe(onglet.id);
  // Dans la fenêtre de l'utilisateur, le groupe reste replié : un seul petit
  // onglet orange « Claude », qu'il déplie s'il veut regarder
  if (fenetre && groupesDisponibles) {
    const groupe = await groupeClaude();
    if (groupe) await browser.tabGroups.update(groupe.id, { collapsed: true }).catch(() => {});
  }
  return onglet;
}

// ---------------------------------------------------------------------------
//  Dialogue avec content.js (cadre principal de la page)
// ---------------------------------------------------------------------------
async function versPage(tabId, message) {
  const reponse = await envoyerAPage(tabId, message);
  // La page a pu partir vers un site interdit entre la vérification de
  // l'onglet et la réponse : dans ce cas, on jette la réponse
  const onglet = await browser.tabs.get(tabId);
  if (siteInterdit(onglet.url)) throw new Error(MESSAGE_INTERDIT);
  return reponse;
}

async function envoyerAPage(tabId, message) {
  try {
    return await browser.tabs.sendMessage(tabId, message, { frameId: 0 });
  } catch (e) {
    const absent = /Receiving end does not exist|Could not establish connection/i.test(String(e && e.message));
    if (!absent) throw e;
  }
  // Page ouverte avant l'installation de l'extension : on injecte content.js
  try {
    await browser.tabs.executeScript(tabId, { file: "content.js", frameId: 0, runAt: "document_idle" });
  } catch {
    const onglet = await browser.tabs.get(tabId);
    throw new Error(`Cette page n'est pas accessible aux extensions (${masquerUrl(onglet.url)}) : ` +
      "pages about:, addons.mozilla.org, visionneuse PDF… Naviguer vers une page web normale.");
  }
  return browser.tabs.sendMessage(tabId, message, { frameId: 0 });
}

// ---------------------------------------------------------------------------
//  Captures d'écran et repère des coordonnées
//
//  Claude raisonne dans le repère de la dernière capture (réduite). On garde,
//  par onglet, la taille de ce repère et celle de la fenêtre en pixels CSS.
// ---------------------------------------------------------------------------
const reperes = new Map(); // tabId → { fw, fh, cssW, cssH }

function tailleRepere(cssW, cssH) {
  let f = Math.min(1, COTE_MAX / Math.max(cssW, cssH), Math.sqrt(PIXELS_MAX / (cssW * cssH)));
  return { fw: Math.max(1, Math.round(cssW * f)), fh: Math.max(1, Math.round(cssH * f)) };
}

async function repereDe(tabId) {
  const vue = await versPage(tabId, { cmd: "viewport" });
  const ancien = reperes.get(tabId);
  // Même taille de fenêtre : on garde le repère de la dernière capture
  if (ancien && ancien.cssW === vue.w && ancien.cssH === vue.h) return ancien;
  const repere = { ...tailleRepere(vue.w, vue.h), cssW: vue.w, cssH: vue.h };
  reperes.set(tabId, repere);
  return repere;
}

// Repère de capture → pixels CSS de la page
function versCss(repere, point) {
  if (!Array.isArray(point) || point.length !== 2) throw new Error("Coordonnée attendue : [x, y].");
  return [point[0] * repere.cssW / repere.fw, point[1] * repere.cssH / repere.fh];
}

// Redimensionne une image (data URL) et la renvoie en base64
async function redimensionner(dataUrl, largeur, hauteur) {
  const bitmap = await createImageBitmap(await (await fetch(dataUrl)).blob());
  const toile = new OffscreenCanvas(largeur, hauteur);
  const ctx = toile.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bitmap, 0, 0, largeur, hauteur);
  bitmap.close();
  const blob = await toile.convertToBlob({ type: "image/jpeg", quality: 0.85 });
  const octets = new Uint8Array(await blob.arrayBuffer());
  let binaire = "";
  for (let i = 0; i < octets.length; i += 0x8000) binaire += String.fromCharCode(...octets.subarray(i, i + 0x8000));
  return btoa(binaire);
}

// Captures par tabs.captureTab (Firefox seul) : photographie l'onglet même
// en arrière-plan, sans jamais le mettre devant l'utilisateur.
// (captureVisibleTab, lui, ne voit que l'onglet affiché.)
const NOTE_ARRIERE_PLAN = " Onglet en arrière-plan : un contenu chargé seulement à l'affichage " +
  "(images ou listes « paresseuses ») peut manquer ; faire défiler (scroll) pour le déclencher.";

function echelle(params) {
  const s = params.scale ?? 1;
  if (!(s >= 0.1 && s <= 1)) throw new Error("scale doit être entre 0,1 et 1.");
  return s;
}

async function capture(onglet, params) {
  reperes.delete(onglet.id);
  const repere = await repereDe(onglet.id);
  const dataUrl = await browser.tabs.captureTab(onglet.id, { format: "png" });
  const s = echelle(params);
  const l = Math.max(1, Math.round(repere.fw * s));
  const h = Math.max(1, Math.round(repere.fh * s));
  return {
    text: `Capture de l'onglet ${onglet.id} (repère ${repere.fw}×${repere.fh} ; les coordonnées des clics utilisent ce repère).` +
      (onglet.active ? "" : NOTE_ARRIERE_PLAN),
    image: { data: await redimensionner(dataUrl, l, h), mimeType: "image/jpeg" },
  };
}

async function zoom(onglet, params) {
  const r = params.region;
  if (!Array.isArray(r) || r.length !== 4) throw new Error("region attendue : [x0, y0, x1, y1].");
  const repere = await repereDe(onglet.id);
  const [x0, y0] = versCss(repere, [Math.min(r[0], r[2]), Math.min(r[1], r[3])]);
  const [x1, y1] = versCss(repere, [Math.max(r[0], r[2]), Math.max(r[1], r[3])]);
  const largeurCss = Math.max(1, x1 - x0);
  const hauteurCss = Math.max(1, y1 - y0);
  const vue = await versPage(onglet.id, { cmd: "viewport" });
  // Dans Firefox, « rect » se mesure depuis le haut du DOCUMENT, pas de la
  // partie visible : on ajoute le défilement en cours (sx, sy), sinon le zoom
  // découpe la page comme si elle était remontée tout en haut.
  // On capture la zone à la résolution réelle de l'écran (devicePixelRatio)
  const dataUrl = await browser.tabs.captureTab(onglet.id, {
    format: "png",
    rect: { x: x0 + (vue.sx || 0), y: y0 + (vue.sy || 0), width: largeurCss, height: hauteurCss },
    scale: vue.dpr,
  });
  const lPx = largeurCss * vue.dpr;
  const hPx = hauteurCss * vue.dpr;
  const f = Math.min(1, COTE_MAX / Math.max(lPx, hPx), Math.sqrt(PIXELS_MAX / (lPx * hPx))) * echelle(params);
  return {
    text: `Zoom sur la zone [${r.join(", ")}] de l'onglet ${onglet.id}.`,
    image: {
      data: await redimensionner(dataUrl, Math.max(1, Math.round(lPx * f)), Math.max(1, Math.round(hPx * f))),
      mimeType: "image/jpeg",
    },
  };
}

// ---------------------------------------------------------------------------
//  Journal réseau (en mémoire uniquement, 300 requêtes max par onglet)
// ---------------------------------------------------------------------------
const reseau = new Map(); // tabId → { hote, requetes: [] }
const RESEAU_MAX = 300;

// Masque les secrets visibles dans une URL (identifiants, jetons…)
// Masque les secrets visibles dans une adresse (jetons de connexion, codes
// OAuth, liens magiques…), dans la requête ET dans le fragment (#…), avant
// qu'elle soit montrée à Claude
const PARAM_SECRET = /token|key|auth|pass|secret|sig|session|code|jwt|bearer|cred|sid|ticket|otp|nonce|state|email/i;

function masquerParametres(params) {
  for (const cle of [...params.keys()]) {
    if (PARAM_SECRET.test(cle)) params.set(cle, "REDACTED");
  }
}

function masquerUrl(brute) {
  try {
    const url = new URL(brute);
    if (url.username || url.password) { url.username = "REDACTED"; url.password = ""; }
    masquerParametres(url.searchParams);
    if (url.hash.includes("=")) {
      const fragment = new URLSearchParams(url.hash.slice(1));
      masquerParametres(fragment);
      url.hash = fragment.toString();
    }
    return url.href;
  } catch {
    return brute;
  }
}

function noterRequete(details, erreur) {
  if (details.tabId < 0) return;
  let entree = reseau.get(details.tabId);
  if (details.type === "main_frame") {
    let hote = "";
    try { hote = new URL(details.url).host; } catch {}
    // Changement de domaine : on repart de zéro. Une page de site interdit
    // marque l'onglet : rien de ce qu'elle charge (même chez des tiers)
    // n'est noté, jusqu'à la prochaine page autorisée.
    if (!entree || entree.hote !== hote || entree.interdit) {
      entree = { hote, interdit: siteInterdit(details.url), requetes: [] };
      reseau.set(details.tabId, entree);
    }
  }
  if ((entree && entree.interdit) || siteInterdit(details.url) ||
      siteInterdit(details.documentUrl || details.originUrl || "")) return;
  if (!entree) {
    entree = { hote: "", requetes: [] };
    reseau.set(details.tabId, entree);
  }
  entree.requetes.push({
    methode: details.method,
    statut: erreur ? `ERREUR ${erreur}` : details.statusCode,
    type: details.type,
    url: masquerUrl(details.url),
    t: Date.now(),
  });
  if (entree.requetes.length > RESEAU_MAX) entree.requetes.shift();
}

browser.webRequest.onCompleted.addListener((d) => noterRequete(d), { urls: ["<all_urls>"] });
browser.webRequest.onErrorOccurred.addListener((d) => noterRequete(d, d.error), { urls: ["<all_urls>"] });
browser.tabs.onRemoved.addListener((tabId) => {
  reseau.delete(tabId);
  entreeGroupe.delete(tabId);
  reperes.delete(tabId);
  ongletsSansGroupe.delete(tabId);
});

// ---------------------------------------------------------------------------
//  Les actions appelées par le pont (mêmes noms que les outils MCP)
// ---------------------------------------------------------------------------
const ACTIONS = {
  async tabs_context({ createIfEmpty }) {
    let onglets = await ongletsDuGroupe();
    if (!onglets.length && createIfEmpty) {
      await creerOngletGroupe();
      onglets = await ongletsDuGroupe();
    }
    return decrireOnglets(onglets);
  },

  async tabs_create() {
    const onglets = await ongletsDuGroupe();
    let onglet;
    if (onglets.length) {
      onglet = await nouvelOngletDans(onglets[0].windowId);
      await ajouterAuGroupe(onglet.id);
    } else {
      onglet = await creerOngletGroupe();
    }
    return `Nouvel onglet créé : tabId ${onglet.id}.\n\n${decrireOnglets(await ongletsDuGroupe())}`;
  },

  async tabs_close({ tabId }) {
    await ongletAutorise(tabId, { memeInterdit: true });
    await browser.tabs.remove(tabId);
    return `Onglet ${tabId} fermé.\n\n${decrireOnglets(await ongletsDuGroupe())}`;
  },

  async navigate({ url, tabId }) {
    // Sans tabId : premier onglet du groupe (créé au besoin), et on joint
    // la liste des onglets à la réponse (Claude ne l'a peut-être pas encore)
    const sansOnglet = typeof tabId !== "number";
    if (sansOnglet) {
      if (url === "back" || url === "forward") throw new Error("tabId obligatoire pour back/forward.");
      await ACTIONS.tabs_context({ createIfEmpty: true });
      tabId = (await ongletsDuGroupe())[0].id;
    }
    // On a le droit de QUITTER un site interdit, pas d'y aller
    await ongletAutorise(tabId, { memeInterdit: true });
    reperes.delete(tabId);
    if (url === "back") {
      await browser.tabs.goBack(tabId);
    } else if (url === "forward") {
      await browser.tabs.goForward(tabId);
    } else {
      if (!/^[a-z][a-z0-9+.-]*:/i.test(url)) url = "https://" + url;
      // Uniquement des pages web : ni « javascript: » (ce serait du code),
      // ni « file: », « data: », « about: »…
      if (!/^https?:\/\//i.test(url) && url !== "about:blank") {
        throw new Error("Seules les adresses http:// et https:// sont autorisées.");
      }
      if (siteInterdit(url)) throw new Error(MESSAGE_INTERDIT);
      await browser.tabs.update(tabId, { url });
    }
    await dormir(200);
    await attendreChargement(tabId);
    // Arrivé sur un site interdit (redirection, historique) : on n'en dit rien
    if (siteInterdit((await browser.tabs.get(tabId)).url)) throw new Error(MESSAGE_INTERDIT);
    const onglet = await browser.tabs.get(tabId);
    const ajout = sansOnglet ? "\n\n" + decrireOnglets(await ongletsDuGroupe()) : "";
    return `Onglet ${tabId} : "${onglet.title || ""}" — ${masquerUrl(onglet.url)}${ajout}`;
  },

  async computer(params) {
    const onglet = await ongletAutorise(params.tabId);
    const tabId = onglet.id;
    const a = params.action;

    if (a === "screenshot") return capture(onglet, params);
    if (a === "zoom") return zoom(onglet, params);
    if (a === "wait") {
      const s = Math.min(Math.max(params.duration ?? 1, 0), 10);
      await dormir(s * 1000);
      return `Attente de ${s} s terminée.`;
    }

    // Les autres actions agissent dans la page : on convertit les coordonnées
    const message = { cmd: a, ref: params.ref, text: params.text, modifiers: params.modifiers,
      repeat: params.repeat, direction: params.scroll_direction, amount: params.scroll_amount };
    if (params.coordinate || params.start_coordinate) {
      const repere = await repereDe(tabId);
      if (params.coordinate) message.point = versCss(repere, params.coordinate);
      if (params.start_coordinate) message.depart = versCss(repere, params.start_coordinate);
    }
    const resultat = await versPage(tabId, message);

    // Un clic ou une touche peut lancer une navigation : on attend la page
    if (/click|key/.test(a)) {
      await dormir(400);
      const apres = await browser.tabs.get(tabId);
      if (apres.status === "loading") {
        reperes.delete(tabId);
        await attendreChargement(tabId, 15000);
        const charge = await browser.tabs.get(tabId);
        return `${resultat}\nLa page a changé : ${decrireOnglet(charge)}`;
      }
    }
    return resultat;
  },

  async read_page(params) {
    await ongletAutorise(params.tabId);
    return versPage(params.tabId, { cmd: "read_page", filter: params.filter, depth: params.depth,
      ref_id: params.ref_id, max_chars: params.max_chars });
  },

  async find({ query, tabId }) {
    await ongletAutorise(tabId);
    return versPage(tabId, { cmd: "find", query });
  },

  async form_input({ ref, value, tabId }) {
    await ongletAutorise(tabId);
    return versPage(tabId, { cmd: "form_input", ref, value });
  },

  async get_page_text({ tabId }) {
    await ongletAutorise(tabId);
    return versPage(tabId, { cmd: "get_page_text" });
  },

  async read_console_messages(params) {
    await ongletAutorise(params.tabId);
    return versPage(params.tabId, { cmd: "console", pattern: params.pattern, onlyErrors: params.onlyErrors,
      clear: params.clear, limit: params.limit, depuis: depuisEntree(params.tabId) });
  },

  async read_network_requests({ tabId, urlPattern, clear, limit = 100 }) {
    await ongletAutorise(tabId);
    const entree = reseau.get(tabId);
    // Rien d'avant l'entrée de l'onglet dans le groupe « Claude »
    const depuis = depuisEntree(tabId);
    let requetes = entree ? entree.requetes.filter((r) => r.t >= depuis) : [];
    if (urlPattern) requetes = requetes.filter((r) => r.url.includes(urlPattern));
    const total = requetes.length;
    requetes = requetes.slice(-limit);
    if (clear && entree) entree.requetes = [];
    if (!requetes.length) return "Aucune requête enregistrée pour cet onglet.";
    const lignes = requetes.map((r) => `${r.methode} ${r.statut} [${r.type}] ${r.url}`);
    return `${total} requête(s)${total > requetes.length ? `, ${requetes.length} dernières affichées` : ""} :\n${lignes.join("\n")}`;
  },

  async resize_window({ width, height, tabId }) {
    const onglet = await ongletAutorise(tabId);
    // Jamais la fenêtre de l'utilisateur : seulement une fenêtre où il n'y a
    // que des onglets du groupe « Claude »
    const duGroupe = new Set((await ongletsDuGroupe()).map((t) => t.id));
    const tous = await browser.tabs.query({ windowId: onglet.windowId });
    if (tous.some((t) => !duGroupe.has(t.id))) {
      throw new Error("Cette fenêtre est aussi celle de l'utilisateur (ses onglets y sont) : " +
        "pas de redimensionnement. Les captures restent possibles telles quelles.");
    }
    await browser.windows.update(onglet.windowId, { state: "normal" });
    await browser.windows.update(onglet.windowId, { width: Math.round(width), height: Math.round(height) });
    reperes.delete(tabId);
    const fenetre = await browser.windows.get(onglet.windowId);
    return `Fenêtre redimensionnée : ${fenetre.width}×${fenetre.height}.`;
  },
};

// ---------------------------------------------------------------------------
//  Démarrage
// ---------------------------------------------------------------------------
// Première installation, ou passage de la 0.2 (appairage par clé) à la
// liaison native : on ouvre les options pour guider la connexion
browser.runtime.onInstalled.addListener(({ reason, previousVersion }) => {
  if (reason === "install" || (reason === "update" && /^0\.[0-2]\./.test(previousVersion || ""))) {
    browser.runtime.openOptionsPage();
    browser.storage.local.remove(["cle", "port"]); // réglages de la 0.2, devenus inutiles
  }
});

chargerReglages().then(() => {
  majBadge();
  connecter();
});
