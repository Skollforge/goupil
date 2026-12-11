// =============================================================================
//  background.js — page de fond (permanente) de Goupil
//
//  - lance le pont (goupil.py) par le « native messaging » de Firefox : c'est
//    Firefox qui démarre le programme déclaré pour Goupil, et lui seul. Pas
//    de port réseau, pas de clé à coller : personne ne peut se faire passer
//    pour le pont ;
//  - exécute les actions demandées par Claude à travers le pont : onglets,
//    navigation, captures d'écran, journal réseau ; délègue la lecture et les
//    actions dans la page à content.js ;
//  - ne laisse Claude agir que sur les onglets du groupe « Claude », hors
//    des sites interdits par l'utilisateur ;
//  - demande l'accord de l'utilisateur (fenêtre « Autoriser / Refuser »)
//    avant qu'un client Claude puisse s'en servir la première fois.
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
let hote = null;              // port natif vers goupil.py
let connecte = false;         // le pont a dit bonjour
let occupe = false;           // un autre Firefox (ou profil) tient déjà le pont
let versionPont = "";
let enPause = false;
let delaiReconnexion = 2000;
let minuteurReconnexion = null;
let sitesInterdits = [];      // domaines où Goupil refuse d'agir

const VERSION = browser.runtime.getManifest().version;
// Version du pont attendue (empreinte.js) : l'extension peut avancer sans que le pont change
const VERSION_PONT = GOUPIL_PY.version;

function majBadge() {
  const [texte, couleur, titre] = enPause
    ? ["II", "#b58900", "Goupil : en pause (clic pour reprendre)"]
    : !connecte
      ? ["OFF", "#9e9e9e", "Goupil : pas encore relié à Claude (voir les options de l'extension)"]
      : occupe
        ? ["2×", "#c62828", "Goupil : un autre Firefox utilise déjà le pont"]
        : versionPont !== VERSION_PONT
          ? ["MAJ", "#e65100", "Goupil : le pont doit être mis à jour (voir les options)"]
          : ["ON", "#2e7d32", "Goupil : prêt pour Claude (clic pour mettre en pause)"];
  browser.browserAction.setBadgeText({ text: texte });
  browser.browserAction.setBadgeBackgroundColor({ color: couleur });
  browser.browserAction.setTitle({ title: titre });
}

function connecter() {
  clearTimeout(minuteurReconnexion);
  if (enPause || hote) return;
  // Firefox lance goupil.py s'il est déclaré ; sinon la liaison se coupe
  // aussitôt (pont pas encore installé) et on réessaie un peu plus tard
  const port = browser.runtime.connectNative(NOM_HOTE);
  hote = port;
  port.onMessage.addListener((message) => recevoir(port, message));
  port.onDisconnect.addListener(() => {
    if (hote === port) hote = null;
    // Pont pas installé : Firefox n'a rien lancé, réessayer souvent ne coûte
    // rien. Pont installé mais qui s'arrête aussitôt (Python disparu…) :
    // on espace les essais jusqu'à 5 min, pour ne pas relancer Python sans fin.
    const pasInstalle = /No such native application/i.test(String(port.error && port.error.message));
    connecte = false;
    occupe = false;
    majBadge();
    planifierReconnexion(pasInstalle ? 10000 : 300000);
  });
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
    port.disconnect(); // Firefox arrête alors goupil.py
  }
  connecte = false;
  majBadge();
}

function recevoir(port, message) {
  if (!message || typeof message !== "object") return;
  if (message.type === "bonjour") {
    connecte = true;
    occupe = !!message.occupe;
    versionPont = String(message.version || "");
    delaiReconnexion = 2000;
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
    reponse = { id, result: await action(params) };
  } catch (e) {
    reponse = { id, error: (e && e.message) || String(e) };
  }
  if (hote === port) port.postMessage(reponse);
}

// ---------------------------------------------------------------------------
//  Accord de l'utilisateur : une petite fenêtre « Autoriser / Refuser »,
//  ouverte quand un client Claude se présente pour la première fois.
//  (« let » : les tests remplacent cette fonction pour répondre à ta place.)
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
      url: browser.runtime.getURL("autoriser.html"), type: "popup", width: 480, height: 380, focused: true,
    });
    demande.fenetreId = fenetre.id;
    if (accordEnCours !== demande) browser.windows.remove(fenetre.id).catch(() => {});
  } catch {
    demande.conclure(false); // impossible d'afficher la question : on refuse
  }
  return promesse;
};

// Fenêtre fermée sans répondre : c'est un refus
browser.windows.onRemoved.addListener((id) => {
  if (accordEnCours && accordEnCours.fenetreId === id) accordEnCours.conclure(false);
});

