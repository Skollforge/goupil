// Script de la page de test : note ce que la page « voit » des actions
"use strict";
window.etatTest = { clics: 0, touches: [], soumis: false };
const journal = (t) => { document.getElementById("journal").textContent += t + " | "; };

document.getElementById("carte").addEventListener("click", () => { window.etatTest.clics++; journal("carte cliquée"); });
document.getElementById("nom").addEventListener("input", (e) => journal("input nom=" + e.target.value));
document.addEventListener("keydown", (e) => window.etatTest.touches.push(e.key));
document.getElementById("formulaire").addEventListener("submit", (e) => {
  e.preventDefault();
  window.etatTest.soumis = true;
  journal("formulaire soumis");
});
console.log("page de test chargée");
console.error("erreur de test volontaire");
