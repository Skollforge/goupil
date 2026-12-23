// =============================================================================
//  content.js — script injecté dans chaque page (cadre principal)
//
//  - journal de la console de la page (dès le début du chargement) ;
//  - arbre d'accessibilité simplifié avec références « ref_N » ;
//  - recherche d'éléments, texte de la page, remplissage de formulaires ;
//  - clics, survol, glisser, défilement, saisie et touches (évènements
//    simulés : Firefox n'offre pas d'API de saisie « réelle » aux extensions).
//
//  Il tourne dans le monde isolé de l'extension : il voit le DOM de la page,
//  mais la page ne le voit pas et ne peut pas l'appeler.
// =============================================================================
"use strict";

(() => {
  // Évite une double installation (déclaration + injection de secours)
  if (window.__goupil) return;
  window.__goupil = true;

  // ---------------------------------------------------------------------------
  //  Journal de la console
  // ---------------------------------------------------------------------------
  const consoleJournal = [];
  const CONSOLE_MAX = 300;
  let consoleCoupee = false;   // site interdit : on ne note rien du tout

  // Sur un site interdit, Goupil ne garde même pas la console en mémoire
  // (liste déjà normalisée par les options ; relue si elle change)
  function couperSiInterdit(sitesInterdits) {
    const hote = location.hostname.toLowerCase().replace(/\.$/, "");
    const liste = (sitesInterdits || []).map((d) => String(d).toLowerCase().replace(/\.$/, ""));
    if (liste.some((d) => hote === d || hote.endsWith("." + d))) {
      consoleCoupee = true;
      consoleJournal.length = 0;
    }
  }
  browser.storage.local.get("sitesInterdits").then(({ sitesInterdits }) => couperSiInterdit(sitesInterdits), () => {});
  browser.storage.onChanged.addListener((changes, zone) => {
    if (zone === "local" && changes.sitesInterdits) couperSiInterdit(changes.sitesInterdits.newValue);
  });

  // Aperçu BORNÉ d'une valeur : jamais d'objet sérialisé en entier (une page
  // qui logue un gros état à chaque image ne doit pas ramer à cause de nous)
  function apercu(v, profondeur = 0) {
    if (v === null || typeof v !== "object") {
      return typeof v === "string" ? JSON.stringify(v.slice(0, 200)) : String(v);
    }
    if (profondeur >= 2) return Array.isArray(v) ? "[…]" : "{…}";
    if (Array.isArray(v)) {
      const elements = v.slice(0, 10).map((x) => apercu(x, profondeur + 1));
      return `[${elements.join(", ")}${v.length > 10 ? `, … (${v.length})` : ""}]`;
    }
    const cles = Object.keys(v);
    const paires = cles.slice(0, 10).map((k) => `${k}: ${apercu(v[k], profondeur + 1)}`);
    return `{${paires.join(", ")}${cles.length > 10 ? ", …" : ""}}`;
  }

  function formaterValeur(v) {
    try {
      if (typeof v === "string") return v.slice(0, 2000);
      if (v instanceof Error || (v && typeof v.message === "string" && typeof v.stack === "string")) return `${v.name || "Error"}: ${v.message}`;
      if (v && typeof v === "object") return apercu(v).slice(0, 2000);
      return String(v);
    } catch {
      return "[valeur illisible]";
    }
  }

  function noterConsole(niveau, valeurs) {
    if (consoleCoupee) return;
    consoleJournal.push({ niveau, texte: valeurs.map(formaterValeur).join(" ").slice(0, 5000), t: Date.now() });
    if (consoleJournal.length > CONSOLE_MAX) consoleJournal.shift();
  }

  try {
    // On enveloppe les fonctions console de la PAGE (via wrappedJSObject) :
    // exportFunction rend notre fonction appelable depuis la page.
    const consolePage = window.wrappedJSObject.console;
    for (const niveau of ["log", "info", "warn", "error", "debug"]) {
      const original = consolePage[niveau];
      consolePage[niveau] = exportFunction(function (...valeurs) {
        try { noterConsole(niveau, valeurs); } catch {}
        // Arguments passés un par un : un tableau créé ici n'est pas lisible
        // par la page (cloisonnement Xray de Firefox)
        return original.call(consolePage, ...valeurs);
      }, window);
    }
  } catch {}
  window.addEventListener("error", (e) => {
    noterConsole("exception", [`${e.message}${e.filename ? ` (${e.filename}:${e.lineno}:${e.colno})` : ""}`]);
  });
  window.addEventListener("unhandledrejection", (e) => {
    noterConsole("exception", ["Promesse rejetée non gérée :", e.reason]);
  });

  // ---------------------------------------------------------------------------
  //  Références ref_N (stables tant que l'élément existe)
  // ---------------------------------------------------------------------------
  let compteurRef = 0;
  const refVersElement = new Map();      // "ref_N" → WeakRef(élément)
  const elementVersRef = new WeakMap();  // élément → "ref_N"
  let seuilMenage = 20000;               // taille qui déclenche l'oubli des références mortes

  function refDe(el) {
    let ref = elementVersRef.get(el);
    if (!ref) {
      // Longue session sur une page qui recrée sans cesse ses éléments : on
      // oublie de temps en temps les références des éléments disparus
      if (refVersElement.size >= seuilMenage) {
        for (const [r, faible] of refVersElement) {
          const ancien = faible.deref();
          if (!ancien || !ancien.isConnected) refVersElement.delete(r);
        }
        // Tout encore vivant : prochain ménage plus loin (pas un parcours à chaque ref)
        seuilMenage = Math.max(20000, refVersElement.size * 2);
      }
      ref = `ref_${++compteurRef}`;
      elementVersRef.set(el, ref);
      refVersElement.set(ref, new WeakRef(el));
    }
    return ref;
  }

  function elementDe(ref) {
    const faible = refVersElement.get(ref);
    const el = faible && faible.deref();
    if (!el || !el.isConnected) throw new Error(`Référence ${ref} introuvable ou périmée : relancer read_page ou find.`);
    return el;
  }

  // ---------------------------------------------------------------------------
  //  Rôles et noms (approximation de l'arbre d'accessibilité)
  // ---------------------------------------------------------------------------
  const ROLES_INTERACTIFS = new Set([
    "link", "button", "textbox", "searchbox", "checkbox", "radio", "combobox", "listbox",
    "slider", "spinbutton", "switch", "tab", "menuitem", "menuitemcheckbox",
    "menuitemradio", "option", "treeitem", "clickable",
  ]);
  // Rôles dont le nom vient du texte contenu (pas besoin de répéter ce texte)
  const NOM_PAR_TEXTE = new Set([
    "link", "button", "heading", "tab", "menuitem", "menuitemcheckbox", "menuitemradio",
    "option", "treeitem", "clickable", "switch", "label", "columnheader",
  ]);
  const IGNORES = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "META", "LINK", "BASE", "TITLE"]);

  function roleInput(el) {
    const type = (el.getAttribute("type") || "text").toLowerCase();
    switch (type) {
      case "hidden": return null;
      case "button": case "submit": case "reset": case "image": case "file": return "button";
      case "checkbox": return "checkbox";
      case "radio": return "radio";
      case "range": return "slider";
      case "number": return "spinbutton";
      case "search": return "searchbox";
      default: return "textbox";
    }
  }

  function roleDe(el) {
    const explicite = (el.getAttribute("role") || "").trim().split(/\s+/)[0];
    if (explicite && explicite !== "presentation" && explicite !== "none" && explicite !== "generic") return explicite;
    switch (el.tagName) {
      case "A": case "AREA": return el.hasAttribute("href") ? "link" : null;
      case "BUTTON": case "SUMMARY": return "button";
      case "INPUT": return roleInput(el);
      case "TEXTAREA": return "textbox";
      case "SELECT": return el.multiple || el.size > 1 ? "listbox" : "combobox";
      case "OPTION": return "option";
      case "H1": case "H2": case "H3": case "H4": case "H5": case "H6": return "heading";
      case "IMG": return el.getAttribute("alt") === "" ? null : "img";
      case "SVG": case "svg": return el.getAttribute("aria-label") ? "img" : null;
      case "NAV": return "navigation";
      case "MAIN": return "main";
      case "HEADER": return el.closest("article, section, main, aside, nav") ? null : "banner";
      case "FOOTER": return el.closest("article, section, main, aside, nav") ? null : "contentinfo";
      case "ASIDE": return "complementary";
      case "FORM": return "form";
      case "ARTICLE": return "article";
      case "SECTION": return el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby") ? "region" : null;
      case "DIALOG": return "dialog";
      case "TABLE": return "table";
      case "TR": return "row";
      case "TD": return "cell";
      case "TH": return "columnheader";
      case "UL": case "OL": return "list";
      case "LI": return "listitem";
      case "LABEL": return "label";
      case "IFRAME": return "iframe";
      case "VIDEO": return "video";
      case "AUDIO": return "audio";
    }
    if (el.isContentEditable && (!el.parentElement || !el.parentElement.isContentEditable)) return "textbox";
    return null;
  }

  // Éléments sans rôle mais cliquables (div avec curseur « main », tabindex…)
  function estCliquableGenerique(el, style) {
    if (el.hasAttribute("onclick")) return true;
    const tab = el.getAttribute("tabindex");
    if (tab !== null && parseInt(tab, 10) >= 0) return true;
    if (style.cursor === "pointer") {
      const parent = el.parentElement;
      return !parent || getComputedStyle(parent).cursor !== "pointer";
    }
    return false;
  }

  const compacter = (s, max = 150) => {
    const t = String(s || "").replace(/\s+/g, " ").trim();
    return t.length > max ? t.slice(0, max - 1) + "…" : t;
  };

  function texteDe(el) {
    // innerText respecte la mise en page ; textContent en secours
    return compacter(el.innerText !== undefined ? el.innerText : el.textContent);
  }

  function nomDe(el, role) {
    const idsLabel = el.getAttribute("aria-labelledby");
    if (idsLabel) {
      const texte = idsLabel.split(/\s+/).map((id) => {
        const cible = el.getRootNode().getElementById ? el.getRootNode().getElementById(id) : document.getElementById(id);
        return cible ? texteDe(cible) : "";
      }).join(" ");
      if (texte.trim()) return compacter(texte);
    }
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return compacter(aria);
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") {
      if (el.labels && el.labels.length) {
        const t = texteDe(el.labels[0]);
        if (t) return t;
      }
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (["submit", "button", "reset"].includes(type) && el.value) return compacter(el.value);
      if (type === "image" && el.alt) return compacter(el.alt);
      if (el.placeholder) return compacter(el.placeholder);
    }
    if (el.tagName === "IMG" || el.tagName === "AREA") {
      if (el.alt) return compacter(el.alt);
    }
    if (role && NOM_PAR_TEXTE.has(role)) {
      const t = texteDe(el);
      if (t) return t;
      // Bouton icône : on cherche une image ou un SVG nommé à l'intérieur
      const interne = el.querySelector("img[alt], [aria-label], svg title");
      if (interne) return compacter(interne.getAttribute("alt") || interne.getAttribute("aria-label") || interne.textContent);
    }
    if (el.tagName === "IFRAME" && el.title) return compacter(el.title);
    const titre = el.getAttribute("title");
    if (titre && titre.trim()) return compacter(titre);
    return "";
  }

  function details(el, role, nom) {
    const morceaux = [];
    if (role === "heading") {
      const niveau = el.getAttribute("aria-level") || (/^H(\d)$/.exec(el.tagName) || [])[1];
      if (niveau) morceaux.push(`level=${niveau}`);
    }
    if (role === "link" && el.href) morceaux.push(`href="${compacter(el.href, 200)}"`);
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (type && !["text", "submit", "button", "checkbox", "radio"].includes(type)) morceaux.push(`type=${type}`);
      if (["checkbox", "radio"].includes(type)) morceaux.push(el.checked ? "checked" : "unchecked");
      else if (estMotDePasse(el)) { if (el.value) morceaux.push('value="••••"'); }
      else if (el.value && !["submit", "button", "reset"].includes(type)) morceaux.push(`value="${compacter(el.value, 100)}"`);
      if (el.placeholder && el.placeholder !== nom) morceaux.push(`placeholder="${compacter(el.placeholder, 80)}"`);
    }
    if (el.tagName === "SELECT") {
      const choisies = [...el.selectedOptions].map((o) => compacter(o.text, 60));
      morceaux.push(`value="${choisies.join(", ")}"`);
      const options = [...el.options].slice(0, 30).map((o) => compacter(o.text, 40));
      morceaux.push(`options=[${options.map((o) => `"${o}"`).join(", ")}${el.options.length > 30 ? ", …" : ""}]`);
    }
    if (el.isContentEditable && role === "textbox" && el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") {
      const t = texteDe(el);
      if (t) morceaux.push(`value="${compacter(t, 100)}"`);
    }
    for (const etat of ["aria-checked", "aria-selected", "aria-expanded", "aria-pressed"]) {
      const v = el.getAttribute(etat);
      if (v !== null) morceaux.push(`${etat.slice(5)}=${v}`);
    }
    if (el.disabled || el.getAttribute("aria-disabled") === "true") morceaux.push("disabled");
    if (el.tagName === "IFRAME") morceaux.push("(contenu non exploré)");
    return morceaux.length ? " " + morceaux.join(" ") : "";
  }

  // Enfants dans l'ordre d'affichage (Shadow DOM compris, même fermé)
  function enfantsDe(noeud) {
    if (noeud.nodeType === Node.ELEMENT_NODE) {
      if (noeud.tagName === "SLOT") {
        const assignes = noeud.assignedNodes({ flatten: true });
        if (assignes.length) return assignes;
      }
      const ombre = noeud.openOrClosedShadowRoot || noeud.shadowRoot;
      if (ombre) return [...ombre.childNodes];
    }
    return [...noeud.childNodes];
  }

  // ---------------------------------------------------------------------------
  //  Parcours de la page : produit les lignes de l'arbre
  //  mode "all" : structure + texte ; "interactive" : éléments actionnables
  // ---------------------------------------------------------------------------
  function parcourir(racine, { mode = "all", profondeurMax = 15, surElement } = {}) {
    const lignes = [];
    const interactifSeul = mode === "interactive";

    function visiter(noeud, profondeur, texteCouvert) {
      if (noeud.nodeType === Node.TEXT_NODE) {
        if (interactifSeul || texteCouvert) return;
        const t = compacter(noeud.textContent, 300);
        if (t) lignes.push(`${"  ".repeat(profondeur)}text "${t}"`);
        return;
      }
      if (noeud.nodeType !== Node.ELEMENT_NODE && noeud.nodeType !== Node.DOCUMENT_FRAGMENT_NODE) return;
      if (noeud.nodeType === Node.ELEMENT_NODE) {
        const el = noeud;
        if (IGNORES.has(el.tagName)) return;
        if (el.getAttribute("aria-hidden") === "true") return;
        if (el.checkVisibility && !el.checkVisibility()) return; // display:none…
        const style = getComputedStyle(el);
        const visible = style.visibility !== "hidden" && style.visibility !== "collapse";

        let role = roleDe(el);
        if (!role && visible && estCliquableGenerique(el, style)) role = "clickable";
        let emis = false;
        if (role && visible) {
          const interactif = ROLES_INTERACTIFS.has(role) || el.tagName === "IFRAME";
          const nom = nomDe(el, role);
          // Mode "all" : on garde la structure, sauf images et étiquettes sans nom
          const utile = interactif || !!nom || !["img", "label"].includes(role);
          if ((interactifSeul ? interactif : utile)) {
            const ref = refDe(el);
            const ligne = `${"  ".repeat(profondeur)}${role}${nom ? ` "${nom}"` : ""} [${ref}]${details(el, role, nom)}`;
            lignes.push(ligne);
            if (surElement) surElement(el, role, nom, ligne);
            emis = true;
            if (NOM_PAR_TEXTE.has(role) && nom) texteCouvert = true;
          }
        }
        if (el.tagName === "IFRAME" || el.tagName === "SELECT") return; // options déjà résumées
        const suivante = emis ? profondeur + 1 : profondeur;
        if (suivante > profondeurMax) return;
        for (const enfant of enfantsDe(el)) visiter(enfant, suivante, texteCouvert);
        return;
      }
      for (const enfant of enfantsDe(noeud)) visiter(enfant, profondeur, texteCouvert);
    }

    visiter(racine, 0, false);
    return lignes;
  }

  function entete() {
    const s = document.scrollingElement || document.documentElement;
    return `Page : ${document.title}\nURL : ${location.href}\n` +
      `Fenêtre : ${innerWidth}×${innerHeight} px CSS, défilement ${Math.round(scrollX)},${Math.round(scrollY)} ` +
      `sur ${s.scrollWidth}×${s.scrollHeight}\n`;
  }

  function couper(texte, max) {
    if (texte.length <= max) return texte;
    const coupe = texte.lastIndexOf("\n", max);
    return texte.slice(0, coupe > 0 ? coupe : max) +
      `\n\n[… tronqué : ${texte.length} caractères au total. Passer un max_chars plus grand, ou utiliser depth / ref_id / filter:"interactive".]`;
  }

  function lirePage({ filter = "all", depth = 15, ref_id, max_chars = 50000 }) {
    const racine = ref_id ? elementDe(ref_id) : (document.body || document.documentElement);
    const lignes = parcourir(racine, { mode: filter, profondeurMax: depth });
    const corps = lignes.length ? lignes.join("\n") : "(aucun élément trouvé)";
    return couper(entete() + "\n" + corps, max_chars);
  }

  // ---------------------------------------------------------------------------
  //  find : recherche par mots-clés (pas de modèle de langue ici)
  // ---------------------------------------------------------------------------
  const sansAccents = (s) => String(s || "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  const SYNONYMES = {
    button: ["button", "clickable"], bouton: ["button", "clickable"], btn: ["button"],
    link: ["link"], lien: ["link"],
    search: ["searchbox", "textbox", "combobox"], recherche: ["searchbox", "textbox", "combobox"],
    input: ["textbox", "searchbox", "combobox", "spinbutton"], field: ["textbox", "searchbox", "combobox"],
    champ: ["textbox", "searchbox", "combobox"], box: ["textbox", "searchbox", "checkbox"],
    bar: ["textbox", "searchbox"], barre: ["textbox", "searchbox"],
    checkbox: ["checkbox", "switch"], case: ["checkbox"], dropdown: ["combobox", "listbox", "button"],
    menu: ["menuitem", "button", "combobox"], tab: ["tab"], onglet: ["tab"], image: ["img"], img: ["img"],
    heading: ["heading"], titre: ["heading"], title: ["heading"],
  };
  const MOTS_VIDES = new Set(["the", "a", "an", "of", "to", "in", "on", "for", "le", "la", "les", "de", "du", "des", "un", "une", "au", "aux", "et", "with", "avec"]);

  function trouver(query) {
    const mots = sansAccents(query).split(/[^\p{L}\p{N}@._-]+/u).filter((m) => m.length > 1 && !MOTS_VIDES.has(m));
    if (!mots.length) throw new Error("Requête vide.");
    const resultats = [];
    parcourir(document.body || document.documentElement, {
      mode: "all",
      profondeurMax: 1000,
      surElement(el, role, nom, ligne) {
        // Jamais la valeur d'un champ secret : sinon « find » permettrait de
        // deviner un mot de passe pré-rempli, lettre après lettre
        const extra = [el.id, el.getAttribute("name"), el.getAttribute("placeholder"), el.getAttribute("title"),
          el.getAttribute("type"), estMotDePasse(el) ? "" : el.value, el.getAttribute("href"), el.getAttribute("data-testid")]
          .filter((v) => typeof v === "string").join(" ");
        const principal = sansAccents(`${nom} ${extra}`);
        const secondaire = sansAccents(typeof el.className === "string" ? el.className : "");
        let score = 0;
        for (const m of mots) {
          if (principal.includes(m)) score += 2;
          else if (secondaire.includes(m)) score += 0.5;
          if (SYNONYMES[m] && SYNONYMES[m].includes(role)) score += 1;
          else if (m === role) score += 1;
        }
        if (score <= 0) return;
        const r = el.getBoundingClientRect();
        const visible = r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
        resultats.push({ score: score + (visible ? 0.25 : 0) + (ROLES_INTERACTIFS.has(role) ? 0.25 : 0), ligne: ligne.trim(), visible });
      },
    });
    resultats.sort((a, b) => b.score - a.score);
    if (!resultats.length) return `Aucun élément ne correspond à « ${query} ». Essayer d'autres mots, read_page ou une capture d'écran.`;
    const affiches = resultats.slice(0, 20).map((r) => `${r.ligne}${r.visible ? "" : " (hors écran)"}`);
    const plus = resultats.length > 20 ? `\n\n${resultats.length} correspondances : préciser la requête pour affiner.` : "";
    return `${affiches.join("\n")}${plus}`;
  }

  // ---------------------------------------------------------------------------
  //  Texte de la page
  // ---------------------------------------------------------------------------
  function textePage() {
    const candidats = [...document.querySelectorAll("article, main, [role=main]")];
    let racine = document.body || document.documentElement;
    for (const c of candidats) {
      if ((c.innerText || "").trim().length > 500) { racine = c; break; }
    }
    const texte = (racine.innerText || racine.textContent || "").replace(/\n{3,}/g, "\n\n").trim();
    return couper(`Page : ${document.title}\nURL : ${location.href}\n\n${texte}`, 200000);
  }

  // ---------------------------------------------------------------------------
  //  Évènements souris simulés
  // ---------------------------------------------------------------------------
  function modificateurs(texte) {
    const m = sansAccents(texte || "").split("+").map((x) => x.trim());
    return {
      ctrlKey: m.includes("ctrl") || m.includes("control"),
      shiftKey: m.includes("shift"),
      altKey: m.includes("alt") || m.includes("option"),
      metaKey: m.includes("meta") || m.includes("cmd") || m.includes("super") || m.includes("win") || m.includes("windows"),
    };
  }

  // Élément sous un point, en traversant les Shadow DOM
  function elementSous(x, y) {
    let el = document.elementFromPoint(x, y);
    while (el) {
      const ombre = el.openOrClosedShadowRoot || el.shadowRoot;
      const interne = ombre && ombre.elementFromPoint ? ombre.elementFromPoint(x, y) : null;
      if (!interne || interne === el) break;
      el = interne;
    }
    return el;
  }

  function cibleDe(message) {
    if (message.ref) {
      const el = elementDe(message.ref);
      el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      const r = el.getBoundingClientRect();
      return { el, x: r.left + r.width / 2, y: r.top + r.height / 2 };
    }
    if (!message.point) throw new Error("coordinate ou ref obligatoire pour cette action.");
    const [x, y] = message.point;
    const el = elementSous(x, y);
    if (!el) throw new Error(`Aucun élément au point (${Math.round(x)}, ${Math.round(y)}) : hors de la page visible ?`);
    return { el, x, y };
  }

  function decrireElement(el) {
    const role = roleDe(el) || el.tagName.toLowerCase();
    const nom = nomDe(el, role) || compacter(el.textContent, 60);
    return `${role}${nom ? ` "${compacter(nom, 60)}"` : ""}`;
  }

  // Pause « humaine » entre deux évènements de souris. Beaucoup d'applis
  // (React : Proton Calendar…) n'écoutent le relâchement qu'APRÈS avoir reçu
  // l'appui, au tour suivant de la boucle : un clic envoyé d'un seul bloc leur
  // échappe. On rend donc la main à la page pendant quelques millisecondes.
  const PAUSE_APPUI = 60;     // ms entre l'appui et le relâchement
  const PAUSE_GLISSER = 15;   // ms entre deux pas d'un glisser

  // Un seul canal pour tout le script : chaque message rend la main à la page
  // pour un tour de boucle, puis réveille le premier en attente.
  const canal = new MessageChannel();
  const enAttente = [];
  canal.port1.onmessage = () => enAttente.shift()?.();

  function tourSuivant() {
    return new Promise((suite) => {
      enAttente.push(suite);
      canal.port2.postMessage(null);
    });
  }

  async function pause(ms) {
    // Onglet visible : on dort vraiment.
    if (document.visibilityState === "visible") {
      await new Promise((suite) => setTimeout(suite, ms));
      return;
    }
    // Onglet caché : setTimeout y est bridé à 1 s. On enchaîne donc des tours
    // de boucle jusqu'à l'échéance : c'est une attente active, assumée,
    // limitée à quelques dizaines de millisecondes par action.
    const fin = performance.now() + ms;
    do await tourSuivant(); while (performance.now() < fin);
  }

  // La page a pu remplacer l'élément visé (React re-rend le jour d'un
  // sélecteur de date au pointerdown ou au mousedown…). Un vrai pointeur
  // tombe sur ce qui est sous lui : on vise donc le remplaçant, pas un nœud mort.
  function reviser(el, x, y) {
    return el.isConnected ? el : (elementSous(x, y) || el);
  }

  function souris(el, type, x, y, extra = {}) {
    const init = {
      bubbles: true, cancelable: true, composed: true, view: window,
      clientX: x, clientY: y, screenX: x + (window.mozInnerScreenX || 0), screenY: y + (window.mozInnerScreenY || 0),
      button: 0, buttons: 0, detail: 0, ...extra,
    };
    if (type === "mouseenter" || type === "mouseleave" || type === "pointerenter" || type === "pointerleave") init.bubbles = false;
    const Classe = type.startsWith("pointer") ? PointerEvent : MouseEvent;
    if (Classe === PointerEvent) Object.assign(init, { pointerId: 1, pointerType: "mouse", isPrimary: true });
    return el.dispatchEvent(new Classe(type, init));
  }

  let dernierSurvol = null;
  function survoler(el, x, y, mods) {
    if (dernierSurvol && dernierSurvol !== el && dernierSurvol.isConnected) {
      souris(dernierSurvol, "pointerout", x, y, mods);
      souris(dernierSurvol, "pointerleave", x, y, mods);
      souris(dernierSurvol, "mouseout", x, y, mods);
      souris(dernierSurvol, "mouseleave", x, y, mods);
    }
    if (dernierSurvol !== el) {
      souris(el, "pointerover", x, y, mods);
      souris(el, "pointerenter", x, y, mods);
      souris(el, "mouseover", x, y, mods);
      souris(el, "mouseenter", x, y, mods);
    }
    souris(el, "pointermove", x, y, mods);
    souris(el, "mousemove", x, y, mods);
    dernierSurvol = el;
  }

  const SELECTEUR_FOCUSABLE = "a[href], area[href], button, input:not([type=hidden]), select, textarea, summary, iframe, [tabindex], [contenteditable]:not([contenteditable=false])";

  function donnerFocus(el) {
    const cible = el.closest(SELECTEUR_FOCUSABLE);
    const actif = elementActif();
    if (cible) {
      if (cible !== actif) cible.focus({ focusVisible: false });
    } else if (actif && actif !== document.body) {
      actif.blur();
    }
  }

  async function cliquer(message, bouton, nombre) {
    let { el, x, y } = cibleDe(message);
    const mods = modificateurs(message.modifiers);
    survoler(el, x, y, mods);
    const masque = bouton === 2 ? 2 : 1;
    for (let i = 1; i <= nombre; i++) {
      souris(el, "pointerdown", x, y, { ...mods, button: bouton, buttons: masque, detail: i });
      el = reviser(el, x, y);
      const autorise = souris(el, "mousedown", x, y, { ...mods, button: bouton, buttons: masque, detail: i });
      if (autorise && bouton === 0) donnerFocus(el);
      await pause(PAUSE_APPUI);
      el = reviser(el, x, y);
      souris(el, "pointerup", x, y, { ...mods, button: bouton, detail: i });
      souris(el, "mouseup", x, y, { ...mods, button: bouton, detail: i });
      if (bouton === 0) souris(el, "click", x, y, { ...mods, detail: i });
      else if (bouton === 2) souris(el, "contextmenu", x, y, { ...mods, button: 2, detail: i });
      if (bouton === 0 && i === 2) souris(el, "dblclick", x, y, { ...mods, detail: 2 });
      if (i < nombre) await tourSuivant();   // clics multiples : rapprochés, sans perdre le double clic
    }
    // Triple clic : sélectionne le paragraphe (ou tout le champ)
    if (nombre === 3) {
      if (el.select && (el.tagName === "INPUT" || el.tagName === "TEXTAREA")) el.select();
      else {
        const bloc = el.closest("p, li, td, th, h1, h2, h3, h4, h5, h6, div") || el;
        const plage = document.createRange();
        plage.selectNodeContents(bloc);
        const sel = getSelection();
        sel.removeAllRanges();
        sel.addRange(plage);
      }
    }
    const nomAction = { 1: "Clic", 2: "Double clic", 3: "Triple clic" }[nombre];
    return `${bouton === 2 ? "Clic droit" : nomAction} en (${Math.round(x)}, ${Math.round(y)}) px CSS sur ${decrireElement(el)}.` +
      (bouton === 2 ? " (Le menu contextuel natif de Firefox ne s'ouvre pas : seul l'évènement est envoyé à la page.)" : "");
  }

  async function glisser(message) {
    if (!message.depart || !message.point) throw new Error("start_coordinate et coordinate obligatoires.");
    const [x1, y1] = message.depart;
    const [x2, y2] = message.point;
    const source = elementSous(x1, y1);
    if (!source) throw new Error("Aucun élément au point de départ.");
    survoler(source, x1, y1, {});
    souris(source, "pointerdown", x1, y1, { buttons: 1 });
    souris(source, "mousedown", x1, y1, { buttons: 1 });
    const glissable = source.closest("[draggable=true]");
    let donnees = null;
    if (glissable) {
      donnees = new DataTransfer();
      glissable.dispatchEvent(new DragEvent("dragstart", { bubbles: true, cancelable: true, clientX: x1, clientY: y1, dataTransfer: donnees }));
    }
    await pause(PAUSE_APPUI);
    let cible = source;
    const etapes = 10;
    for (let i = 1; i <= etapes; i++) {
      const x = x1 + (x2 - x1) * i / etapes;
      const y = y1 + (y2 - y1) * i / etapes;
      cible = elementSous(x, y) || cible;
      souris(cible, "pointermove", x, y, { buttons: 1 });
      souris(cible, "mousemove", x, y, { buttons: 1 });
      await pause(PAUSE_GLISSER);
      if (donnees) {
        cible.dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: donnees }));
        cible.dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: donnees }));
      }
    }
    if (donnees) {
      cible.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, clientX: x2, clientY: y2, dataTransfer: donnees }));
      glissable.dispatchEvent(new DragEvent("dragend", { bubbles: true, cancelable: true, clientX: x2, clientY: y2, dataTransfer: donnees }));
    }
    souris(cible, "pointerup", x2, y2, {});
    souris(cible, "mouseup", x2, y2, {});
    return `Glissé de ${decrireElement(source)} vers ${decrireElement(cible)}.`;
  }

  function defiler(message) {
    const { el, x, y } = message.point || message.ref ? cibleDe(message) : { el: document.body, x: innerWidth / 2, y: innerHeight / 2 };
    const pas = 100 * Math.min(Math.max(message.amount ?? 3, 1), 10);
    const dir = message.direction || "down";
    const dx = dir === "left" ? -pas : dir === "right" ? pas : 0;
    const dy = dir === "up" ? -pas : dir === "down" ? pas : 0;
    const roue = new WheelEvent("wheel", { bubbles: true, cancelable: true, composed: true, view: window,
      clientX: x, clientY: y, deltaX: dx, deltaY: dy, deltaMode: 0 });
    if (!el.dispatchEvent(roue)) return `Défilement ${dir} transmis à la page (qui le gère elle-même).`;
    // Cherche le premier conteneur qui défile dans cette direction
    let conteneur = el;
    while (conteneur && conteneur !== document.body && conteneur !== document.documentElement) {
      const st = getComputedStyle(conteneur);
      const ok = dy
        ? /(auto|scroll|overlay)/.test(st.overflowY) && conteneur.scrollHeight > conteneur.clientHeight
        : /(auto|scroll|overlay)/.test(st.overflowX) && conteneur.scrollWidth > conteneur.clientWidth;
      if (ok) break;
      conteneur = conteneur.parentElement || (conteneur.getRootNode() && conteneur.getRootNode().host);
    }
    const cible = conteneur && conteneur !== document.body && conteneur !== document.documentElement
      ? conteneur : (document.scrollingElement || document.documentElement);
    cible.scrollBy({ left: dx, top: dy, behavior: "instant" });
    return `Défilement ${dir} de ${Math.abs(dx || dy)} px. Position : ${Math.round(scrollX)},${Math.round(scrollY)}.`;
  }

  // ---------------------------------------------------------------------------
  //  Clavier
  // ---------------------------------------------------------------------------
  function elementActif() {
    let el = document.activeElement;
    while (el) {
      const ombre = el.openOrClosedShadowRoot || el.shadowRoot;
      if (!ombre || !ombre.activeElement) break;
      el = ombre.activeElement;
    }
    return el;
  }

  const estChampTexte = (el) => !!el && (el.tagName === "TEXTAREA" ||
    (el.tagName === "INPUT" && !["checkbox", "radio", "button", "submit", "reset", "image", "file", "range", "color", "hidden"].includes((el.type || "").toLowerCase())) ||
    el.isContentEditable);

  const NOMS_TOUCHES = {
    enter: "Enter", return: "Enter", tab: "Tab", escape: "Escape", esc: "Escape", backspace: "Backspace",
    delete: "Delete", del: "Delete", space: " ", spacebar: " ", up: "ArrowUp", down: "ArrowDown",
    left: "ArrowLeft", right: "ArrowRight", arrowup: "ArrowUp", arrowdown: "ArrowDown", arrowleft: "ArrowLeft",
    arrowright: "ArrowRight", home: "Home", end: "End", pageup: "PageUp", pagedown: "PageDown",
    page_up: "PageUp", page_down: "PageDown", insert: "Insert",
  };
  const CODES_TOUCHES = { Enter: 13, Tab: 9, Escape: 27, Backspace: 8, Delete: 46, " ": 32, ArrowUp: 38,
    ArrowDown: 40, ArrowLeft: 37, ArrowRight: 39, Home: 36, End: 35, PageUp: 33, PageDown: 34 };

  function codeDe(touche) {
    if (/^[a-z]$/i.test(touche)) return "Key" + touche.toUpperCase();
    if (/^[0-9]$/.test(touche)) return "Digit" + touche;
    if (touche === " ") return "Space";
    return touche;
  }

  function evenementClavier(el, type, touche, mods) {
    const keyCode = CODES_TOUCHES[touche] || (touche.length === 1 ? touche.toUpperCase().charCodeAt(0) : 0);
    return el.dispatchEvent(new KeyboardEvent(type, {
      key: touche, code: codeDe(touche), keyCode, which: keyCode,
      charCode: type === "keypress" && touche.length === 1 ? touche.charCodeAt(0) : 0,
      bubbles: true, cancelable: true, composed: true, view: window, ...mods,
    }));
  }

  // Insère du texte au curseur (déclenche beforeinput/input comme une vraie saisie)
  function insererTexte(el, texte) {
    if (document.execCommand("insertText", false, texte)) return;
    // Secours : poser la valeur via le « setter » natif (vu par React & co.)
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      const debut = el.selectionStart ?? el.value.length;
      const fin = el.selectionEnd ?? el.value.length;
      const valeur = el.value.slice(0, debut) + texte + el.value.slice(fin);
      poserValeur(el, valeur);
      try { el.setSelectionRange(debut + texte.length, debut + texte.length); } catch {}
    }
  }

  function poserValeur(el, valeur) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype
      : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, valeur);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: String(valeur) }));
  }

  function focusSuivant(arriere) {
    const liste = [...document.querySelectorAll(SELECTEUR_FOCUSABLE)].filter((e) =>
      !e.disabled && e.tabIndex >= 0 && e.checkVisibility && e.checkVisibility());
    const actuel = liste.indexOf(elementActif());
    const suivant = liste[(actuel + (arriere ? -1 : 1) + liste.length) % liste.length];
    if (suivant) suivant.focus();
  }

  // Action par défaut d'une touche (ce que ferait Firefox pour une vraie touche)
  function actionParDefaut(el, touche, mods) {
    const champ = estChampTexte(el);
    const raccourci = mods.ctrlKey || mods.metaKey;
    if (raccourci) {
      const t = touche.toLowerCase();
      if (t === "a") { if (el.select && champ && !el.isContentEditable) el.select(); else document.execCommand("selectAll"); }
      else if (t === "c") document.execCommand("copy");
      else if (t === "x") document.execCommand("cut");
      else if (t === "z") document.execCommand(mods.shiftKey ? "redo" : "undo");
      else if (t === "y") document.execCommand("redo");
      else if (touche === "Backspace" && champ) { document.execCommand("selectAll"); document.execCommand("delete"); }
      return;
    }
    switch (touche) {
      case "Enter":
        if (el.tagName === "INPUT" && el.form) {
          const bouton = el.form.querySelector("button[type=submit], input[type=submit], button:not([type])");
          if (bouton) bouton.click(); else el.form.requestSubmit();
        } else if (el.tagName === "TEXTAREA" || el.isContentEditable) {
          document.execCommand(mods.shiftKey ? "insertLineBreak" : "insertParagraph") || insererTexte(el, "\n");
        } else if (el.matches && el.matches("a[href], button, summary, [role=button], [role=link]")) {
          el.click();
        }
        return;
      case "Backspace": if (champ) document.execCommand("delete"); return;
      case "Delete": if (champ) document.execCommand("forwardDelete"); return;
      case "Tab": focusSuivant(mods.shiftKey); return;
      case " ":
        if (champ) insererTexte(el, " ");
        else if (el.matches && el.matches("button, summary, [role=button], input[type=checkbox], input[type=radio]")) el.click();
        else window.scrollBy({ top: innerHeight * 0.9, behavior: "instant" });
        return;
    }
    if (champ && el.setSelectionRange && !el.isContentEditable) {
      const pos = el.selectionStart ?? 0;
      const fin = el.value.length;
      const nouvelle = { ArrowLeft: Math.max(0, pos - 1), ArrowRight: Math.min(fin, pos + 1), Home: 0, End: fin }[touche];
      if (nouvelle !== undefined) { try { el.setSelectionRange(nouvelle, nouvelle); } catch {} }
      return;
    }
    if (!champ) {
      const h = innerHeight * 0.9;
      const deplacement = { ArrowDown: [0, 40], ArrowUp: [0, -40], ArrowLeft: [-40, 0], ArrowRight: [40, 0],
        PageDown: [0, h], PageUp: [0, -h] }[touche];
      if (deplacement) window.scrollBy({ left: deplacement[0], top: deplacement[1], behavior: "instant" });
      else if (touche === "Home") window.scrollTo({ top: 0, behavior: "instant" });
      else if (touche === "End") window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" });
    }
  }

  function appuyer(touche, mods) {
    const el = elementActif() || document.body;
    const permis = evenementClavier(el, "keydown", touche, mods);
    if (permis) {
      const imprimable = touche.length === 1 && !mods.ctrlKey && !mods.metaKey && !mods.altKey;
      if (imprimable) {
        if (evenementClavier(el, "keypress", touche, mods) && estChampTexte(el)) insererTexte(el, touche);
      } else {
        actionParDefaut(el, touche, mods);
      }
    }
    evenementClavier(elementActif() || document.body, "keyup", touche, mods);
  }

  // Les mots de passe restent l'affaire de l'utilisateur : Goupil n'y écrit
  // jamais (ni form_input, ni type, ni touches imprimables)
  const REFUS_MOT_DE_PASSE = "Goupil n'écrit jamais dans un champ de mot de passe : " +
    "demander à l'utilisateur de le remplir lui-même.";

  // Champ secret : type password, ou champ déclaré comme mot de passe
  // (autocomplete) ou masqué par CSS
  function estMotDePasse(el) {
    if (!el || el.tagName !== "INPUT") return false;
    if ((el.getAttribute("type") || "").toLowerCase() === "password") return true;
    const auto = (el.getAttribute("autocomplete") || "").toLowerCase();
    if (/(current|new)-password|one-time-code/.test(auto)) return true;
    try {
      const masque = getComputedStyle(el).getPropertyValue("-webkit-text-security");
      return !!masque && masque !== "none";
    } catch {
      return false;
    }
  }

  function touches(message) {
    const sequence = String(message.text || "").trim().split(/\s+/).filter(Boolean);
    if (!sequence.length) throw new Error("text obligatoire : touches à presser (ex. \"Enter\" ou \"ctrl+a\").");
    const fois = Math.min(Math.max(message.repeat ?? 1, 1), 100);
    for (let n = 0; n < fois; n++) {
      for (const combinaison of sequence) {
        const morceaux = combinaison.split("+");
        const brute = morceaux.pop() || "+";
        const mods = modificateurs(morceaux.join("+"));
        const touche = NOMS_TOUCHES[brute.toLowerCase()] || (/^f\d{1,2}$/i.test(brute) ? brute.toUpperCase() : brute.length === 1 ? brute : brute);
        // Entrée, Tab, flèches… restent permises ; pas les caractères
        if (touche.length === 1 && estMotDePasse(elementActif())) throw new Error(REFUS_MOT_DE_PASSE);
        appuyer(touche, mods);
      }
    }
    return `Touches pressées : ${sequence.join(" ")}${fois > 1 ? ` (×${fois})` : ""}, sur ${decrireElement(elementActif() || document.body)}.`;
  }

  function saisir(message) {
    const texte = String(message.text ?? "");
    const el = elementActif();
    if (estMotDePasse(el)) throw new Error(REFUS_MOT_DE_PASSE);
    if (!estChampTexte(el)) {
      throw new Error("Aucun champ de saisie actif : cliquer d'abord dans le champ (ou utiliser form_input).");
    }
    if (texte.length > 300) {
      insererTexte(el, texte); // long texte : une seule insertion
    } else {
      for (const car of texte) {
        if (car === "\n") { appuyer("Enter", {}); continue; }
        appuyer(car, {});
      }
    }
    return `Texte saisi (${texte.length} caractères) dans ${decrireElement(el)}.`;
  }

  // ---------------------------------------------------------------------------
  //  form_input
  // ---------------------------------------------------------------------------
  function remplir(ref, valeur) {
    const el = elementDe(ref);
    if (estMotDePasse(el)) throw new Error(REFUS_MOT_DE_PASSE);
    el.scrollIntoView({ block: "center", behavior: "instant" });
    const type = (el.getAttribute("type") || "").toLowerCase();

    if (el.tagName === "SELECT") {
      const voulues = (Array.isArray(valeur) ? valeur : [valeur]).map((v) => String(v));
      const choisies = [];
      for (const option of el.options) {
        const prise = voulues.some((v) => option.value === v || option.text.trim() === v) ||
          voulues.some((v) => option.text.trim().toLowerCase() === v.toLowerCase());
        if (el.multiple) option.selected = prise;
        else if (prise && !choisies.length) option.selected = true;
        if (prise) choisies.push(option.text.trim());
      }
      if (!choisies.length) throw new Error(`Option « ${voulues.join(", ")} » introuvable. Options : ${[...el.options].map((o) => o.text.trim()).join(" | ")}`);
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return `Sélection : ${choisies.join(", ")}.`;
    }

    if (type === "checkbox" || type === "radio" || ["checkbox", "radio", "switch"].includes(el.getAttribute("role"))) {
      const voulu = valeur === true || valeur === "true" || valeur === 1 || valeur === "on";
      const actuel = el.tagName === "INPUT" ? el.checked : el.getAttribute("aria-checked") === "true";
      if (actuel !== voulu) el.click();
      const final = el.tagName === "INPUT" ? el.checked : el.getAttribute("aria-checked") === "true";
      return `Case ${final ? "cochée" : "décochée"} : ${decrireElement(el)}.`;
    }

    if (type === "file") throw new Error("Les champs de fichier ne peuvent pas être remplis par l'extension.");

    if (el.tagName === "INPUT" && ["date", "time", "datetime-local", "month", "week", "range", "color", "number"].includes(type)) {
      el.focus();
      poserValeur(el, String(valeur));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return `Valeur posée : ${el.value} dans ${decrireElement(el)}.`;
    }

    if (estChampTexte(el)) {
      const texte = String(valeur ?? "");
      el.focus();
      if (el.isContentEditable && el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") {
        const plage = document.createRange();
        plage.selectNodeContents(el);
        const sel = getSelection();
        sel.removeAllRanges();
        sel.addRange(plage);
      } else {
        el.select();
      }
      if (texte === "") document.execCommand("delete");
      else insererTexte(el, texte);
      // Vérification : si la page a filtré la saisie, on force la valeur
      if ((el.tagName === "INPUT" || el.tagName === "TEXTAREA") && el.value !== texte) poserValeur(el, texte);
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return `Champ rempli : ${decrireElement(el)}.`;
    }

    throw new Error(`L'élément ${ref} (${decrireElement(el)}) n'est pas un champ de formulaire.`);
  }

  // ---------------------------------------------------------------------------
  //  Console
  // ---------------------------------------------------------------------------
  function lireConsole({ pattern, onlyErrors, clear, limit = 100, depuis = 0 }) {
    // Rien d'avant l'entrée de l'onglet dans le groupe « Claude »
    let messages = consoleJournal.filter((m) => m.t >= depuis);
    if (onlyErrors) messages = messages.filter((m) => m.niveau === "error" || m.niveau === "exception");
    if (pattern) {
      let re;
      try { re = new RegExp(pattern, "i"); } catch { throw new Error(`Expression régulière invalide : ${pattern}`); }
      messages = messages.filter((m) => re.test(m.texte));
    }
    const total = messages.length;
    messages = messages.slice(-limit);
    if (clear) consoleJournal.length = 0;
    if (!messages.length) return "Aucun message de console correspondant.";
    return `${total} message(s)${total > messages.length ? `, ${messages.length} derniers affichés` : ""} :\n` +
      messages.map((m) => `[${m.niveau}] ${m.texte}`).join("\n");
  }

  // ---------------------------------------------------------------------------
  //  Aiguillage des messages de background.js
  // ---------------------------------------------------------------------------
  // Les clics durent quelques dizaines de millisecondes : on les met en file
  // pour que deux commandes envoyées ensemble ne mélangent pas leurs évènements.
  let file = Promise.resolve();
  browser.runtime.onMessage.addListener((message) => {
    if (!message || !message.cmd) return undefined;
    const resultat = file.then(() => executer(message));
    file = resultat.catch(() => {});
    return resultat;
  });

  function executer(m) {
    switch (m.cmd) {
      case "viewport": return { w: innerWidth, h: innerHeight, dpr: devicePixelRatio, sx: scrollX, sy: scrollY };
      case "read_page": return lirePage(m);
      case "find": return trouver(m.query);
      case "get_page_text": return textePage();
      case "form_input": return remplir(m.ref, m.value);
      case "console": return lireConsole(m);
      case "left_click": return cliquer(m, 0, 1);
      case "double_click": return cliquer(m, 0, 2);
      case "triple_click": return cliquer(m, 0, 3);
      case "right_click": return cliquer(m, 2, 1);
      case "hover": {
        const { el, x, y } = cibleDe(m);
        survoler(el, x, y, modificateurs(m.modifiers));
        return `Survol de ${decrireElement(el)} (le style CSS :hover ne s'applique pas aux évènements simulés).`;
      }
      case "left_click_drag": return glisser(m);
      case "scroll": return defiler(m);
      case "scroll_to": {
        const el = elementDe(m.ref);
        el.scrollIntoView({ block: "center", behavior: "instant" });
        return `${decrireElement(el)} amené à l'écran.`;
      }
      case "type": return saisir(m);
      case "key": return touches(m);
      default: throw new Error(`Commande inconnue : ${m.cmd}`);
    }
  }
})();
