// Page d'options : port du pont et interrupteur de pause.
// Les valeurs sont dans storage.local ; background.js les surveille.
"use strict";

const champPort = document.getElementById("port");
const champPause = document.getElementById("pause");
const etat = document.getElementById("etat");

async function charger() {
  const { port = 47615, pause = false } = await browser.storage.local.get(["port", "pause"]);
  champPort.value = port;
  champPause.checked = pause;
  const { connecte } = await browser.runtime.sendMessage({ type: "etat" });
  etat.textContent = connecte ? "Connecté au pont ✅" : "Non connecté au pont ❌";
}

document.getElementById("enregistrer").addEventListener("click", async () => {
  const port = parseInt(champPort.value, 10);
  if (!(port >= 1024 && port <= 65535)) {
    etat.textContent = "Port invalide (1024 à 65535).";
    return;
  }
  await browser.storage.local.set({ port, pause: champPause.checked });
  setTimeout(charger, 1500);
});

charger();
