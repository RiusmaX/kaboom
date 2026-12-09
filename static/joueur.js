// Page d'une équipe (téléphone) : rejoindre, répondre, voir le résultat.
// L'état est sondé chaque seconde (plus espacé si le réseau manque) ; le jeton d'équipe reste dans le navigateur
// (localStorage) pour survivre à un rechargement de la page.
const slug = document.body.dataset.slug;
const app = document.getElementById("app");
const KEY = "quiz_" + slug;
const LETTERS = "ABCD";

let token = null;
try { token = localStorage.getItem(KEY); } catch (e) { /* navigation privée : on garde le jeton en mémoire */ }
let state = null, lastKey = "", lastPlace = "", epoch = 0, choices = 0, offline = false;
const TIMEOUT_MS = 4000, JOIN_TIMEOUT_MS = 10000, POLL_MS = 1000, POLL_MAX_MS = 4000;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const remember = (t) => { token = t; try { t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY); } catch (e) {} };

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

async function call(path, body, ms = TIMEOUT_MS) {
  const ctrl = new AbortController(), limit = setTimeout(() => ctrl.abort(), ms);
  try {
    const res = await fetch(path, { signal: ctrl.signal, ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }) });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data) throw Object.assign(new Error((data && data.erreur) || "Erreur réseau."), { status: res.status });
    return data;
  } catch (e) {
    throw e.status ? e : new Error("Erreur réseau.");
  } finally { clearTimeout(limit); }
}

function apply(s) {
  syncTimer(s);
  render(s);
}

// Interrogation enchaînée : la suivante part après la réponse, plus espacée tant que les erreurs durent.
let pollTimer = null, polling = false, again = false, failures = 0;
async function poll() {
  clearTimeout(pollTimer);
  if (polling) { again = true; return; }
  polling = true;
  const sent = epoch;
  try {
    const s = await call(`/api/${slug}/etat?j=${encodeURIComponent(token || "")}`);
    failures = 0;
    setOffline(false);
    if (sent === epoch) {  // sinon : partie avant une inscription ou une réponse, elle est périmée
      if (token && !s.equipe) remember(null);  // partie effacée par le formateur
      apply(s);
    }
  } catch (e) {
    failures++;
    if (state) setOffline(true);
    else app.innerHTML = `<main class="attente"><p class="ok">Connexion impossible</p><p>Vérifiez le réseau, la page réessaie toute seule.</p></main>`;
  } finally {
    polling = false;
    pollTimer = setTimeout(poll, again ? 0 : Math.min(POLL_MS * 2 ** Math.min(failures, 4), POLL_MAX_MS));
    again = false;
  }
}

const nf = (n) => Number(n).toLocaleString("fr-FR");
const ordinal = (r) => (r === 1 ? "1er" : `${r}e`);
const plural = (n, word) => `${nf(n)} ${word}${n > 1 ? "s" : ""}`;
const sym = (l) => `<span class="sym" data-l="${l}" aria-hidden="true"></span>`;
const pill = (l) => `<span class="pastille ${l}">${l}${sym(l)}</span>`;
const stepLabel = (s) => !s.equipe ? "" : s.phase === "accueil" ? "Avant le début" : s.phase === "fin" ? "Fin du quiz"
  : s.question ? `Question ${s.question.numero} / ${s.question.total}` : "";

// En-tête commun : nom à gauche ; à droite l'étape, remplacée par « Reconnexion… » pendant une coupure.
function screen(s, main) {
  app.innerHTML = `<header><strong>${esc(s.equipe || s.titre || document.title)}</strong><span id="droite"></span></header>${main}`;
  showStatus();
}
function showStatus() {
  const right = document.getElementById("droite");
  if (!right || !state) return;
  right.className = offline ? "reco" : "etape";
  right.setAttribute("role", "status");
  right.textContent = offline ? "Reconnexion…" : stepLabel(state);
  const note = app.querySelector(".note");
  if (note) note.innerHTML = offline ? `${state.ma_reponse ? "Votre réponse est gardée. " : ""}La page se reconnecte toute seule.` : noteText(state);
}
function setOffline(value) {
  if (offline === value) return;
  offline = value;
  showStatus();
}

