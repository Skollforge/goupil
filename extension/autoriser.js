// =============================================================================
//  autoriser.js — réponse à la question « Autoriser / Refuser »
// =============================================================================
"use strict";

const TEXTES = {
  fr: {
    titre: "Claude demande l'accès à Firefox",
    question: "Un client Claude (par exemple Claude Code) veut piloter ce Firefox à travers Goupil.",
    portee: "Il n'agira que dans le groupe d'onglets « Claude », jamais sur tes sites interdits, et n'écrira jamais dans un champ de mot de passe. Tu pourras retirer cet accès à tout moment dans les options de Goupil.",
    prudence: "Si tu n'as rien demandé de tel, refuse.",
    codeIntro: "Code d'appairage :",
    codeConsigne: "Claude doit afficher exactement le même code. S'il est différent, refuse : un autre programme s'interpose.",
    refuser: "Refuser", autoriser: "Autoriser",
  },
  en: {
    titre: "Claude asks for access to Firefox",
    question: "A Claude client (for example Claude Code) wants to drive this Firefox through Goupil.",
    portee: "It will only act in the “Claude” tab group, never on your blocked sites, and will never type into a password field. You can remove this access at any time in Goupil's options.",
    prudence: "If you did not ask for this, refuse.",
    codeIntro: "Pairing code:",
    codeConsigne: "Claude must show exactly the same code. If it differs, refuse: another program is in between.",
    refuser: "Refuse", autoriser: "Allow",
  },
};
const T = (navigator.language || "").toLowerCase().startsWith("fr") ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = T === TEXTES.fr ? "fr" : "en";
for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t];

// Boucle locale : le code de l'appairage, mis là par background.js (6 chiffres seulement)
const code = new URLSearchParams(location.search).get("code") || "";
if (/^\d{3} \d{3}$/.test(code)) {
  document.getElementById("code").textContent = code;
  document.getElementById("bloc-code").hidden = false;
}

function repondre(accepte) {
  // La page d'arrière-plan ferme la fenêtre après avoir reçu la réponse
  browser.runtime.sendMessage({ type: "reponseAccord", accepte });
}
document.getElementById("refuser").addEventListener("click", () => repondre(false));
document.getElementById("autoriser").addEventListener("click", () => repondre(true));
