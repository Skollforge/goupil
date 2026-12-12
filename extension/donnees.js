// =============================================================================
//  donnees.js — la lecture des pages, accordée par l'utilisateur
//
//  Pour Firefox, transmettre le contenu des pages et les adresses visitées au
//  pont (donc à Claude) est une « collecte de données », même si rien ne part
//  vers le projet. Goupil la déclare FACULTATIVE : rien n'est annoncé à
//  l'installation, et Firefox la demande quand l'utilisateur branche Claude.
//  Sans elle, aucun outil ne marche (tous renvoient une adresse, un titre ou
//  le contenu d'une page).
//
//  Partagé par background.js et les pages de l'extension.
// =============================================================================
"use strict";

// Les deux types déclarés « optional » dans manifest.json
const COLLECTE = ["websiteContent", "browsingActivity"];

const TEXTES_COLLECTE = {
  fr: "Pour lire les pages et savoir où il navigue, Claude reçoit leur contenu et leurs adresses : Firefox va te demander ton accord. Tout va à TON Claude, sur cet ordinateur, puis au fournisseur de l'IA comme tout ce que tu envoies à Claude. Rien ne va au projet Goupil.",
  en: "To read pages and know where it browses, Claude receives their content and addresses: Firefox will ask for your consent. Everything goes to YOUR Claude, on this computer, then to the AI provider like anything you send to Claude. Nothing goes to the Goupil project.",
};
const TEXTE_COLLECTE = (navigator.language || "").toLowerCase().startsWith("fr")
  ? TEXTES_COLLECTE.fr : TEXTES_COLLECTE.en;

// Demande les deux types d'un coup. À appeler DIRECTEMENT dans un clic (sans
// « await » avant) : Firefox n'accepte la demande que pendant une action de
// l'utilisateur. Déjà accordés : true, sans question. Si Firefox ne sait pas
// la poser (navigateur dérivé sans collecte facultative…), même verdict que
// la vérification faite à chaque action.
function demanderCollecte() {
  return browser.permissions.request({ data_collection: COLLECTE }).catch((e) => {
    console.warn("Goupil : demande de lecture des pages impossible :", e);
    return collecteAccordeeParFirefox();
  });
}

// Les deux types sont-ils accordés ?
async function collecteAccordeeParFirefox() {
  const { data_collection: accordees } = await browser.permissions.getAll();
  // Pas de liste : Firefox sans consentement intégré (avant 140, exclu par
  // le manifeste). La fenêtre « Autoriser » ou l'appairage tient lieu d'accord.
  if (!Array.isArray(accordees)) return true;
  return COLLECTE.every((type) => accordees.includes(type));
}
