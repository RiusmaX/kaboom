// Écran projeté du formateur, d'après les maquettes validées le 08/12/2026 (scène 16:9 en rem : voir ecran.css).
// Flèche droite, espace, Entrée ou Page suivante (télécommande de présentation) : question suivante, puis
// révélation, etc. ; au podium, la touche suivante montre le classement complet (et y revient).
"use strict";
const slug = document.body.dataset.slug;
const base = document.body.dataset.base || "/ecran";
const app = document.getElementById("app");
const LETTRES = "ABCD";
const BAREME_DEFAUT = { base: 1000, vitesse: 200, serie: 50, serie_max: 150 };
let state = null, busy = false, epoch = 0;
const TIMEOUT_MS = 4000, POLL_MS = 700, POLL_MAX_MS = 3000;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = (x) => String(Math.round(x || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
const plural = (n, w) => `${nf(n)} ${w}${n > 1 ? "s" : ""}`;
const sym = (l) => `<span class="sym" data-l="${l}" aria-hidden="true"></span>`;
const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls, textContent: text || "" });
const $ = (sel) => app.querySelector(sel);

// Paliers de taille : on essaie la plus grande classe, puis la suivante tant que l'élément déborde de sa boîte.
const tient = (e) => e.scrollHeight <= e.clientHeight + 1 && e.scrollWidth <= e.clientWidth + 1;
function ajuster(e, paliers) {
  if (!e) return null;
  for (const p of paliers) { e.classList.remove(...paliers); e.classList.add(p); if (tient(e)) return p; }
  return paliers[paliers.length - 1];
}

// Question : jamais rognée. Paliers de taille, puis réduction continue jusqu'au plancher (3 rem, lisible au fond d'une
// salle) ; au-delà, la boîte du titre s'agrandit et ce sont les cases des réponses qui cèdent de la hauteur.
const PALIERS_Q = ["t1", "t2", "t3", "t4", "t5"];
function ajusterQuestion(e) {
  if (!e) return;
  e.classList.remove("libre");
  e.style.removeProperty("--fs");
  if (ajuster(e, PALIERS_Q) && tient(e)) return;
  for (let fs = 33; fs >= 30; fs--) { e.style.setProperty("--fs", `${fs / 10}rem`); if (tient(e)) return; }
  e.classList.add("libre");
}

// Textes des réponses sur les cases : une seule taille pour les quatre, la plus grande où toutes tiennent.
function ajusterTuiles(box) {
  if (!box) return;
  const paliers = ["t1", "t2", "t3", "t4"];
  for (const p of paliers) { box.classList.remove(...paliers); box.classList.add(p); if ([...box.children].every(tient)) return; }
}

// Chrono calculé ici, à partir de l'heure de fin donnée par le serveur (fin_ms, serveur_ms) ; à défaut,
// décompte local depuis le dernier « restant » reçu. Il continue de tourner pendant une coupure.
const timer = { skew: null, numero: null, end: 0 };  // end : fin de la question, à l'horloge de ce navigateur
function syncTimer(s) {
  const now = Date.now();
  if (Number.isFinite(s.serveur_ms)) {
    const sample = s.serveur_ms - now;
    // Un écart plus grand vient d'une réponse moins retardée : on le prend. Plus petit : on corrige en douceur,
    // sans reculer de plus d'une seconde. Au-delà de 10 s, l'horloge de l'appareil a été changée.
    if (timer.skew === null || sample > timer.skew || timer.skew - sample > 10000) timer.skew = sample;
    else timer.skew += Math.max(-1000, (sample - timer.skew) * 0.2);
  }
  if (s.phase !== "question" || !s.question) { timer.numero = null; return; }
  if (Number.isFinite(s.fin_ms) && timer.skew !== null) timer.end = s.fin_ms - timer.skew;
  else {
    const end = now + s.restant * 1000, gap = end - timer.end;
    if (timer.numero !== s.question.numero || gap < -600 || gap > 5000) timer.end = end;
    else if (gap > 600) timer.end += Math.min(1000, gap * 0.2);  // « restant » est arrondi : on ignore les petits écarts
  }
  timer.numero = s.question.numero;
}
const secondsLeft = () => timer.numero === null ? 0 : Math.max(0, (timer.end - Date.now()) / 1000);