// Clic sur l'icône : pause / reprise (l'interrupteur de sécurité)
browser.browserAction.onClicked.addListener(() => {
  browser.storage.local.set({ pause: !enPause }).then(appliquerReglages);
});

// Réglages : TOUJOURS relus dans le stockage (jamais pris d'un évènement),
// pour qu'une lecture lente au démarrage ne puisse pas écraser une valeur
// plus récente. Renvoie true si la liaison doit être refaite.
async function chargerReglages() {
  const r = await browser.storage.local.get(["pause", "sitesInterdits"]);
  const aRefaire = !!r.pause !== enPause;
  enPause = !!r.pause;
  sitesInterdits = normaliserSites(r.sitesInterdits);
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
    return Promise.resolve({ connecte, enPause, occupe, versionPont, version: VERSION, versionPontAttendue: VERSION_PONT });
  }
  if (message.type === "reponseAccord" && page === browser.runtime.getURL("autoriser.html")) {
    if (accordEnCours) accordEnCours.conclure(message.accepte === true);
    return Promise.resolve(true);
  }
  if (message.type === "revoquer") {
    if (hote && connecte) hote.postMessage({ type: "revoquer" });
    return Promise.resolve(connecte);
  }
  if (message.type === "reessayer") {
    delaiReconnexion = 2000;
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
  if (!groupesDisponibles) {
    ongletsSansGroupe.add(tabId);
    return;
  }
  const groupe = await groupeClaude();
  if (groupe) {
    await browser.tabs.group({ tabIds: [tabId], groupId: groupe.id });
  } else {
    const groupId = await browser.tabs.group({ tabIds: [tabId] });
    await browser.tabGroups.update(groupId, { title: TITRE_GROUPE, color: "orange" });
  }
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

async function creerFenetreGroupe() {
  const fenetre = await browser.windows.create({ url: "about:blank", focused: false });
  const onglet = fenetre.tabs[0];
  await ajouterAuGroupe(onglet.id);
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

// captureVisibleTab ne voit que l'onglet affiché de sa fenêtre
async function rendreVisible(onglet) {
  if (!onglet.active) {
    await browser.tabs.update(onglet.id, { active: true });
    await dormir(300); // laisse le temps à l'onglet de se peindre
  }
}

function echelle(params) {
  const s = params.scale ?? 1;
  if (!(s >= 0.1 && s <= 1)) throw new Error("scale doit être entre 0,1 et 1.");
  return s;
}

async function capture(onglet, params) {
  await rendreVisible(onglet);
  reperes.delete(onglet.id);
  const repere = await repereDe(onglet.id);
  const dataUrl = await browser.tabs.captureVisibleTab(onglet.windowId, { format: "png" });
  const s = echelle(params);
  const l = Math.max(1, Math.round(repere.fw * s));
  const h = Math.max(1, Math.round(repere.fh * s));
  return {
    text: `Capture de l'onglet ${onglet.id} (repère ${repere.fw}×${repere.fh} ; les coordonnées des clics utilisent ce repère).`,
    image: { data: await redimensionner(dataUrl, l, h), mimeType: "image/jpeg" },
  };
}

async function zoom(onglet, params) {
  const r = params.region;
  if (!Array.isArray(r) || r.length !== 4) throw new Error("region attendue : [x0, y0, x1, y1].");
  await rendreVisible(onglet);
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
  const dataUrl = await browser.tabs.captureVisibleTab(onglet.windowId, {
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
  });
  if (entree.requetes.length > RESEAU_MAX) entree.requetes.shift();
}

browser.webRequest.onCompleted.addListener((d) => noterRequete(d), { urls: ["<all_urls>"] });
browser.webRequest.onErrorOccurred.addListener((d) => noterRequete(d, d.error), { urls: ["<all_urls>"] });
browser.tabs.onRemoved.addListener((tabId) => {
  reseau.delete(tabId);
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
      await creerFenetreGroupe();
      onglets = await ongletsDuGroupe();
    }
    return decrireOnglets(onglets);
  },

  async tabs_create() {
    const onglets = await ongletsDuGroupe();
    let onglet;
    if (onglets.length) {
      onglet = await browser.tabs.create({ windowId: onglets[0].windowId, url: "about:blank", active: true });
      await ajouterAuGroupe(onglet.id);
    } else {
      onglet = await creerFenetreGroupe();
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
      clear: params.clear, limit: params.limit });
  },

  async read_network_requests({ tabId, urlPattern, clear, limit = 100 }) {
    await ongletAutorise(tabId);
    const entree = reseau.get(tabId);
    let requetes = entree ? entree.requetes : [];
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