// Un écran n'est redessiné que s'il change ; le nombre de joueurs et la carte de rang se mettent à jour sur place.
function render(s) {
  state = s;
  syncFull(s);
  const key = JSON.stringify([s.phase, s.equipe, s.question && s.question.numero, s.ma_reponse]);
  const place = JSON.stringify([s.equipes, s.score, s.rang, s.devant, s.derriere]);
  if (key !== lastKey) {
    lastKey = key;
    lastPlace = place;
    if (!s.equipe) renderJoin();
    else if (s.phase === "accueil") renderLobby(s);
    else if (s.phase === "question" || s.phase === "fermee") renderQuestion(s);
    else if (s.phase === "reponse") renderAnswer(s);
    else if (s.phase === "fin") renderEnd(s);
  } else if (place !== lastPlace) {
    lastPlace = place;
    if (s.phase === "accueil" && s.equipe) document.getElementById("compte").innerHTML = headCount(s);
    else if (s.phase === "reponse") { document.querySelector(".place").outerHTML = rankCard(s); fitExplanation(); }
    else if (s.phase === "fin") renderEnd(s);
  }
  updateTimer();
}

function renderJoin(error) {
  screen(state, `<main><form class="carte" id="join">
    <h1>Rejoindre le quiz</h1>
    <p>${state.solo ? "Votre prénom ou un pseudo : il s'affichera au tableau." : "Un seul téléphone par équipe. Choisissez un nom : il s'affichera au tableau."}</p>
    <label for="nom">${state.solo ? "Prénom ou pseudo" : "Nom de l'équipe"}</label>
    <input id="nom" maxlength="24" autocomplete="off" required placeholder="${state.solo ? "Camille" : "Agence 1"}">
    <p class="${error ? "erreur" : "aide"}" role="status">${error ? esc(error) : "24 caractères au plus."}</p>
    <button type="submit" class="gros-bouton">Rejoindre</button></form></main>`);
  document.getElementById("join").addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = e.target.querySelector("button");
    if (button.disabled) return;
    button.disabled = true;
    const name = document.getElementById("nom").value;
    try {
      const r = await call(`/api/${slug}/rejoindre`, { nom: name }, JOIN_TIMEOUT_MS);
      remember(r.jeton); epoch++; lastKey = ""; poll();
    } catch (err) {
      renderJoin(err.message);
      document.getElementById("nom").value = name;
    }
  });
}

const headCount = (s) => `<b>${nf(s.equipes)}</b> ${s.equipes > 1 ? "joueurs connectés" : "joueur connecté"}`;
function renderLobby(s) {
  const b = s.bareme;
  screen(s, `<main class="attente">
    <p class="ok">C'est noté !</p><span class="moi">${esc(s.equipe)}</span>
    <p>Votre nom est au tableau. Gardez cette page ouverte : le quiz commence dans un instant.</p>
    <p class="compte" id="compte">${headCount(s)}</p>
    <ul class="regles-tel"><li><b>${s.total}</b> questions, <b>${s.duree} s</b> chacune</li><li><b>${nf(b.base)}</b> points par bonne réponse</li>
      <li>jusqu'à <b>+${b.vitesse}</b> si vous répondez vite</li><li><b>+${b.serie}</b> par bonne réponse d'affilée (<b>+${b.serie_max}</b> au plus)</li></ul></main>`);
}

function noteText(s) {
  if (s.phase === "fermee") return "Réponses closes.";
  if (s.ma_reponse) return `Réponse <b>${esc(s.ma_reponse)}</b> envoyée. Vous pouvez changer d'avis jusqu'à la fin du temps.`;
  return `${s.solo ? "" : "Mettez-vous d'accord, puis "}${s.solo ? "Touchez" : "touchez"} votre réponse : la rapidité rapporte un petit bonus.`;
}

