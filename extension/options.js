// =============================================================================
//  options.js — page d'options : appairage, sites interdits, pause, port,
//  onglets Paramètres / À propos / Infos, textes FR ou EN.
//  Les valeurs vivent dans storage.local ; background.js les surveille.
// =============================================================================
"use strict";

const FORMAT_CLE = /^GOUPIL-[A-Za-z0-9_-]{43}$/;

// --- Traductions (français si Firefox est en français, anglais sinon) -------
const TEXTES = {
  fr: {
    ongletParametres: "Paramètres", ongletApropos: "À propos", ongletInfos: "Infos",
    appairage: "Appairage avec le pont",
    appairageAide: "Une seule fois : lance cette commande dans un terminal, puis colle la clé affichée ci-dessous. Le pont et l'extension se reconnaîtront ensuite tout seuls, et aucun autre programme ne pourra se faire passer pour l'un ou l'autre.",
    cle: "Clé d'appairage", appairer: "Appairer", desappairer: "Désappairer",
    cleOk: "✅ Extension appairée.", cleAbsente: "Pas encore appairée.",
    cleInvalide: "Clé invalide : elle commence par « GOUPIL- » et fait 50 caractères.",
    sites: "Sites interdits",
    sitesAide: "Un domaine par ligne (sous-domaines compris). Goupil n'y lit rien et n'y fait rien, même si l'onglet est dans le groupe « Claude ». Idéal pour la banque, les impôts, le gestionnaire de mots de passe…",
    general: "Général", pause: "En pause (Claude ne peut plus piloter Firefox)", port: "Port du pont",
    enregistrer: "Enregistrer", enregistre: "Enregistré ✔", portInvalide: "Port invalide (1024 à 65535).",
    etatOn: "● Connecté au pont : Claude peut piloter les onglets du groupe « Claude ».",
    etatPause: "● En pause.", etatCle: "● Pas encore appairé : voir ci-dessous.",
    etatRefus: "● Clé refusée par le pont, ou faux pont : refais l'appairage.",
    etatOff: "● Pont introuvable : est-il lancé ? (goupil etat)",
    aproposIntro: "Goupil laisse Claude Code piloter ton Firefox de tous les jours, à travers un pont local (127.0.0.1 uniquement). Goupil, c'est le renard en ancien français.",
    version: "Version", auteur: "Auteur", licence: "Licence", code: "Code source", soutien: "Soutenir le projet",
    credits: "Le pont s'appuie sur le SDK Python MCP, Uvicorn et Starlette. Icônes : Skollforge.",
    nonAffilie: "Projet indépendant, non affilié à Anthropic ni à Mozilla. Extension signée par Mozilla.",
    badge: "Le badge de l'icône",
    badgeOn: "connecté et authentifié : Claude peut agir", badgeOff: "pont introuvable",
    badgePause: "en pause (clic sur l'icône pour reprendre)", badgeCle: "pas encore appairé",
    badgeRefus: "clé refusée ou faux pont : refaire l'appairage",
    securite: "Sécurité",
    securiteTexte: "Claude n'agit que dans le groupe d'onglets « Claude », jamais sur les sites interdits, et n'écrit jamais dans un champ de mot de passe. Aucun code venu de l'extérieur n'est exécuté. Rien ne quitte ton ordinateur. Un clic sur l'icône met tout en pause.",
    depannage: "Dépannage",
  },
  en: {
    ongletParametres: "Settings", ongletApropos: "About", ongletInfos: "Info",
    appairage: "Pairing with the bridge",
    appairageAide: "Only once: run this command in a terminal, then paste the key it prints below. The bridge and the extension will then recognise each other on their own, and no other program can impersonate either of them.",
    cle: "Pairing key", appairer: "Pair", desappairer: "Unpair",
    cleOk: "✅ Extension paired.", cleAbsente: "Not paired yet.",
    cleInvalide: "Invalid key: it starts with “GOUPIL-” and is 50 characters long.",
    sites: "Blocked sites",
    sitesAide: "One domain per line (subdomains included). Goupil reads nothing and does nothing there, even if the tab is in the “Claude” group. Ideal for your bank, taxes, password manager…",
    general: "General", pause: "Paused (Claude can no longer drive Firefox)", port: "Bridge port",
    enregistrer: "Save", enregistre: "Saved ✔", portInvalide: "Invalid port (1024 to 65535).",
    etatOn: "● Connected to the bridge: Claude can drive the tabs of the “Claude” group.",
    etatPause: "● Paused.", etatCle: "● Not paired yet: see below.",
    etatRefus: "● Key refused by the bridge, or fake bridge: pair again.",
    etatOff: "● Bridge not found: is it running? (goupil etat)",
    aproposIntro: "Goupil lets Claude Code drive your everyday Firefox through a local bridge (127.0.0.1 only). Goupil is the Old French word for “fox”.",
    version: "Version", auteur: "Author", licence: "License", code: "Source code", soutien: "Support the project",
    credits: "The bridge relies on the MCP Python SDK, Uvicorn and Starlette. Icons: Skollforge.",
    nonAffilie: "Independent project, not affiliated with Anthropic or Mozilla. Extension signed by Mozilla.",
    badge: "The icon badge",
    badgeOn: "connected and authenticated: Claude can act", badgeOff: "bridge not found",
    badgePause: "paused (click the icon to resume)", badgeCle: "not paired yet",
    badgeRefus: "key refused or fake bridge: pair again",
    securite: "Security",
    securiteTexte: "Claude only acts in the “Claude” tab group, never on blocked sites, and never types into a password field. No code from outside is ever executed. Nothing leaves your computer. One click on the icon pauses everything.",
    depannage: "Troubleshooting",
  },
};
const T = (navigator.language || "").toLowerCase().startsWith("fr") ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = T === TEXTES.fr ? "fr" : "en";
for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t] ?? el.textContent;

