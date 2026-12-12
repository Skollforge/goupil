// =============================================================================
//  appairer.js — la fenêtre d'appairage par la boucle locale
//
//  Le code de Claude doit être TAPÉ ici (le comparer à l'œil ne suffisait
//  pas : on a vu quelqu'un valider sans regarder). Ce n'est qu'avec le bon
//  code que Firefox montre le sien, que l'utilisateur donne à Claude : chacun
//  des deux sait alors qu'il parle au vrai autre, sans personne entre eux.
// =============================================================================
"use strict";

const TEXTES = {
  fr: {
    bandeau: "🦊 Firefox · extension Goupil",
    titre: "Appairage avec Claude",
    question: "Claude veut piloter ce Firefox par la boucle locale (Firefox en Flatpak ou en Snap).",
    saisie: "Tape ici le code à 6 chiffres que Claude t'affiche dans ta conversation :",
    valider: "Valider", refuser: "Refuser",
    faux: (n) => `Ce n'est pas le code de Claude. Encore ${n} essai(s).`,
    format: "Il faut les 6 chiffres du code de Claude (ce n'est pas compté comme un essai).",
    bonCode: "✅ Bon code : c'est bien ton Claude.",
    donner: "Donne maintenant ce code à Claude, dans ta conversation :",
    fermeture: "Cette fenêtre se fermera d'elle-même quand Claude l'aura reçu.",
    portee: "Claude n'agira que dans le groupe d'onglets « Claude », jamais sur tes sites interdits, et n'écrira jamais dans un champ de mot de passe. Tu pourras retirer cet accès à tout moment dans les options de Goupil.",
    prudence: "Si tu n'as rien demandé à Claude, ou si Claude n'affiche aucun code : Refuser (un autre programme essaie de se faire passer pour lui).",
    decompte: (s) => `Sans réponse, refus automatique dans ${s} s.`,
    collecteRefusee: "Sans la lecture des pages, Claude ne pourrait rien faire : valide de nouveau et accepte-la dans la question de Firefox, ou Refuser.",
  },
  en: {
    bandeau: "🦊 Firefox · Goupil extension",
    titre: "Pairing with Claude",
    question: "Claude wants to drive this Firefox through the local loopback (Firefox as a Flatpak or a Snap).",
    saisie: "Type here the 6-digit code that Claude shows you in your conversation:",
    valider: "Confirm", refuser: "Refuse",
    faux: (n) => `That is not Claude's code. ${n} attempt(s) left.`,
    format: "Claude's code has 6 digits (this does not count as an attempt).",
    bonCode: "✅ Right code: this is your Claude.",
    donner: "Now give this code to Claude, in your conversation:",
    fermeture: "This window will close by itself once Claude has received it.",
    portee: "Claude will only act in the “Claude” tab group, never on your blocked sites, and will never type into a password field. You can remove this access at any time in Goupil's options.",
    prudence: "If you did not ask Claude for anything, or if Claude shows no code: Refuse (another program is trying to pose as Claude).",
    decompte: (s) => `No answer: refused automatically in ${s} s.`,
    collecteRefusee: "Without page reading, Claude could not do anything: confirm again and accept it in Firefox's question, or Refuse.",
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

const saisie = document.getElementById("saisie");
const erreur = document.getElementById("erreur");

function montrerCodeFirefox(code) {
  document.getElementById("etape1").hidden = true;
  document.getElementById("etape2").hidden = false;
  document.getElementById("code-firefox").textContent = code;
  ajusterHauteur();
}

// Rouverte (ou rechargée) au milieu : on reprend où on en était
browser.runtime.sendMessage({ type: "appairageEtat" }).then((e) => {
  if (!e || !e.actif) window.close();
  else if (e.codeFirefox) montrerCodeFirefox(e.codeFirefox);
});

document.getElementById("etape1").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  // Pas 6 chiffres (champ vide, clavier en majuscules…) : on le dit sans
  // consommer d'essai, ce n'est pas une tentative de deviner le code
  if (saisie.value.replace(/\D/g, "").length !== 6) {
    erreur.textContent = T.format;
    erreur.hidden = false;
    ajusterHauteur();
    saisie.focus();
    return;
  }
  // La lecture des pages, demandée à Firefox avant tout « await » (il faut
  // être encore dans le clic). Refusée : on ne consomme pas d'essai, on le dit.
  if (!(await demanderCollecte())) {
    erreur.textContent = T.collecteRefusee;
    erreur.hidden = false;
    ajusterHauteur();
    return;
  }
  const r = await browser.runtime.sendMessage({ type: "codeClaude", code: saisie.value });
  if (r && r.ok) {
    montrerCodeFirefox(r.codeFirefox);
  } else {
    erreur.textContent = T.faux(r ? r.reste : 0);
    erreur.hidden = false;
    ajusterHauteur();
    saisie.value = "";
    saisie.focus();
  }
});
document.getElementById("refuser").addEventListener("click", () => {
  browser.runtime.sendMessage({ type: "appairageRefus" });
});

// Compte à rebours : background.js abandonne de lui-même au bout de 5 minutes
let reste = 295;
const decompte = document.getElementById("decompte");
decompte.textContent = T.decompte(reste);
setInterval(() => {
  reste = Math.max(0, reste - 1);
  decompte.textContent = T.decompte(reste);
}, 1000);
