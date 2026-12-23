// Script de la page de test : note ce que la page « voit » des actions
"use strict";
window.etatTest = { clics: 0, touches: [], soumis: false };
const journal = (t) => { document.getElementById("journal").textContent += t + " | "; };

document.getElementById("carte").addEventListener("click", () => { window.etatTest.clics++; journal("carte cliquée"); });
// Bouton « tardif », comme la grille de Proton Calendar : il n'écoute le
// relâchement qu'APRÈS le mousedown, au tour suivant de la boucle (effet React).
// Un clic où mousedown et mouseup arrivent d'un seul coup ne le déclenche pas.
document.getElementById("tardif").addEventListener("mousedown", () => {
  setTimeout(() => {
    document.addEventListener("mouseup", () => journal("tardif cliqué"), { once: true });
  }, 0);
});
// Bouton « remplacé », comme les jours d'un sélecteur de date React : au
// mousedown, la page le remplace par un nouvel élément identique. Seul le
// remplaçant écoute le click ; un click envoyé au nœud détaché est perdu.
function poserRemplace(ancien) {
  ancien.addEventListener("mousedown", () => {
    const neuf = ancien.cloneNode(true);
    neuf.addEventListener("click", () => journal("remplacé cliqué"));
    poserRemplace(neuf);
    ancien.replaceWith(neuf);
  });
}
poserRemplace(document.getElementById("remplace"));
document.getElementById("nom").addEventListener("input", (e) => journal("input nom=" + e.target.value));
document.addEventListener("keydown", (e) => window.etatTest.touches.push(e.key));
document.getElementById("formulaire").addEventListener("submit", (e) => {
  e.preventDefault();
  window.etatTest.soumis = true;
  journal("formulaire soumis");
});
// Géométrie de la carte, lisible par get_page_text (test du clic par coordonnées)
function geometrie() {
  const r = document.getElementById("carte").getBoundingClientRect();
  document.getElementById("geo").textContent =
    `geo ${Math.round(r.x + r.width / 2)} ${Math.round(r.y + r.height / 2)} ${innerWidth} ${innerHeight} geo`;
}
geometrie();
addEventListener("resize", geometrie);
addEventListener("scroll", geometrie);
console.log("page de test chargée");
console.error("erreur de test volontaire");