function renderQuestion(s) {
  const q = s.question, closed = s.phase === "fermee";
  screen(s, `<main class="jeu">
    <p class="q-texte${q.texte.length > 80 ? " long" : ""}">${esc(q.texte)}</p>
    <div class="temps" id="temps"><div class="piste"><i id="bar"></i></div><span id="secondes"></span></div>
    <div class="choix${q.choix.length === 2 ? " deux" : ""}${s.ma_reponse || closed ? " envoye" : ""}">${q.choix.map((c, i) => {
      const l = LETTERS[i], picked = s.ma_reponse === l;
      return `<button class="${l}${picked ? " choisi" : ""}" data-l="${l}" aria-pressed="${picked}"${closed ? " disabled" : ""}>
        <b>${l}${sym(l)}</b><span class="txt">${esc(c)}</span>${picked ? `<span class="envoyee">✓ Envoyée</span>` : ""}</button>`;
    }).join("")}</div>
    <p class="note"></p></main>`);
  app.querySelectorAll(".choix button").forEach((b) => b.addEventListener("click", () => choose(b.dataset.l)));
  fitQuestion();
}

// Question ou choix très longs : on réduit le texte par paliers plutôt que de le couper.
function fitQuestion() {
  const main = app.querySelector("main.jeu");
  if (!main) return;
  const overflows = () => [main, ...main.querySelectorAll(".choix button")].some((el) => el.scrollHeight > el.clientHeight + 1);
  main.classList.remove("p1", "p2");
  for (const step of ["p1", "p2"]) {
    if (!overflows()) break;
    main.classList.remove("p1");
    main.classList.add(step);
  }
}

// Écart avec le joueur juste devant ; en tête, avance sur le suivant.
function gapText(s) {
  if (s.devant) return `À <b>${plural(s.devant.points - s.score, "point")}</b> de ${esc(s.devant.nom)} (${ordinal(s.devant.rang)})`;
  if (s.derriere) return `En tête, <b>${plural(s.score - s.derriere.points, "point")}</b> d'avance sur ${esc(s.derriere.nom)}`;
  return "En tête";
}
const rankCard = (s) => `<div class="place"><span class="rg">${ordinal(s.rang)}<small> sur ${nf(s.equipes)}</small></span>
  <span class="total"><b>${nf(s.score)}</b> points au total</span><span class="ecart">${gapText(s)}</span></div>`;

function renderAnswer(s) {
  const q = s.question;
  const [kind, icon, word] = !s.ma_reponse ? ["sans", "–", "Pas de réponse"] : s.ma_reponse === q.bonne ? ["juste", "✓", "Juste !"] : ["faux", "✗", "Raté"];
  const detail = [`${nf(s.bareme.base)} bonne réponse`, s.vitesse ? `+${s.vitesse} rapidité` : "", s.bonus_serie ? `+${s.bonus_serie} série` : ""].filter(Boolean).join(" · ");
  const body = kind === "juste"
    ? `<p class="gain">+${nf(s.points_question)} points<small>${detail}</small></p>${s.serie >= 2 ? `<p class="serie">${s.serie} bonnes réponses d'affilée</p>` : ""}`
    : `<div class="bonne-rep"><span class="titre">La bonne réponse</span>${pill(q.bonne)}<span class="lib">${esc(q.choix[LETTERS.indexOf(q.bonne)])}</span>
        ${s.ma_reponse ? `<span class="vous">Vous aviez répondu ${pill(s.ma_reponse)}</span>` : ""}</div>`;
  screen(s, `<main class="resultat">
    <section class="verdict ${kind}" role="status"><span class="icone" aria-hidden="true">${icon}</span><span class="mot">${word}</span></section>
    ${body}
    ${q.explication ? `<section class="explication" tabindex="0" aria-label="Explication"><p>${esc(q.explication)}</p></section>` : ""}
    ${rankCard(s)}</main>`);
  fitExplanation();
}

