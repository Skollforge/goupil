# Goupil 0.2 — cahier des charges

> Validé le 03/12/2026 (Q1 : A, Q2 : A), réalisé dans la 0.2.0.
> Ajouts en cours de route : `navigate` limité à `http(s)://` (pas de
> `javascript:`), et compatibilité du pont avec le SDK MCP 2.x (le
> `nixpkgs` du flake l'a adopté : la 0.1.0 ne démarrait plus via Nix).
> Objectif : que Goupil ne puisse **pas être détourné** pour piloter le
> navigateur (vol de cookies, de sessions…), et qu'il soit **publié dans le
> catalogue officiel de Mozilla** (addons.mozilla.org, « listed »).

## 1. Constat (version 0.1.0)

| Trou | Qui peut l'exploiter aujourd'hui | Gravité |
|---|---|---|
| `/mcp` n'a pas de mot de passe | tout programme qui joint `127.0.0.1:47615`, **y compris les applis Flatpak** (elles partagent le réseau de l'hôte), les autres comptes Unix, les conteneurs | 🔴 haute |
| `/ws` accepte n'importe quelle extension (`moz-extension://…`) | une extension malveillante installée dans Firefox | 🟠 moyenne |
| L'extension fait confiance à **tout** ce qui écoute sur le port 47615 | un programme qui prend le port quand le pont est arrêté reçoit le pilotage… à l'envers : c'est lui qui donne les ordres | 🔴 haute |
| `javascript_tool` exécute n'importe quel code dans la page | quiconque passe les deux premiers trous : lecture de `document.cookie`, de `localStorage`, envoi des données ailleurs | 🔴 haute |
| `javascript_tool` = « code distant » | **interdit par les règles de Mozilla** : bloque la publication dans le catalogue | ⛔ bloquant |

Limite honnête : un programme qui tourne **sous ton compte, hors bac à sable**
pourra toujours lire un secret stocké dans ton dossier personnel… mais il
peut déjà lire directement le profil Firefox. Le but est donc de fermer
toutes les portes **qu'il n'a pas déjà** : applis Flatpak, autres comptes,
conteneurs, pages web, fausses extensions, faux pont.

## 2. Exigences

### E1 — Claude s'authentifie auprès du pont
- Au premier démarrage, le pont génère un **jeton aléatoire de 256 bits**
  dans `~/.config/goupil/jeton` (droits `600`, dossier `700`). Jamais dans
  `/nix/store`, jamais dans Git, jamais saisi à la main.
- `/mcp` exige `Authorization: Bearer <jeton>` ; sinon `401`, sans détail.
  Comparaison en temps constant (`hmac.compare_digest`).
- Claude Code reçoit le jeton automatiquement :
  - piste 1 : `headersHelper` (un petit script qui lit le fichier) ;
  - piste 2 (si `headersHelper` bogue encore, cf. tickets Claude Code) :
    l'activation home-manager écrit l'en-tête dans `~/.claude.json` avec jq,
    comme elle y écrit déjà l'entrée `firefox`.
- `/etat` ne renvoie plus que `{ "ok": true }` sans jeton (rien d'utile à
  un curieux).
- Commande `goupil nouveau-jeton` : régénère le jeton (si fuite).

### E2 — Le pont et l'extension s'authentifient **mutuellement**
- Une **clé d'appairage** de 256 bits, générée par le pont
  (`~/.config/goupil/cle-extension`, `600`), est connue de l'extension
  (`storage.local`).
- À chaque connexion `/ws` : défi-réponse **HMAC-SHA256** dans les deux sens
  (le pont prouve qu'il connaît la clé, l'extension aussi), avec des nombres
  aléatoires neufs à chaque fois. **La clé ne circule jamais.**
  - Extension non appairée ou mauvaise preuve → le pont ferme la connexion.
  - Faux pont → l'extension refuse de l'écouter, badge rouge **« !! »**,
    message dans la page d'options.
- Appairage : voir la question Q2.
- L'en-tête `Origin` reste contrôlé (défense en plus).

