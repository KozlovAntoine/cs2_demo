// Ajoute un bouton "télécharger la démo" sur chaque ligne de https://www.hltv.org/results
// Le clic récupère la page du match, y lit le lien /download/demo/<id> et lance le téléchargement.

const ICONS = { idle: "⬇", queued: "⏳", loading: "…", done: "✓", none: "∅", error: "!" };
const TITLES = {
  idle: "Télécharger la démo",
  queued: "En file d'attente (re-cliquer pour annuler)",
  loading: "Recherche du lien…",
  done: "Téléchargement lancé (re-cliquer pour relancer)",
  none: "Pas de démo dispo pour ce match",
  error: "Erreur, re-cliquer pour réessayer",
};

const demoLinkCache = new Map();

// Nombre de téléchargements par match, gardé entre les visites (localStorage de hltv.org).
const STORAGE_KEY = "hdb-downloads";

function loadCounts() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
  } catch {
    return {};
  }
}

function matchId(matchPath) {
  const m = matchPath.match(/^\/matches\/(\d+)/);
  return m ? m[1] : matchPath;
}

function getCount(matchPath) {
  return loadCounts()[matchId(matchPath)] || 0;
}

function incrementCount(matchPath) {
  const counts = loadCounts();
  const id = matchId(matchPath);
  counts[id] = (counts[id] || 0) + 1;
  localStorage.setItem(STORAGE_KEY, JSON.stringify(counts));
  return counts[id];
}

function setBadge(btn, count) {
  let badge = btn.parentElement.querySelector(".hdb-badge");
  if (!count) return badge && badge.remove();
  if (!badge) {
    badge = document.createElement("span");
    badge.className = "hdb-badge";
    btn.parentElement.appendChild(badge);
  }
  badge.textContent = count;
  badge.title = `Déjà téléchargée ${count} fois`;
}

function setState(btn, state) {
  btn.dataset.state = state;
  btn.textContent = ICONS[state];
  btn.title = TITLES[state];
}

async function findDemoLink(matchPath) {
  if (demoLinkCache.has(matchPath)) return demoLinkCache.get(matchPath);
  const res = await fetch(matchPath, { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const doc = new DOMParser().parseFromString(await res.text(), "text/html");
  const el = doc.querySelector("[data-demo-link]");
  const link = el ? el.getAttribute("data-demo-link") : null;
  demoLinkCache.set(matchPath, link);
  return link;
}

function startDownload(path) {
  const a = document.createElement("a");
  a.href = new URL(path, location.origin).href;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// File d'attente : un téléchargement au plus toutes les 10 s, pour éviter les 429 de HLTV.
const QUEUE_DELAY_MS = 10_000;
const queue = [];
let lastStart = -Infinity;
let timer = null;

function refreshQueueTitles() {
  queue.forEach((job, i) => {
    job.btn.title = `En file d'attente (${i + 1}/${queue.length}), re-cliquer pour annuler`;
  });
}

function pump() {
  if (timer || !queue.length) return;
  const wait = Math.max(0, lastStart + QUEUE_DELAY_MS - Date.now());
  timer = setTimeout(() => {
    timer = null;
    const job = queue.shift();
    if (!job) return;
    lastStart = Date.now();
    refreshQueueTitles();
    runJob(job.btn, job.matchPath).finally(pump);
  }, wait);
}

function enqueue(btn, matchPath) {
  queue.push({ btn, matchPath });
  setState(btn, "queued");
  refreshQueueTitles();
  pump();
}

function cancel(btn) {
  const i = queue.findIndex((job) => job.btn === btn);
  if (i !== -1) queue.splice(i, 1);
  setState(btn, "idle");
  refreshQueueTitles();
}

function onClick(event, btn, matchPath) {
  // Le bouton est dans le <a> de la ligne : on empêche l'ouverture du match.
  event.preventDefault();
  event.stopPropagation();
  const state = btn.dataset.state;
  if (state === "loading" || state === "none") return;
  if (state === "queued") return cancel(btn);
  enqueue(btn, matchPath);
}

async function runJob(btn, matchPath) {
  setState(btn, "loading");
  try {
    const link = await findDemoLink(matchPath);
    if (!link) return setState(btn, "none");
    startDownload(link);
    setState(btn, "done");
    setBadge(btn, incrementCount(matchPath));
  } catch (err) {
    console.warn("[HLTV Demo Button]", matchPath, err);
    setState(btn, "error");
  }
}

function decorate(resultCon) {
  if (resultCon.dataset.hdb) return;
  const anchor = resultCon.querySelector("a[href^='/matches/']");
  const row = resultCon.querySelector("table tr");
  if (!anchor || !row) return;
  resultCon.dataset.hdb = "1";

  const matchPath = anchor.getAttribute("href");
  const cell = document.createElement("td");
  cell.className = "hdb-cell";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "hdb-btn";
  setState(btn, "idle");
  btn.addEventListener("click", (e) => onClick(e, btn, matchPath));
  const wrap = document.createElement("span");
  wrap.className = "hdb-wrap";
  wrap.appendChild(btn);
  cell.appendChild(wrap);
  row.appendChild(cell);
  setBadge(btn, getCount(matchPath));
}

function decorateAll(root = document) {
  root.querySelectorAll(".result-con").forEach(decorate);
}

decorateAll();
new MutationObserver(() => decorateAll()).observe(document.body, {
  childList: true,
  subtree: true,
});
