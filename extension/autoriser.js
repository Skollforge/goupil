// =============================================================================
//  autoriser.js — réponse à la question « Autoriser / Refuser »
//
//  Cette fenêtre doit se lire sans hésiter comme une fenêtre de FIREFOX (on
//  a vu, en vrai, quelqu'un la prendre pour une fenêtre de Claude et cliquer
//  sans comparer) : bandeau « Firefox · Goupil », la consigne de comparer
//  avec Claude, et un compte à rebours (sans réponse, c'est un refus).
// =============================================================================
"use strict";

const TEXTES = {
  fr: {
    bandeau: "🦊 Firefox · extension Goupil",
    titre: "Un client Claude veut piloter ce Firefox",
    titreCode: "Appairage avec Claude",
    question: "Un client Claude (par exemple Claude Code) veut piloter ce Firefox à travers Goupil.",
    questionCode: "Un programme se présente comme Claude et veut piloter ce Firefox, par la boucle locale.",
    portee: "Il n'agira que dans le groupe d'onglets « Claude », jamais sur tes sites interdits, et n'écrira jamais dans un champ de mot de passe. Tu pourras retirer cet accès à tout moment dans les options de Goupil.",
    prudence: "Si tu n'as rien demandé de tel, refuse.",
    codeIntro: "Code affiché ici, dans Firefox :",
    codeConsigne: "Regarde maintenant le code affiché dans Claude, dans ta conversation. Identique : Autoriser. Différent, ou rien demandé : Refuser (un autre programme s'interpose).",
    decompte: (s) => `Sans réponse, refus automatique dans ${s} s.`,
    refuser: "Refuser", autoriser: "Autoriser",
  },
  en: {
    bandeau: "🦊 Firefox · Goupil extension",
    titre: "A Claude client wants to drive this Firefox",
    titreCode: "Pairing with Claude",
    question: "A Claude client (for example Claude Code) wants to drive this Firefox through Goupil.",
    questionCode: "A program presents itself as Claude and wants to drive this Firefox, through the local loopback.",
    portee: "It will only act in the “Claude” tab group, never on your blocked sites, and will never type into a password field. You can remove this access at any time in Goupil's options.",
    prudence: "If you did not ask for this, refuse.",
    codeIntro: "Code shown here, in Firefox:",
    codeConsigne: "Now look at the code shown in Claude, in your conversation. Same: Allow. Different, or you asked for nothing: Refuse (another program is in between).",
    decompte: (s) => `No answer: refused automatically in ${s} s.`,
    refuser: "Refuse", autoriser: "Allow",
  },
};
const T = (navigator.language || "").toLowerCase().startsWith("fr") ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = T === TEXTES.fr ? "fr" : "en";

// Boucle locale : le code de l'appairage, mis là par background.js (6 chiffres seulement)
const code = new URLSearchParams(location.search).get("code") || "";
const avecCode = /^\d{3} \d{3}$/.test(code);
if (avecCode) {
  document.getElementById("code").textContent = code;
  document.getElementById("bloc-code").hidden = false;
  document.querySelector("h1").dataset.t = "titreCode";
  document.getElementById("question").dataset.t = "questionCode";
}
for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t];
document.title = `${T.bandeau} — ${avecCode ? T.titreCode : T.titre}`;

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
document.getElementById("autoriser").addEventListener("click", () => repondre(true));