### E3 — Plus de code arbitraire
- `javascript_tool` est **retiré** (voir Q1). Ce qu'il servait à faire est
  couvert par `read_page`, `find`, `get_page_text`, `form_input` et
  `computer` ; si un besoin courant apparaît, on ajoute un **outil dédié**
  (code écrit dans l'extension, jamais reçu de l'extérieur).
- Bonus sécurité : plus aucun outil ne lit les cookies, le `localStorage`
  ou les mots de passe.

### E4 — Garde-fous supplémentaires
- **Sites interdits** (page d'options) : liste de domaines où Goupil refuse
  d'agir même si l'onglet est dans le groupe « Claude » (banque, impôts,
  Proton Pass…). Vide par défaut, préremplissable.
- Les champs mot de passe restent masqués dans `read_page` (déjà le cas) et
  `form_input` refuse d'**écrire** dans un champ `type=password`.
- Pause (clic sur l'icône) inchangée.

### E5 — Publication sur le catalogue Mozilla (AMO « listed »)
- Même identifiant `goupil@skollforge.github.io` : la version listée
  remplace la version « unlisted », et les **mises à jour arrivent toutes
  seules** par Firefox.
- À fournir : description FR + EN, captures d'écran, politique de
  confidentialité (« aucune donnée ne quitte l'ordinateur »), lien vers le
  dépôt, code non minifié (rien à compiler : pas de code source à joindre).
- Bouton **« Contribuer »** du catalogue vers Ko-fi (si AMO l'accepte pour
  ce site, sinon lien dans la description).
- Revue humaine possible chez Mozilla : délai de quelques jours à quelques
  semaines, à anticiper.
- Le `.xpi` reste aussi joint aux releases GitHub.

### E6 — Page d'options « digne de ce nom »
Onglets **Paramètres** (port, pause, sites interdits, état de l'appairage),
**À propos** (nom, version, licence MIT, Skollforge, dépôt, crédits),
**Infos** (aide, dépannage : `systemctl --user status goupil`,
`curl 127.0.0.1:47615/etat`) + petit bouton **Coffee** (tasse nordique
commune aux logiciels Skollforge) vers https://ko-fi.com/skollforge.

### E7 — Ko-fi partout
README EN/FR, notes de release, page d'options, `.github/FUNDING.yml`
(`ko_fi: skollforge`), `homepage_url` inchangé.

### E8 — Qualité
- Tests de bout en bout mis à jour : connexions refusées (sans jeton, mauvais
  jeton, fausse extension, faux pont), appairage, sites interdits.
- README : modèle de menace réécrit, procédure d'appairage.
- Version **0.2.0**, signature, release GitHub, soumission AMO.

## 3. Hors périmètre (pour plus tard)
- Messagerie native de Firefox (le Firefox Flatpak ne la gère toujours pas
  proprement fin 2026 : proxy `xdg-native-messaging-proxy` pas encore
  standard).
- Confirmation manuelle avant chaque action sensible.

## 4. Plan d'action
1. Valider ce cahier des charges (questions ci-dessous).
2. Pont : jeton (E1) + défi-réponse (E2) + tests.
3. Extension : défi-réponse, appairage, sites interdits, retrait de
   `javascript_tool`, page d'options à onglets + Coffee.
4. Docs : README, modèle de menace, FUNDING.yml.
5. Tests de bout en bout, puis essai réel dans ton Firefox.
6. Signature 0.2.0 (par toi, dans Konsole), release GitHub, soumission AMO.
7. Brancher ta config NixOS sur Goupil (l'ancienne étape 2).

## 5. Questions (seulement les vrais choix)
- **Q1 — `javascript_tool`** : A) supprimé partout *(recommandé : obligatoire
  pour le catalogue, et c'est l'outil idéal pour voler des cookies)* ;
  B) deux versions : une « catalogue » sans, une « complète » hors catalogue.
- **Q2 — Appairage de l'extension** : A) **une seule fois** à la main : la
  commande `goupil appairer` affiche une clé, tu la colles dans les options
  de Goupil *(recommandé : simple, rien de lisible par d'autres comptes)* ;
  B) automatique via une politique Firefox écrite par NixOS (zéro geste,
  mais la clé finit dans un fichier lisible par tous les comptes du PC).