async function call(path, body) {
  const ctrl = new AbortController(), limit = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(path, { signal: ctrl.signal, ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }) });
    if (!res.ok) throw Object.assign(new Error(res.status), { status: res.status });
    return await res.json();
  } finally { clearTimeout(limit); }
}

// Interrogation enchaînée : la suivante part après la réponse, plus espacée tant que les erreurs durent.
let pollTimer = null, polling = false, again = false, failures = 0;
async function poll() {
  clearTimeout(pollTimer);
  if (polling) { again = true; return; }
  polling = true;
  const sent = epoch;
  try {
    const s = await call(`${base}/${slug}/etat`);
    failures = 0;
    reseau(false);
    if (sent === epoch) apply(s);  // une réponse partie avant une commande ne doit pas revenir en arrière
  } catch (e) {
    failures++; reseau(true);
    // mode "motdepasse" (le bouton de déconnexion est là) : session finie, retour à la connexion
    if (e.status === 403 && document.getElementById("deconnexion")) location.replace("/ecran/connexion");
  }
  finally {
    polling = false;
    pollTimer = setTimeout(poll, again ? 0 : Math.min(POLL_MS * 2 ** Math.min(failures, 4), POLL_MAX_MS));
    again = false;
  }
}

async function act(action, extra) {
  if (busy) return notice("Commande précédente en cours : ce dernier appui n'a pas été envoyé.");
  busy = true;
  notice("");
  try {
    const s = await call(`${base}/${slug}/action`, { action, ...extra });
    epoch++;
    apply(s);
  } catch (e) {
    notice(e.status ? `Commande refusée par le serveur (${e.status}).` : "Pas de réponse du serveur : vérifiez l'écran avant d'appuyer de nouveau.");
    poll();
  } finally { busy = false; }
}

// Message discret en bas à droite ; une chaîne vide l'efface.
let noticeTimer = null;
function notice(text) {
  let box = document.getElementById("avis");
  if (!box) {
    box = Object.assign(document.createElement("div"), { id: "avis" });
    box.setAttribute("role", "status");
    document.body.append(box);
  }
  clearTimeout(noticeTimer);
  box.textContent = text;
  box.hidden = !text;
  if (text) noticeTimer = setTimeout(() => { box.hidden = true; }, 5000);
}

// ---------------------------------------------------------------- vues
// La scène n'est reconstruite que si la vue change ; arrivées, réponses et chrono ne touchent que leur zone.
let vue = "", zone = "", vueN = 0, vueFin = "podium", minuteriePages = null;
const puces = new Map();       // accueil : pastille par jeton, gardée d'une arrivée à l'autre
const pastilles = new Map();   // question : qui a répondu (moins de 30 joueurs)
let premierDessin = true;      // accueil : au premier dessin, personne ne s'anime

function apply(s) {
  syncTimer(s);
  render(s);
}

function viewKey(s) {
  const q = s.question;
  const fixe = [s.titre, s.sous_titre, s.total, s.solo, q && q.numero, q && q.texte, q && q.choix];
  if (s.phase === "accueil") return JSON.stringify(["accueil", ...fixe, s.url, s.duree, s.bareme]);
  if (s.phase === "question" || s.phase === "fermee") return JSON.stringify(["question", ...fixe]);
  if (s.phase === "reponse") return JSON.stringify(["reponse", ...fixe, q.bonne, q.explication, s.equipes.length, s.classement, s.repartition]);
  return JSON.stringify(["fin", vueFin, ...fixe, s.classement]);
}

function render(s) {
  state = s;
  if (s.phase !== "fin") vueFin = "podium";
  const key = viewKey(s);
  if (key !== vue) construire(s, key);
  remplir();
  fillPlayers();
  clock();
}