// Explication : 16 px, puis 15, 14, 13 ; si elle ne tient toujours pas, l'encart seul défile.
function fitExplanation() {
  const box = app.querySelector(".explication");
  if (!box) return;
  for (const size of [16, 15, 14, 13]) {
    box.style.fontSize = `${size}px`;
    if (box.scrollHeight <= box.clientHeight + 1) break;
  }
}

function renderEnd(s) {
  const medal = { 1: ["or", "Médaille d'or"], 2: ["argent", "Médaille d'argent"], 3: ["bronze", "Médaille de bronze"] }[s.rang];
  screen(s, `<main class="fin">
    <div class="medaille ${medal ? medal[0] : "aucune"}">${ordinal(s.rang)}</div>
    <p class="sur">sur ${plural(s.equipes, s.solo ? "joueur" : "équipe")}</p>${medal ? `<p class="titre-m">${medal[1]}</p>` : ""}
    <p class="chiffres"><b>${nf(s.score)}</b> points · <b>${s.bonnes} / ${s.total}</b> bonnes réponses</p>
    <div class="place"><span class="ecart">${gapText(s)}</span></div></main>`);
}

async function choose(letter) {
  const mine = ++choices;
  try {
    const s = await call(`/api/${slug}/repondre`, { jeton: token, lettre: letter });
    if (mine !== choices) return;  // une réponse plus récente est partie entre-temps
    epoch++;
    setOffline(false);
    apply(s);
    openFull(letter);
  } catch (err) {
    if (err.status === 404) { remember(null); epoch++; lastKey = ""; }
    const note = app.querySelector(".note");
    if (mine === choices && note) note.textContent = err.status ? err.message : "Réponse peut-être non reçue : touchez-la de nouveau.";
    poll();
  }
}

// Carte plein écran, à lever au signal ; un toucher la referme. Posée hors de #app : un redessin ne l'efface pas.
const full = document.body.appendChild(document.createElement("button"));
full.type = "button";
full.id = "full";
full.hidden = true;
full.addEventListener("click", () => { full.hidden = true; });
function openFull(letter) {
  if (!state.question || state.ma_reponse !== letter || (state.phase !== "question" && state.phase !== "fermee")) return;
  full.className = letter;
  full.dataset.numero = state.question.numero;
  full.innerHTML = `<span class="envoyee">✓ Envoyée</span><span class="lettre">${letter}</span>${sym(letter)}<small></small>`;
  full.hidden = false;
  syncFull(state);
}
// Fermée quand la question change ou que la réponse tombe ; elle reste levée une fois les réponses closes.
function syncFull(s) {
  if (full.hidden) return;
  if (!s.equipe || !s.question || String(s.question.numero) !== full.dataset.numero || (s.phase !== "question" && s.phase !== "fermee")) full.hidden = true;
  else full.querySelector("small").textContent = s.phase === "fermee" ? "Réponses closes. Touchez pour revenir." : "Touchez pour changer de réponse";
}

function updateTimer() {
  const bar = document.getElementById("bar");
  if (!bar || !state || !state.question) return;
  const left = state.phase === "question" ? secondsLeft() : 0;
  bar.style.width = `${Math.min(100, (100 * left) / (state.duree || 30))}%`;
  document.getElementById("secondes").textContent = `${Math.ceil(left)} s`;
  document.getElementById("temps").classList.toggle("tard", left <= 5);
}

addEventListener("online", poll);
addEventListener("offline", () => { if (state) setOffline(true); });
addEventListener("resize", () => { fitQuestion(); fitExplanation(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
document.fonts.ready.then(() => { fitQuestion(); fitExplanation(); });

poll();
setInterval(updateTimer, 200);