const $ = (id) => document.getElementById(id);
const version = browser.runtime.getManifest().version;
$("version").textContent = "v" + version;
$("version2").textContent = version;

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

// --- État de la connexion ------------------------------------------------------
async function afficherEtat() {
  let e;
  try { e = await browser.runtime.sendMessage({ type: "etat" }); } catch { return; }
  const [texte, ok] = e.enPause ? [T.etatPause, false]
    : !e.appaire ? [T.etatCle, false]
      : e.connecte ? [T.etatOn, true]
        : e.refus ? [T.etatRefus, false]
          : [T.etatOff, false];
  $("etat").textContent = texte;
  $("etat").className = "etat " + (ok ? "ok" : "ko");
  $("etatCle").textContent = e.appaire ? T.cleOk : T.cleAbsente;
}

async function charger() {
  const r = await browser.storage.local.get(["port", "pause", "sitesInterdits"]);
  $("port").value = r.port || 47615;
  $("pause").checked = !!r.pause;
  $("sites").value = (r.sitesInterdits || []).join("\n");
  afficherEtat();
}

// --- Appairage -----------------------------------------------------------------
$("appairer").addEventListener("click", async () => {
  const cle = $("cle").value.trim();
  if (!FORMAT_CLE.test(cle)) {
    $("etatCle").textContent = T.cleInvalide;
    return;
  }
  await browser.storage.local.set({ cle });
  $("cle").value = ""; // la clé ne reste pas affichée
  setTimeout(afficherEtat, 1500);
});

$("desappairer").addEventListener("click", async () => {
  await browser.storage.local.remove("cle");
  setTimeout(afficherEtat, 300);
});

// --- Enregistrer ---------------------------------------------------------------
$("enregistrer").addEventListener("click", async () => {
  const port = parseInt($("port").value, 10);
  if (!(port >= 1024 && port <= 65535)) {
    $("enregistre").textContent = T.portInvalide;
    return;
  }
  const sitesInterdits = $("sites").value.split(/\s+/).map((s) => s.trim()).filter(Boolean);
  await browser.storage.local.set({ port, pause: $("pause").checked, sitesInterdits });
  $("enregistre").textContent = T.enregistre;
  setTimeout(() => { $("enregistre").textContent = ""; afficherEtat(); }, 1500);
});

charger();
setInterval(afficherEtat, 3000);