function construire(s, key) {
  vue = key; zone = ""; vueN++;
  clearInterval(minuteriePages);
  puces.clear(); pastilles.clear(); premierDessin = true;
  const page = s.phase === "accueil" ? vueAccueil : s.phase === "reponse" ? vueRevelation
    : s.phase === "fin" ? (vueFin === "classement" ? vueClassement : vuePodium) : vueQuestion;
  app.innerHTML = page(s);
  // La politique de sécurité du serveur bloque les attributs style : les variables sont posées ici.
  for (const e of app.querySelectorAll("[data-v]")) e.style.setProperty("--v", e.dataset.v);
  for (const e of app.querySelectorAll("[data-i]")) e.style.setProperty("--i", e.dataset.i);
  app.dataset.t0 = String(performance.now());  // départ des animations de la vue (mesuré par le banc)
  reseau(failures > 0);
  dessinerQR();
  ajusterVue();
  if (s.phase === "fin" && vueFin === "classement") pagesClassement(s);
  if (s.phase === "fin" && vueFin === "podium" && s.classement.length) setTimeout(() => confetti(2000, vueN), 1800);
}

// Ce qui dépend de la place disponible : refait à la construction, au changement de taille, au chargement des polices.
function ajusterVue() {
  ajusterQuestion($(".question #titre"));
  ajusterTuiles($(".question .tuiles"));
  // Révélation : la question n'y est qu'un rappel (deux lignes, points de suspension par la feuille de style).
  // Les noms posés sur les cases (12 joueurs au plus) cèdent la place si la colonne ne tient pas, puis les réponses se resserrent.
  const g = $(".gauche-r"), ex = $("#explication"), paliersEx = ["t1", "t2", "t3", "t4"];
  const deborde = () => g && (!tient(g) || (ex && !tient(ex)));
  if (g) g.querySelector(".reponses").classList.remove("serre");
  ajuster(ex, paliersEx);
  if (deborde() && g.querySelector(".rep .qui")) {
    g.querySelectorAll(".rep .qui").forEach((e) => e.remove());
    ajuster(ex, paliersEx);
  }
  if (deborde()) { g.querySelector(".reponses").classList.add("serre"); ajuster(ex, paliersEx); }
  app.querySelectorAll(".col .nm").forEach((e) => { e.classList.remove("long"); if (e.scrollWidth > e.clientWidth) e.classList.add("long"); });
}

function remplir() {
  const s = state;
  if (!s) return;
  const key = JSON.stringify([vueN, s.phase, s.equipes.map((t) => t.jeton), s.ont_repondu, innerWidth, innerHeight]);
  if (key === zone) return;
  zone = key;
  if (s.phase === "accueil") remplirAccueil(s);
  else if (s.phase === "question" || s.phase === "fermee") remplirQuestion(s);
}

// En-tête commun : titre du quiz à gauche, repère à droite, indicateur discret quand le serveur ne répond plus.
function barre(s, droite) {
  return `<header class="barre"><span class="titre"><strong>${esc(s.titre)}</strong>${s.sous_titre ? " · " + esc(s.sous_titre) : ""}</span>
    <span class="droite"><span class="reseau" id="reseau" role="status" hidden>Connexion perdue, nouvel essai…</span><span>${droite}</span></span></header>`;
}
function reseau(coupe) {
  const r = document.getElementById("reseau");
  if (r && r.hidden === coupe) r.hidden = !coupe;
}

// ---------------------------------------------------------------- accueil
// QR code dessiné ici, à partir de l'adresse affichée : un SVG reste net à toutes les tailles, ses couleurs viennent
// du thème (.qr dans ecran.css). La marge de 4 modules est la zone de silence attendue par les téléphones.
const libQR = document.createElement("script");
libQR.src = "/static/vendor/qrcode.min.js";
libQR.onload = () => dessinerQR();
document.head.append(libQR);
function dessinerQR() {
  const boite = document.getElementById("qr");
  if (!boite || !window.qrcode) return;
  const qr = qrcode(0, "Q");
  qr.addData(state.url_qr || `${location.protocol}//${state.url}`);
  qr.make();
  const n = qr.getModuleCount(), cote = n + 8;
  let d = "";
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (qr.isDark(y, x)) d += `M${x + 4} ${y + 4}h1v1h-1z`;
  boite.innerHTML = `<svg viewBox="0 0 ${cote} ${cote}" shape-rendering="crispEdges" aria-hidden="true"><path d="${d}"/></svg>`;
}

