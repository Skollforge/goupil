// =============================================================================
//  collecte.js — la fenêtre « Lecture des pages » : Claude a demandé une
//  action, mais la lecture des pages n'est pas accordée dans Firefox.
// =============================================================================
"use strict";

const TEXTES = {
  fr: {
    bandeau: "🦊 Firefox · extension Goupil",
    titre: "Claude ne peut pas encore lire les pages",
    question: "Claude a demandé une action dans Firefox, mais la lecture des pages n'est pas accordée à Goupil.",
    retrait: "Tu pourras retirer cet accord à tout moment : Modules complémentaires → Goupil → Permissions et données.",
    refus: "Pas accordé : Claude ne pourra rien faire dans Firefox tant que tu ne l'auras pas accordé.",
    plustard: "Plus tard", accorder: "Accorder",
  },
  en: {
    bandeau: "🦊 Firefox · Goupil extension",
    titre: "Claude cannot read pages yet",
    question: "Claude asked for an action in Firefox, but page reading is not granted to Goupil.",
    retrait: "You can withdraw this consent at any time: Add-ons → Goupil → Permissions and data.",
    refus: "Not granted: Claude cannot do anything in Firefox until you grant it.",
    plustard: "Later", accorder: "Grant",
  },
};
const T = (navigator.language || "").toLowerCase().startsWith("fr") ? TEXTES.fr : TEXTES.en;
document.documentElement.lang = T === TEXTES.fr ? "fr" : "en";
for (const el of document.querySelectorAll("[data-t]")) el.textContent = T[el.dataset.t];
document.getElementById("pourquoi").textContent = TEXTE_COLLECTE;
document.title = `${T.bandeau} — ${T.titre}`;

// La fenêtre s'ajuste à son contenu (barre de titre plus ou moins haute selon le bureau)
async function ajusterHauteur() {
  const manque = document.documentElement.scrollHeight - window.innerHeight;
  if (manque <= 0) return;
  const fenetre = await browser.windows.getCurrent();
  await browser.windows.update(fenetre.id, { height: fenetre.height + manque + 8 }).catch(() => {});
}
window.addEventListener("load", ajusterHauteur);

document.getElementById("accorder").addEventListener("click", () => {
  // Directement dans le clic : Firefox l'exige
  demanderCollecte().then((accorde) => {
    if (accorde) {
      window.close();
    } else {
      document.getElementById("refus").hidden = false;
      ajusterHauteur();
    }
  });
});
document.getElementById("plustard").addEventListener("click", () => window.close());
