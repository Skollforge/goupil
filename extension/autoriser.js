// =============================================================================
//  autoriser.js — réponse à la question « Autoriser / Refuser »
//
//  (trajet direct). Elle doit se lire sans hésiter comme une fenêtre de
//  FIREFOX : bandeau « Firefox · Goupil », et un compte à rebours (sans
//  réponse, c'est un refus).
// =============================================================================
"use strict";

const TEXTES = {
  fr: {
    bandeau: "🦊 Firefox · extension Goupil",
    titre: "Un client Claude veut piloter ce Firefox",
    question: "Un client Claude (par exemple Claude Code) veut piloter ce Firefox à travers Goupil.",
    portee: "Il n'agira que dans le groupe d'onglets « Claude », jamais sur tes sites interdits, et n'écrira jamais dans un champ de mot de passe. Tu pourras retirer cet accès à tout moment dans les options de Goupil.",
    prudence: "Si tu n'as rien demandé de tel, refuse.",
    collecteRefusee: "Sans la lecture des pages, Claude ne pourrait rien faire : clique de nouveau « Autoriser » et accepte-la dans la question de Firefox, ou Refuser.",
    decompte: (s) => `Sans réponse, refus automatique dans ${s} s.`,
    refuser: "Refuser", autoriser: "Autoriser",
  },
  en: {
    bandeau: "🦊 Firefox · Goupil extension",
    titre: "A Claude client wants to drive this Firefox",
    question: "A Claude client (for example Claude Code) wants to drive this Firefox through Goupil.",
    portee: "It will only act in the “Claude” tab group, never on your blocked sites, and will never type into a password field. You can remove this access at any time in Goupil's options.",
    prudence: "If you did not ask for this, refuse.",
    collecteRefusee: "Without page reading, Claude could not do anything: click “Allow” again and accept it in Firefox's question, or Refuse.",
    decompte: (s) => `No answer: refused automatically in ${s} s.`,
    refuser: "Refuse", autoriser: "Allow",
  },
};
const T = (navigator.language || "").toLowerCase().startsWith("fr") ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = T === TEXTES.fr ? "fr" : "en";

for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t];
document.getElementById("pourquoi").textContent = TEXTE_COLLECTE;
document.title = `${T.bandeau} — ${T.titre}`;

// La fenêtre s'ajuste à son contenu : selon le bureau (GNOME…), la barre de
// titre et les bords mangent une partie de la hauteur demandée, et les
// boutons du bas se retrouvaient coupés
async function ajusterHauteur() {
  const manque = document.documentElement.scrollHeight - window.innerHeight;
  if (manque <= 0) return;
  const fenetre = await browser.windows.getCurrent();
  await browser.windows.update(fenetre.id, { height: fenetre.height + manque + 8 }).catch(() => {});
}
window.addEventListener("load", ajusterHauteur);

// Compte à rebours : background.js refuse de lui-même au bout de 2 minutes
let reste = 115;
const decompte = document.getElementById("decompte");
decompte.textContent = T.decompte(reste);
setInterval(() => {
  reste = Math.max(0, reste - 1);
  decompte.textContent = T.decompte(reste);
}, 1000);

function repondre(accepte) {
  // La page d'arrière-plan ferme la fenêtre après avoir reçu la réponse
  browser.runtime.sendMessage({ type: "reponseAccord", accepte });
}
document.getElementById("refuser").addEventListener("click", () => repondre(false));
// « Autoriser » demande d'abord la lecture des pages à Firefox (directement
// dans le clic : Firefox l'exige). Refusée là : on l'explique et on laisse
// réessayer (un Claude branché qui ne pourrait rien faire ne servirait à
// rien) ; « Refuser » ou le délai restent les seuls refus.
document.getElementById("autoriser").addEventListener("click", () => {
  demanderCollecte().then((accorde) => {
    if (accorde) {
      repondre(true);
    } else {
      document.getElementById("collecteRefusee").hidden = false;
      ajusterHauteur();
    }
  });
});