function vueAccueil(s) {
  const b = s.bareme || BAREME_DEFAUT;
  return barre(s, `${plural(s.total, "question")} · ${s.duree} s`) + `<main class="accueil">
  <section class="gauche">
    <div class="qr" id="qr" role="img" aria-label="QR code du quiz"></div>
    <ul class="regles">
      <li><b>${s.total}</b> question${s.total > 1 ? "s" : ""}, <b>${s.duree} s</b> chacune</li>
      <li><b>${nf(b.base)}</b> points par bonne réponse</li>
      <li><b>+${b.vitesse}</b> au plus pour une réponse rapide</li>
      <li><b>+${b.serie}</b> par bonne réponse d'affilée (+${b.serie_max} au plus)</li>
    </ul>
  </section>
  <section class="droite">
    <h1>${s.solo ? "Sortez votre téléphone" : "Sortez un téléphone par équipe"}</h1>
    <p class="url">${esc(s.url)}</p>
    <div class="compteur"><strong id="compte">0</strong><span id="compte-mot"></span>
      <button class="demarrer" data-start>Démarrer le quiz</button></div>
    <div class="noms" id="noms" aria-live="polite"></div>
  </section></main>`;
}

// Noms par paliers selon N ; si même le plus petit déborde, les derniers arrivés qui tiennent, après « et N autres ».
// Seuls les nouveaux arrivés (3 au plus par tour) s'animent : la liste ne tremble pas à 300 arrivées.
function remplirAccueil(s) {
  const n = s.equipes.length, mot = s.solo ? "joueur" : "équipe";
  $("#compte").textContent = nf(n);
  $("#compte-mot").textContent = n > 1 ? `${mot}s connecté${s.solo ? "" : "e"}s` : `${mot} connecté${s.solo ? "" : "e"}`;
  $("[data-start]").disabled = !n;
  const boite = $("#noms");
  if (!n) { boite.className = "noms"; boite.replaceChildren(el("p", "vide", `En attente des ${mot}s…`)); premierDessin = false; return; }
  const presents = new Set(s.equipes.map((t) => t.jeton));
  for (const j of puces.keys()) if (!presents.has(j)) puces.delete(j);
  const recents = new Set(s.equipes.slice(-3).map((t) => t.jeton));
  const noeuds = s.equipes.map((t) => {
    let p = puces.get(t.jeton);
    if (!p) {
      p = el("span", "nom", t.nom);
      if (!premierDessin && recents.has(t.jeton)) {
        p.classList.add("nouveau");
        p.addEventListener("animationend", () => p.classList.remove("nouveau"), { once: true });
      }
      puces.set(t.jeton, p);
    }
    return p;
  });
  premierDessin = false;
  const paliers = n <= 12 ? ["t1", "t2", "t3"] : n <= 30 ? ["t2", "t3"] : ["t3"];
  for (const p of paliers) {
    boite.className = "noms " + p;
    boite.replaceChildren(...noeuds);
    if (tient(boite)) return;
  }
  const dessiner = (k) => boite.replaceChildren(el("span", "nom autres", `et ${plural(n - k, "autre")}`), ...noeuds.slice(n - k));
  let bas = 0, haut = n - 1;
  while (bas < haut) { const k = Math.ceil((bas + haut) / 2); dessiner(k); if (tient(boite)) bas = k; else haut = k - 1; }
  dessiner(bas);
}

// ---------------------------------------------------------------- question
function vueQuestion(s) {
  const q = s.question;
  return barre(s, `Question ${q.numero} / ${q.total}`) + `<main class="question">
  <div class="entete"><h1 id="titre">${esc(q.texte)}</h1>
    <div class="chrono" id="chrono" role="timer"><span id="num"></span></div></div>
  <div class="tuiles">${q.choix.map((c, i) => {
    const l = LETTRES[i];
    return `<div class="tuile ${l}"><span class="lettre">${l}${sym(l)}</span><span class="txt">${esc(c)}</span></div>`;
  }).join("")}</div>
  <div class="repondu">
    <div class="ligne"><p><strong id="nb-rep">0</strong> / <span id="nb-tot">0</span> ont répondu<span class="clos" id="clos" hidden> · temps écoulé, touche suivante pour révéler</span></p>
      <div class="jauge"><i id="jauge"></i></div></div>
    <div class="qui-repond" id="qui-repond" hidden></div>
  </div></main>`;
}

// Compteur et jauge ; les noms seulement sous 30 joueurs, et seulement s'ils tiennent tous.
function remplirQuestion(s) {
  const n = s.equipes.length, faits = new Set(s.ont_repondu);
  $("#nb-rep").textContent = nf(s.ont_repondu.length);
  $("#nb-tot").textContent = nf(n);
  $("#jauge").style.width = `${n ? (100 * s.ont_repondu.length) / n : 0}%`;
  $("#clos").hidden = s.phase !== "fermee";
  $(".question").classList.toggle("fermee", s.phase === "fermee");
  const boite = $("#qui-repond");
  if (n >= 30) { boite.hidden = true; boite.replaceChildren(); return; }
  const presents = new Set(s.equipes.map((t) => t.jeton));
  for (const j of pastilles.keys()) if (!presents.has(j)) pastilles.delete(j);
  const noeuds = s.equipes.map((t) => {
    let p = pastilles.get(t.jeton);
    if (!p) pastilles.set(t.jeton, (p = el("span", "", t.nom)));
    p.classList.toggle("fait", faits.has(t.jeton));
    return p;
  });
  if (noeuds.length !== boite.children.length || noeuds.some((p, i) => boite.children[i] !== p)) boite.replaceChildren(...noeuds);
  boite.hidden = false;
  if (!tient(boite)) boite.hidden = true;
}

function clock() {
  const ch = document.getElementById("chrono"), num = document.getElementById("num");
  if (!ch || !num || !state || !state.question) return;
  const enCours = state.phase === "question", reste = enCours ? secondsLeft() : 0;
  ch.style.setProperty("--p", Math.min(1, reste / (state.duree || 30)).toFixed(3));
  ch.classList.toggle("tard", enCours && reste <= 5);
  const t = String(Math.ceil(reste));
  if (num.textContent !== t) { num.textContent = t; ch.setAttribute("aria-label", `${t} secondes restantes`); }
}

// ---------------------------------------------------------------- révélation (un seul écran)
function vueRevelation(s) {
  const q = s.question, N = s.equipes.length, rep = s.repartition || {};
  const pct = (x) => (N ? Math.round((100 * x) / N) : 0);
  const nbJuste = (rep[q.bonne] || []).length;
  const repondu = Object.values(rep).reduce((a, l) => a + l.length, 0), sans = Math.max(0, N - repondu);
  const lignes = q.choix.map((c, i) => {
    const l = LETTRES[i], qui = rep[l] || [], bonne = l === q.bonne;
    return `<li class="rep${bonne ? " bonne " + l : ""}" data-v="${N ? qui.length / N : 0}">
      <span class="badge ${l}" aria-label="Réponse ${l}">${l}${sym(l)}</span>
      <div class="milieu"><p class="txt">${esc(c)}</p><div class="piste"><i></i></div>
        ${N <= 12 && qui.length ? `<div class="qui">${qui.map((n) => `<span>${esc(n)}</span>`).join("")}</div>` : ""}</div>
      <span class="marque"${bonne ? ' aria-label="Bonne réponse"' : ""}>${bonne ? "✓" : ""}</span>
      <span class="nb"><strong>${nf(qui.length)}</strong><span>${pct(qui.length)} %</span></span></li>`;
  }).join("");
  const c = s.classement || [], nbTop = Math.min(5, c.length);
  const top = c.slice(0, 5).map((r, i) => {
    const d = r.rang_precedent == null ? null : r.rang_precedent - r.rang;
    const mvt = d === null ? `<span class="mvt-vide"></span>`
      : d > 0 ? `<span class="mvt monte" aria-label="monte de ${d}">▲ ${d}</span>`
        : d < 0 ? `<span class="mvt descend" aria-label="descend de ${-d}">▼ ${-d}</span>`
          : `<span class="mvt stable" aria-label="même place">=</span>`;
    const gain = r.juste ? `<b>+${nf(r.points_question ?? r.gain)}</b> pts${r.serie >= 2 ? ` · <em>${r.serie} d'affilée</em>` : ""}`
      : r.juste === false ? "0 pt cette fois" : "pas de réponse";
    return `<li data-i="${i}"><span class="rang">${r.rang}</span>${mvt}
      <div class="qui"><span class="nom-t${r.nom.length > 16 ? " long" : ""}">${esc(r.nom)}</span><span class="gain">${gain}</span></div>
      <span class="score">${nf(r.score)}</span></li>`;
  }).join("");
  return barre(s, `Question ${q.numero} / ${q.total}`) + `<main class="revel">
  <h1 id="titre">${esc(q.texte)}</h1>
  <div class="corps">
    <section class="gauche-r">
      <ol class="reponses${q.choix.some((x) => x.length > 60) ? " long" : ""}">${lignes}</ol>
      ${sans ? `<p class="sans">Pas de réponse : ${nf(sans)} (${pct(sans)} %)</p>` : ""}
      ${q.explication ? `<div class="explication" id="explication">${esc(q.explication)}</div>` : ""}
    </section>
    <aside class="tableau">
      <p class="trouve"><strong>${nf(nbJuste)}</strong>sur ${nf(N)} ${nbJuste > 1 ? "ont" : "a"} trouvé</p>
      ${nbTop ? `<h2>Top ${nbTop} après ${plural(q.numero, "question")}</h2>
      <ol class="top">${top}</ol>` : `<p class="personne">Personne n'a joué.</p>`}
    </aside>
  </div></main>`;
}

// ---------------------------------------------------------------- podium (3e, 2e, 1er : fin à 2,4 s)
function vuePodium(s) {
  const c = s.classement || [];
  const marche = (r, place) => r ? `<div class="marche p${place}">
    <div class="qui"><span class="nom-p${r.nom.length > 14 ? " long" : ""}">${esc(r.nom)}</span>
      <span class="pts">${nf(r.score)} points</span>
      <span class="det">${r.bonnes} / ${s.total} bonnes réponses</span></div>
    <div class="bloc" aria-label="${r.rang === 1 ? "1er" : r.rang + "e"}">${r.rang}</div></div>` : `<div class="marche p${place} vide"></div>`;
  return barre(s, c.length > 3 ? "Touche suivante : classement complet" : plural(c.length, s.solo ? "joueur" : "équipe")) + `<main class="final">
  <div class="titre-f"><h1>Classement final</h1></div>
  ${c.length ? `<div class="estrade">${marche(c[1], 2)}${marche(c[0], 1)}${marche(c[2], 3)}</div>` : `<p class="personne">Personne n'a joué.</p>`}</main>`;
}

// ---------------------------------------------------------------- classement complet (17 lignes par colonne, 3 colonnes au plus)
const PAR_COL = 17, PERIODE_MS = 8000;
function vueClassement(s) {
  return barre(s, `${plural(s.classement.length, s.solo ? "joueur" : "équipe")} · touche suivante : podium`) + `<main class="complet">
  <div class="tete"><h1>Classement complet</h1><div class="pages" id="pages" aria-live="polite" hidden><span id="pages-txt"></span><span class="minuterie"><i></i></span></div></div>
  <div class="colonnes" id="colonnes"></div></main>`;
}

function pagesClassement(s) {
  const c = s.classement, N = c.length;
  const nbCol = N <= PAR_COL ? 1 : N <= 2 * PAR_COL ? 2 : 3, parPage = nbCol * PAR_COL, nbPages = Math.max(1, Math.ceil(N / parPage));
  let page = 0;
  const ligne = (r) => `<li class="${r.rang <= 3 ? "m" + r.rang : ""}"><span class="rg">${r.rang}</span>
    <span class="nm${r.nom.length > 18 ? " long" : ""}">${esc(r.nom)}</span><span class="sc">${nf(r.score)}</span></li>`;
  const dessiner = () => {
    const tranche = c.slice(page * parPage, (page + 1) * parPage);
    const parCol = nbPages === 1 ? Math.ceil(tranche.length / nbCol) : PAR_COL;
    const cols = Array.from({ length: nbCol }, (_, k) => tranche.slice(k * parCol, (k + 1) * parCol));
    const boite = el("div", `colonnes c${nbCol} page-entre`);
    boite.id = "colonnes";
    boite.innerHTML = cols.map((col) => `<ol class="col">${col.map(ligne).join("")}</ol>`).join("");
    $("#colonnes").replaceWith(boite);
    boite.querySelectorAll(".nm").forEach((e) => { if (e.scrollWidth > e.clientWidth) e.classList.add("long"); });
    if (nbPages > 1) {
      $("#pages").hidden = false;
      $("#pages-txt").textContent = `Places ${page * parPage + 1} à ${page * parPage + tranche.length} · page ${page + 1} / ${nbPages}`;
    }
  };
  dessiner();
  if (nbPages > 1) minuteriePages = setInterval(() => { page = (page + 1) % nbPages; dessiner(); }, PERIODE_MS);
}

// Confettis aux couleurs des réponses, à l'arrivée du premier sur le podium.
function confetti(dureeMs, n) {
  const cv = document.getElementById("confetti");
  if (!cv || n !== vueN) return;
  const ctx = cv.getContext("2d"), W = (cv.width = innerWidth), H = (cv.height = innerHeight);
  const style = getComputedStyle(document.documentElement);
  const couleurs = [1, 2, 3, 4, 5].map((i) => style.getPropertyValue(`--confetti-${i}`).trim());
  const bouts = Array.from({ length: 160 }, () => ({ x: Math.random() * W, y: -Math.random() * H * 0.5, s: H * (0.008 + Math.random() * 0.008),
    vy: H * (0.006 + Math.random() * 0.006), vx: -1.5 + Math.random() * 3, r: Math.random() * 6, vr: -0.2 + Math.random() * 0.4,
    c: couleurs[Math.floor(Math.random() * couleurs.length)] }));
  const t0 = performance.now();
  (function image(t) {
    ctx.clearRect(0, 0, W, H);
    if (t - t0 >= dureeMs || n !== vueN) return;
    bouts.forEach((b) => { b.y += b.vy; b.x += b.vx; b.r += b.vr;
      ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.r); ctx.fillStyle = b.c; ctx.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); ctx.restore(); });
    requestAnimationFrame(image);
  })(t0);
}

// Touche suivante : au podium, bascule locale vers le classement complet (le serveur n'a plus d'étape après « fin »).
function suivant() {
  if (state && state.phase === "fin") {
    vueFin = vueFin === "podium" && state.classement.length > 3 ? "classement" : "podium";
    return render(state);
  }
  act("suivant");
}

// Panneau « Joueurs » : tous les noms, une recherche et une croix par nom, par-dessus l'écran.
// Il vit hors de #app : l'écran derrière se rafraîchit sans toucher à la saisie.
let panel = null;
const roster = new Map();  // jeton -> { item, key }, dans l'ordre d'arrivée : une arrivée ne déplace personne
const fold = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/œ/g, "oe").replace(/æ/g, "ae");

function buildPanel() {
  const root = el("div");
  root.id = "joueurs";
  root.hidden = true;
  const box = el("div", "panel"), head = el("div", "head"), title = el("h2", "", "Joueurs"), count = el("span", "count");
  const close = el("button", "close", "Fermer"), search = el("input"), list = el("ul"), empty = el("p", "hint");
  title.id = "joueurs-titre";
  Object.entries({ role: "dialog", "aria-modal": "true", "aria-labelledby": title.id }).forEach(([k, v]) => box.setAttribute(k, v));
  count.setAttribute("role", "status");
  Object.assign(close, { type: "button", title: "Échap" });
  Object.assign(search, { type: "search", placeholder: "Chercher un nom", autocomplete: "off", spellcheck: false });
  search.setAttribute("aria-label", "Chercher un nom");
  close.addEventListener("click", closePlayers);
  search.addEventListener("input", () => { list.scrollTop = 0; filterPlayers(); });
  list.addEventListener("click", removeFrom);
  head.append(title, count, close);
  box.append(head, search, empty, list);
  root.append(box);
  document.body.append(root);
  return { root, count, search, list, empty };
}

const behind = (inert) => [app, document.getElementById("controls")].forEach((node) => { node.inert = inert; });
const panelOpen = () => panel !== null && !panel.root.hidden;

function openPlayers() {
  panel = panel || buildPanel();
  panel.root.hidden = false;
  behind(true);
  panel.search.value = "";
  panel.list.scrollTop = 0;
  fillPlayers();
  panel.search.focus();
}

function closePlayers() {
  panel.root.hidden = true;
  behind(false);
  document.activeElement?.blur();
}

function fillPlayers() {
  if (!panelOpen() || !state) return;
  const present = new Set(state.equipes.map((t) => t.jeton));
  for (const [jeton, row] of roster) {
    if (present.has(jeton)) continue;
    if (row.item.contains(document.activeElement)) panel.search.focus();
    row.item.remove();
    roster.delete(jeton);
  }
  for (const t of state.equipes) {
    if (roster.has(t.jeton)) continue;
    const item = el("li"), cross = el("button", "", "×");
    Object.assign(cross, { type: "button", title: "Retirer" });
    cross.setAttribute("aria-label", `Retirer ${t.nom}`);
    Object.assign(cross.dataset, { remove: t.jeton, name: t.nom });
    item.append(el("span", "nom", t.nom), cross);
    roster.set(t.jeton, { item, key: fold(t.nom) });
    panel.list.append(item);
  }
  filterPlayers();
}

function filterPlayers() {
  const wanted = fold(panel.search.value.trim());
  let shown = 0;
  for (const row of roster.values()) {
    row.item.hidden = !row.key.includes(wanted);
    if (!row.item.hidden) shown++;
  }
  const total = roster.size, who = state?.solo ? "joueur" : "équipe";
  const count = wanted ? `${shown} sur ${plural(total, who)}` : plural(total, who);
  if (panel.count.textContent !== count) panel.count.textContent = count;
  panel.empty.textContent = total ? "Aucun nom ne correspond." : "Personne pour l'instant.";
  panel.empty.hidden = shown > 0;
}

function removeFrom(e) {
  const cross = e.target.closest("[data-remove]");
  if (cross && confirm(`Retirer l'équipe « ${cross.dataset.name} » ?`)) act("retirer", { jeton: cross.dataset.remove });
}

document.addEventListener("keydown", (e) => {
  // Panneau ouvert : le clavier sert à chercher, aucune commande du quiz ne part.
  if (panelOpen()) {
    if (e.key === "Escape") { e.preventDefault(); closePlayers(); }
    return;
  }
  if (e.key.toLowerCase() === "j" && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); return openPlayers(); }
  if (["ArrowRight", " ", "Enter", "PageDown"].includes(e.key)) { e.preventDefault(); if (!e.repeat) suivant(); }
  if (e.key === "f") document.documentElement.requestFullscreen?.();
});
document.getElementById("controls").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.action === "plein-ecran") return document.documentElement.requestFullscreen?.();
  if (b.dataset.action === "joueurs") return openPlayers();
  if (b.dataset.confirm && !confirm(b.dataset.confirm)) return;
  if (b.dataset.action === "suivant") suivant(); else act(b.dataset.action);
  b.blur();
});

app.addEventListener("click", (e) => {
  if (e.target.closest("[data-start]")) act("suivant");
});
const reajuster = () => { if (!state) return; zone = ""; ajusterVue(); remplir(); };
addEventListener("resize", reajuster);
document.fonts.ready.then(reajuster);
addEventListener("online", poll);

poll();
setInterval(clock, 100);
