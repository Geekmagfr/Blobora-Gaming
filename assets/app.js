const appRoot = document.querySelector(".gaming-module");
const openedOnTv = appRoot.dataset.tvMode === "1";
const csrfToken = appRoot?.dataset.csrf || "";
"use strict";
// Lit le gamelist.xml de chaque système (format EmulationStation / Recalbox) et affiche les jeux.
const $ = s => document.querySelector(s);
const state = { games: [], names: {}, filtered: [], saveInventory: null, saveInventoryPromise: null, scrapSystems: [] };
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
};
let favs = new Set(store.get("favs", []));
// Préférences mémorisées dans le navigateur : filtres, tri, vue, taille des vignettes
const DEFAULTS = { sys: "", genre: "", publisher: "", players: "", yearMin: "", yearMax: "", minRating: "0",
  saveFilter: "", noCover: false, favOnly: false, sort: "name", view: "grid", lastView: "grid", size: "m", panel: false };
const prefs = Object.assign({}, DEFAULTS, store.get("prefs", {}));
if (!store.get("prefs", null) && store.get("list", false)) prefs.view = "list";      // ancien réglage « liste »
if (prefs.view === "couch") prefs.view = prefs.lastView === "list" ? "list" : "grid";
const savePrefs = () => store.set("prefs", {...prefs, view: prefs.view === "couch" ? prefs.lastView : prefs.view});

function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") n.className = v; else if (k === "text") n.textContent = v; else if (k.startsWith("on")) n[k] = v; else n.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) n.append(c);
  return n;
}

// "./media/images/a b.png" -> "<base>media/images/a%20b.png" ; chemins absolus ou « ~/ » : non servis
function mediaUrl(base, p) {
  if (!p) return "";
  p = p.trim().replace(/\\/g, "/");
  if (p.startsWith("./")) p = p.slice(2);
  else if (p.startsWith("/") || p.startsWith("~") || /^[a-z]+:/i.test(p)) return "";
  if (p.split("/").includes("..")) return "";
  return base + p.split("/").map(encodeURIComponent).join("/");
}

function parseGamelist(xmlText, sysId, base) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  if (doc.querySelector("parsererror")) throw new Error("XML invalide");
  const out = [];
  for (const node of doc.querySelectorAll("gameList > game, gamelist > game")) {
    const t = tag => { for (const c of node.children) if (c.tagName.toLowerCase() === tag) return c.textContent.trim(); return ""; };
    if (t("hidden").toLowerCase() === "true") continue;
    const path = t("path");
    const file = path.split("/").pop();
    const name = t("name") || file.replace(/\.[^.]+$/, "") || "(sans nom)";
    let r = parseFloat(t("rating")); if (isNaN(r) || r <= 0) r = 0; else if (r > 1) r = Math.min(r / 10, 1);
    const media = ["box", "boxart", "image", "thumbnail", "fanart", "titleshot", "marquee", "wheel", "screenshot", "video", "manual"]
      .map(k => ({ tag: k, raw: t(k), url: mediaUrl(base, t(k)) })).filter(m => m.url);
    const pics = ["box", "boxart", "image", "thumbnail", "fanart", "titleshot", "marquee", "wheel", "screenshot"]
      .map(k => mediaUrl(base, t(k))).filter((u, i, a) => u && a.indexOf(u) === i);
    out.push({
      id: (sysId + "/" + path).normalize("NFC"), system: sysId, name, file,
      titleId: [t("titleid"), t("title_id"), t("id")].find(v => /^[a-f0-9]{16}$/i.test(v.trim())),
      desc: t("desc"), rating: r, date: t("releasedate"),
      developer: t("developer"), publisher: t("publisher"),
      genres: t("genre").split(",").map(s => s.trim()).filter(Boolean),
      players: t("players"), region: t("region"), lang: t("lang"),
      path, cover: mediaUrl(base, t("box")) || mediaUrl(base, t("boxart")) || mediaUrl(base, t("image")) || mediaUrl(base, t("thumbnail")) || pics[0] || "",
      pics, video: mediaUrl(base, t("video")), manual: mediaUrl(base, t("manual")),
      maps: [...node.querySelectorAll(":scope > maps > map")].map(m => ({ url: mediaUrl(base, m.getAttribute("path") || ""), raw: m.getAttribute("path") || "", title: m.getAttribute("title") || "" })).filter(m => m.url),
      media,
      hash: t("hash"), md5: t("md5"), favorite: t("favorite").toLowerCase() === "true"
    });
  }
  return out;
}

function unscrapedGame(sysId, rel) {
  const file = rel.split("/").pop();
  return { id: (sysId + "/" + rel).normalize("NFC"), system: sysId, name: file.replace(/\.[^.]+$/, "") || file, file, path: "./" + rel,
    desc: "", rating: 0, date: "", developer: "", publisher: "", genres: [], players: "", region: "", lang: "",
    cover: "", pics: [], media: [], video: "", manual: "", maps: [], hash: "", md5: "", favorite: false, unscraped: true };
}
// jeu de la Recalbox (mode Recalbox) : liste légère, fiche complète chargée à l'ouverture
const rmedia = (sys, path, kind) => "/gaming/api/remote/media?" + new URLSearchParams({ system: sys, path, kind });
function remoteGame(sys, x) {
  const file = x.rel.split("/").pop();
  return { id: ("rb:" + sys + "/" + x.rel).normalize("NFC"), system: sys, remote: true, rpath: x.path, name: x.name || file, file, path: x.rel,
    desc: "", rating: +x.rating || 0, date: "", developer: x.developer || "", publisher: x.publisher || "",
    genres: (x.genre || "").split(",").map(v => v.trim()).filter(Boolean),
    players: x.players > 1 ? "1-" + x.players : x.players === 1 ? "1" : "", region: "", lang: "",
    cover: rmedia(sys, x.path, "box"), coverAlt: rmedia(sys, x.path, "image"), pics: [], media: [], video: "", manual: "", maps: [],
    hash: "", md5: "", favorite: !!x.favorite, unscraped: false };
}
async function remoteDetail(g) {
  const d = await fetch("/gaming/api/remote/game?" + new URLSearchParams({ system: g.system, path: g.rpath })).then(r => r.json()).catch(() => ({ ok: false }));
  if (!d.ok) { g.detail = "error"; g.detailError = d.error || "Recalbox injoignable"; return; }
  const i = d.info || {};
  g.desc = i.synopsys || ""; g.developer = i.developer || g.developer; g.publisher = i.publisher || g.publisher;
  if (i.releaseDate > 0) { const t = new Date(i.releaseDate * 1000); g.date = t.getUTCFullYear() + String(t.getUTCMonth() + 1).padStart(2, "0") + String(t.getUTCDate()).padStart(2, "0") + "T000000"; }
  const pl = i.players || {}; if (pl.max) g.players = pl.min && pl.min !== pl.max ? pl.min + "-" + pl.max : String(pl.max);
  if (i.genres && i.genres.free) g.genres = i.genres.free.split(",").map(v => v.trim()).filter(Boolean);
  g.region = i.regions || ""; g.hash = i.crc32 && i.crc32 !== "00000000" ? i.crc32 : "";
  g.playCount = i.playCount || 0; g.lastPlayed = i.lastPlayed || 0;
  const am = i.availableMedia || {};
  g.pics = [am.hasBox ? rmedia(g.system, g.rpath, "box") : "", am.hasImage ? rmedia(g.system, g.rpath, "image") : ""].filter(Boolean);
  g.video = am.hasVideo ? rmedia(g.system, g.rpath, "video") : "";
  g.cover = g.pics[0] || ""; g.detail = true; prep(g);
}
async function launchRemote(g, out) {
  out.className = "emsg"; out.textContent = "Lancement demandé à la Recalbox…";
  const d = await fetch("/gaming/api/remote/launch", { method: "POST", headers: { "X-CSRF-Token": csrfToken, "Content-Type": "application/json" }, body: JSON.stringify({ system: g.system, path: g.rpath }) })
    .then(r => r.json()).catch(() => ({ ok: false, error: "Serveur injoignable." }));
  out.className = d.ok ? "emsg ok" : "emsg bad";
  out.textContent = d.ok ? "▶ Commande envoyée : le jeu démarre sur la Recalbox." : "✗ " + d.error;
  if (d.ok) setTimeout(pollPlaying, 2500);
}
// bandeau « en cours sur la Recalbox »
async function pollPlaying() {
  clearTimeout(state.playTimer);
  if (!state.remote) return;
  const d = await fetch("/gaming/api/remote/status").then(r => r.json()).catch(() => null);
  const box = $("#rbPlaying"), st = d && d.ok ? d.status : null;
  if (st && st.Action === "rungame" && st.Game) {
    box.hidden = false;
    box.replaceChildren(el("div", {}, "▶ En cours sur la Recalbox : ", el("strong", { text: st.Game }), " (" + (st.System || st.SystemId || "") + ")"));
  } else box.hidden = true;
  state.playTimer = setTimeout(pollPlaying, 5000);
}

// recherche insensible aux accents et à la casse : « pokemon » trouve « Pokémon »
const fold = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const fmtDate = d => /^\d{8}/.test(d) ? `${d.slice(6, 8)}/${d.slice(4, 6)}/${d.slice(0, 4)}` : "";
const stars = r => r ? "★".repeat(Math.round(r * 5)) + "☆".repeat(5 - Math.round(r * 5)) : "";
const sysName = id => state.names[id] || id;

// Source de consultation propre à cet onglet, indépendante des réglages partagés.
const sourcePicker = $("#library-source");
const sourceParam = new URLSearchParams(location.search).get("source");
sourcePicker.value = Array.from(sourcePicker.options).some(o => o.value === sourceParam) ? sourceParam : "local";
const sourceQuery = "?source=" + encodeURIComponent(sourcePicker.value);
sourcePicker.onchange = () => {
  location.assign("/gaming?source=" + encodeURIComponent(sourcePicker.value));
};

async function checkSaves() {
  const hint = $("#saveHint");
  hint.textContent = "Vérification des dossiers…";
  const result = await fetch("/gaming/api/saves" + sourceQuery + "&mode=presence", {cache:"no-store"})
    .then(r => r.ok ? r.json() : null).catch(() => null);
  const saved = new Set(result?.ids || []);
  const paths = new Map(Object.entries(result?.paths || {}).map(([path,id]) => [path.normalize("NFC"),id]));
  let unknown = 0;
  for (const game of state.games) {
    const key = (game.system + "/" + game.path.replace(/^\.\//, "")).normalize("NFC");
    const tokens = [...new Set(game.path.toUpperCase().match(/(?<![A-F0-9])(?:01|04)[A-F0-9]{14}(?![A-F0-9])/g) || [])];
    const id = game.titleId?.trim().toUpperCase() || paths.get(key) || (tokens.length === 1 ? tokens[0] : null);
    game.saveTitleId = id || "";
    game.saveStatus = !id ? "unknown" : saved.has(id) ? "yes" : result?.complete ? "no" : "unknown";
    if (game.saveStatus === "unknown") unknown++;
  }
  hint.textContent = !result?.complete ? "Dossiers absents ou lecture incomplète. Les absences restent à vérifier."
    : unknown ? unknown + " entrée(s) sans Title ID fiable." : "";
}

async function load() {
  const errs = [];
  try {
    const s = await fetch("/gaming/api/systems" + sourceQuery).then(r => r.json());
    for (const x of s.systems) for (const k of [x.id, x.folder, ...x.aliases]) if (!state.names[k]) state.names[k] = x.name;
  } catch (e) { /* noms facultatifs */ }
  let lib;
  try { state.settings = await fetch("/gaming/api/settings" + sourceQuery).then(r => r.json()); } catch (e) { state.settings = {}; }

  try {
    lib = await fetch("/gaming/api/library" + sourceQuery).then(r => r.json());
    if (lib.remote && lib.unreachable) return remoteUnreachable(lib);
    if (!lib.ok) throw new Error(lib.error);
  } catch (e) {
    const box = el("div", { class: "empty" }, el("p", {text: e.message || "Bibliothèque indisponible."}));
    if (appRoot.dataset.configurable === "1") box.append(el("a", {class: "btn primary", href: "/admin/gaming#source-roms", text: "Configurer la source des ROMs"}));
    $("#grid").replaceChildren(box);
    return;
  }
  state.remote = !!lib.remote;
  state.scrapSystems = state.remote ? [] : [...new Set(lib.systems.map(system => system.id || system.folder).filter(Boolean))];
  state.bases = Object.fromEntries(lib.systems.map(s => [s.id, s.base]));
  state.edit = !!(state.settings && state.settings.edit && appRoot.dataset.configurable === "1");
  const showUnscraped = store.get("showUnscraped", true);
  if (state.remote) {                                 // mode Recalbox : uniquement la collection distante
    for (const s of lib.systems) { state.names[s.id] = s.name; state.games.push(...s.games.map(x => remoteGame(s.id, x))); }
    initShareBanner(lib);
    pollPlaying();
  }
  await Promise.all(lib.systems.filter(() => !state.remote).map(async s => {
    if (s.scraped === false) {                      // pas de gamelist.xml : titre tiré du nom de fichier
      if (showUnscraped) state.games.push(...s.files.map(f => unscrapedGame(s.id, f)));
      return;
    }
    try {
      const r = await fetch(s.base + "gamelist.xml");
      if (!r.ok) throw new Error("HTTP " + r.status);
      state.games.push(...parseGamelist(await r.text(), s.id, s.base));
    } catch (e) { errs.push(`${s.id} : ${e.message}`); }
  }));
  $("#errs").textContent = errs.length ? "Systèmes ignorés → " + errs.join(" · ") : "";
  for (const g of state.games) { prep(g); if (g.favorite) favs.add(g.id); }
  await checkSaves();
  fillFilters();
  syncUI();
  state.ready = true;
  startCouchIfAsked();
  applyView();
  if (prefs.view === "couch") { appRoot.classList.add("nav-active"); focusCard(); }
  openFromHash();
  initEdit();
}

// mode de démarrage « plein écran » : vue canapé à la première ouverture de la session
function startCouchIfAsked() {
  let first = false;
  try { first = !sessionStorage.getItem("ludoStarted"); sessionStorage.setItem("ludoStarted", "1"); } catch (e) {}
  if ((appRoot.dataset.tvMode === "1" || (first && state.settings && state.settings.start_mode === "couch")) && prefs.view !== "couch") {
    prefs.lastView = prefs.view; prefs.view = "couch"; savePrefs();
  }
}

function initShareBanner(lib) {
  const sh = lib.share || {}, box = $("#rbShare");
  if (sh.ok) { box.hidden = true; return; }
  box.hidden = false;
  box.replaceChildren(
    el("div", {}, el("strong", { text: sh.path ? "Partage Recalbox inaccessible (" + sh.reason + "). " : "Consultation en lecture seule. " }),
      "Les jeux sont lus par l'API de la Recalbox. Pour scrapper et modifier les fiches, renseignez le partage réseau ",
      el("code", { text: "\\\\RECALBOX\\share" }), " dans les paramètres."),
    el("a", { class: "btn primary", href: "/admin/gaming#recalbox", text: "Paramètres › Recalbox" }));
}

function remoteUnreachable(lib) {
  state.remote = true;
  $("#count").textContent = "";
  const content = [
    el("p", {}, el("strong", { text: "📡 Recalbox injoignable. " }), lib.error || ""),
    el("p", { text: "Vérifiez qu'elle est allumée, sur le même réseau, et que son adresse est correcte dans Paramètres › Recalbox." }),
    el("button", { class: "btn primary", type: "button", text: "Réessayer", onclick: () => location.reload() }), " "
  ];
  if (appRoot.dataset.configurable === "1") content.push(el("a", { class: "btn", href: "/admin/gaming#recalbox", text: "Paramètres" }));
  $("#grid").replaceChildren(el("div", { class: "empty" }, ...content));
}

// champs calculés une fois : année, fourchette de joueurs
function prep(g) {
  g.year = /^\d{4}/.test(g.date) ? parseInt(g.date.slice(0, 4), 10) : 0;
  const n = (g.players.match(/\d+/g) || []).map(Number);
  g.pl = n.length ? [Math.min(...n), Math.max(...n)] : null;
}

function fillSelect(sel, values, label) {
  sel.length = 1;                                    // garde l'entrée « Tous » ; permet de recharger les listes
  for (const v of values) sel.append(el("option", { value: v, text: label ? label(v) : v }));
}
function fillFilters() {
  const systems = [...new Set(state.games.map(g => g.system))].sort((a, b) => sysName(a).localeCompare(sysName(b), "fr"));
  fillSelect($("#sys"), systems, sysName);
  fillSelect($("#genre"), [...new Set(state.games.flatMap(g => g.genres))].sort((a, b) => a.localeCompare(b, "fr")));
  fillSelect($("#pub"), [...new Set(state.games.map(g => g.publisher).filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr")));
  state.systems = systems;
}
// applique les préférences mémorisées à l'interface (valeurs absentes de la bibliothèque : ignorées)
function syncUI() {
  const pick = (id, key) => { const e = $(id); e.value = prefs[key]; if (e.value !== String(prefs[key])) { e.value = ""; prefs[key] = ""; } };
  pick("#saveFilter", "saveFilter");
  pick("#sys", "sys"); pick("#genre", "genre"); pick("#pub", "publisher"); pick("#players", "players");
  $("#minRating").value = prefs.minRating; if (!$("#minRating").value) { $("#minRating").value = "0"; prefs.minRating = "0"; }
  $("#sort").value = prefs.sort; if (!$("#sort").value) { $("#sort").value = "name"; prefs.sort = "name"; }
  $("#size").value = prefs.size; if (!$("#size").value) { $("#size").value = "m"; prefs.size = "m"; }
  $("#yMin").value = prefs.yearMin; $("#yMax").value = prefs.yearMax;
  $("#noCover").checked = !!prefs.noCover;
  $("#favOnly").setAttribute("aria-pressed", prefs.favOnly ? "true" : "false");
  $("#filters").hidden = !prefs.panel; $("#filtBtn").setAttribute("aria-pressed", prefs.panel ? "true" : "false");
}
function readUI() {
  prefs.saveFilter = $("#saveFilter").value;
  prefs.sys = $("#sys").value; prefs.genre = $("#genre").value; prefs.publisher = $("#pub").value; prefs.players = $("#players").value;
  prefs.minRating = $("#minRating").value; prefs.sort = $("#sort").value; prefs.size = $("#size").value;
  prefs.yearMin = $("#yMin").value.trim(); prefs.yearMax = $("#yMax").value.trim(); prefs.noCover = $("#noCover").checked;
  prefs.favOnly = $("#favOnly").getAttribute("aria-pressed") === "true";
}
const activeFilters = () => [prefs.saveFilter, prefs.sys, prefs.genre, prefs.publisher, prefs.players, prefs.yearMin, prefs.yearMax,
  prefs.minRating !== "0" ? "x" : "", prefs.noCover ? "x" : "", prefs.favOnly ? "x" : ""].filter(Boolean).length;

const cmpText = (a, b) => (a || "").localeCompare(b || "", "fr");
const emptyLast = (a, b, f) => (a ? 0 : 1) - (b ? 0 : 1) || f();
const byName = (a, b) => cmpText(a.name, b.name);
const SORTS = {
  name: byName,
  "name-desc": (a, b) => byName(b, a),
  rating: (a, b) => b.rating - a.rating || byName(a, b),
  "year-desc": (a, b) => emptyLast(a.year, b.year, () => b.year - a.year || byName(a, b)),
  "year-asc": (a, b) => emptyLast(a.year, b.year, () => a.year - b.year || byName(a, b)),
  system: (a, b) => cmpText(sysName(a.system), sysName(b.system)) || byName(a, b),
  publisher: (a, b) => emptyLast(a.publisher, b.publisher, () => cmpText(a.publisher, b.publisher) || byName(a, b)),
  genre: (a, b) => emptyLast(a.genres[0], b.genres[0], () => cmpText(a.genres[0], b.genres[0]) || byName(a, b)),
  players: (a, b) => emptyLast(a.pl, b.pl, () => (b.pl ? b.pl[1] : 0) - (a.pl ? a.pl[1] : 0) || byName(a, b))
};

function matches(g, q) {
  if (prefs.saveFilter && g.saveStatus !== prefs.saveFilter) return false;
  if (prefs.sys && g.system !== prefs.sys) return false;
  if (prefs.genre && !g.genres.includes(prefs.genre)) return false;
  if (prefs.publisher && g.publisher !== prefs.publisher) return false;
  if (prefs.favOnly && !favs.has(g.id)) return false;
  if (prefs.noCover && g.cover) return false;
  if (prefs.minRating !== "0" && Math.round(g.rating * 5) < parseInt(prefs.minRating, 10)) return false;
  if (prefs.players) {
    const n = parseInt(prefs.players, 10);
    if (!g.pl || (n >= 4 ? g.pl[1] < 4 : !(g.pl[0] <= n && n <= g.pl[1]))) return false;
  }
  const y0 = parseInt(prefs.yearMin, 10), y1 = parseInt(prefs.yearMax, 10);
  if ((y0 || y1) && !g.year) return false;
  if (y0 && g.year < y0) return false;
  if (y1 && g.year > y1) return false;
  return !q || fold(g.name + " " + g.file + " " + g.developer + " " + g.publisher + " " + sysName(g.system)).includes(q);
}

function buildCard(g) {
  const img = g.cover ? el("img", { src: g.cover, alt: "", loading: "lazy" }) : null;
  const cover = el("div", { class: "cover" }, img || "🎮");
  if (img) img.onerror = () => {                       // mode Recalbox : boîte absente -> image -> manette
    if (g.coverAlt && img.getAttribute("src") !== g.coverAlt) img.src = g.coverAlt;
    else { img.remove(); cover.textContent = "🎮"; }
  };
  const name = el("div", { class: "name" }, favs.has(g.id) ? el("span", { class: "fav", text: "★ " }) : null, g.name);
  let info;
  if (prefs.view === "list") {
    info = el("div", { class: "info" }, name,
      el("div", { class: "c", text: sysName(g.system) + (g.unscraped ? " · sans fiche" : "") }),
      el("div", { class: "c x", text: [g.year || "", g.genres.slice(0, 2).join(", ")].filter(Boolean).join(" · ") }),
      el("div", { class: "c x", text: [g.rating ? stars(g.rating) : "", g.players ? g.players + " j." : ""].filter(Boolean).join("  ") }));
  } else {
    info = el("div", { class: "info" }, name,
      el("div", { class: "sub", text: sysName(g.system) + (g.unscraped ? " · sans fiche" : "") }),
      g.rating ? el("div", { class: "stars", text: stars(g.rating) }) : null);
  }
  return el("button", { class: "card", type: "button", "data-id": g.id, onclick: () => openGame(g) }, cover, info);
}

function render() {
  const q = fold($("#q").value.trim());
  const list = state.games.filter(g => matches(g, q)).sort(SORTS[prefs.sort] || SORTS.name);
  state.filtered = list;
  const n = activeFilters();
  $("#filtBtn").textContent = "Filtres" + (n ? " (" + n + ")" : "");
  $("#count").textContent = state.games.length ? `${list.length} jeu${list.length > 1 ? "x" : ""} sur ${state.games.length}` : "";
  $("#cbSys").textContent = prefs.sys ? sysName(prefs.sys) : "Tous les systèmes";
  $("#cbCount").textContent = `${list.length} jeu${list.length > 1 ? "x" : ""}`;
  const grid = $("#grid");
  grid.replaceChildren();
  if (!state.games.length) {
    grid.append(el("div", { class: "empty" }, "Aucun jeu trouvé. Vérifiez le chemin ROM local ou la bibliothèque de la Recalbox dans les réglages Gaming."));
    return;
  }
  if (!list.length) {
    grid.append(el("div", { class: "empty" }, "Aucun jeu ne correspond à ces filtres. ", el("button", { class: "btn", type: "button", text: "Réinitialiser les filtres", onclick: resetFilters })));
    return;
  }
  for (const g of list) grid.append(buildCard(g));
}
const cardOf = id => [...document.querySelectorAll(".card")].find(c => c.dataset.id === id);
function focusCard(id) {
  const c = (id && cardOf(id)) || document.querySelector(".card");
  if (c) { c.focus({ preventScroll: true }); c.scrollIntoView({ block: "nearest" }); }
}
function update() { readUI(); savePrefs(); render(); }
function resetFilters() {
  Object.assign(prefs, { sys: "", genre: "", publisher: "", players: "", yearMin: "", yearMax: "", minRating: "0", saveFilter: "", noCover: false, favOnly: false });
  syncUI(); savePrefs(); render();
}

// ---------- vues : grille, liste dense, plein écran canapé ----------
function applyView() {
  const v = prefs.view, couch = v === "couch";
  appRoot.classList.toggle("couch", couch);
  $("#grid").className = "grid" + (v === "list" ? " list" : v === "grid" ? " " + prefs.size : "");
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", b.dataset.view === v ? "true" : "false");
  $("#size").hidden = v !== "grid";
  if (!couch && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  if (state.ready) render();
}
function setView(v) {
  if (v === "couch") {
    if (prefs.view !== "couch") prefs.lastView = prefs.view;
    try { if (appRoot.requestFullscreen) appRoot.requestFullscreen().catch(() => {}); } catch (e) {}
  }
  if (v !== "couch" && appRoot.dataset.tvMode === "1") {
    appRoot.dataset.tvMode = "0";
    if (openedOnTv) location.replace("/gaming" + location.search + location.hash);
    else history.replaceState(null, "", "/gaming" + location.search + location.hash);
  }
  prefs.view = v; savePrefs(); applyView();
  if (v === "couch") { appRoot.classList.add("nav-active"); focusCard(); }
}
const leaveCouch = () => setView(prefs.lastView && prefs.lastView !== "couch" ? prefs.lastView : "grid");

function stepSystem(d) {
  const all = ["", ...(state.systems || [])];
  const i = all.indexOf(prefs.sys);
  prefs.sys = all[(i + d + all.length) % all.length];
  $("#sys").value = prefs.sys; savePrefs(); render(); focusCard();
}
function stepGame(d) {
  const n = state.filtered.length, i = state.filtered.findIndex(g => g.id === state.currentId);
  if (i < 0 || n < 2) return;
  openGame(state.filtered[(i + d + n) % n]);
}
function toggleFavFocused() {
  const id = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.id;
  if (!id) return;
  const g = state.games.find(x => x.id === id);
  if (!g) return;
  setFavorite(g, !favs.has(id)).then(() => { render(); focusCard(id); });
}
// crochets utilisés par nav.js (manette) : B = quitter le canapé ; LB/RB = système ou jeu ; Y = favori
window.NavHooks = {
  back() { if (prefs.view === "couch" && !document.querySelector("dialog[open]")) { leaveCouch(); return true; } return false; },
  button(i) {
    if (prefs.view !== "couch") return;
    const dlg = document.querySelector("dialog[open]");
    if (i === 4 || i === 5) { if (dlg) { if (dlg.id === "dlg") stepGame(i === 5 ? 1 : -1); } else stepSystem(i === 5 ? 1 : -1); }
    else if (i === 3 && !dlg) toggleFavFocused();
    else if (i === 2 && dlg && dlg.id === "dlg" && state.remote) {          // X : jouer sur la Recalbox
      const g = state.games.find(x => x.id === state.currentId); const out = dlg.querySelector(".emsg");
      if (g && out) launchRemote(g, out);
    }
  }
};

// ---------- statistiques ----------
function openStats() {
  const dlg = $("#statdlg"), G = state.games, n = G.length;
  const scraped = g => !g.unscraped && (g.cover || g.desc);
  const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
  const cnt = f => G.filter(f).length;
  const kpi = (v, l) => el("div", { class: "kpi" }, el("b", { text: v }), el("span", { text: l }));
  const noCover = cnt(g => !g.cover);
  const rows = [...new Set(G.map(g => g.system))].map(id => {
    const gs = G.filter(g => g.system === id);
    return { id, n: gs.length, sc: gs.filter(scraped).length, nc: gs.filter(g => !g.cover).length };
  }).sort((a, b) => b.n - a.n);
  const tbl = el("table", { class: "st" }, el("tr", {}, ...["Système", "Jeux", "Scrappés", "", "Sans jaquette"].map(h => el("th", { text: h }))));
  for (const r of rows) {
    const go = el("button", { type: "button", text: sysName(r.id), onclick: () => { dlg.close(); prefs.sys = r.id; syncUI(); savePrefs(); render(); } });
    tbl.append(el("tr", {}, el("td", {}, go), el("td", { class: "n", text: r.n }), el("td", { class: "n", text: pct(r.sc, r.n) + " %" }),
      el("td", {}, el("div", { class: "pbar" }, el("i", { style: "width:" + pct(r.sc, r.n) + "%" }))), el("td", { class: "n", text: r.nc })));
  }
  const showNc = el("button", { class: "btn", type: "button", text: "Voir les jeux sans jaquette", onclick: () => { dlg.close(); resetFilters(); prefs.noCover = true; syncUI(); savePrefs(); render(); } });
  dlg.replaceChildren(
    el("div", { class: "dhead" }, el("h2", { text: "📊 Statistiques" }), el("button", { class: "btn", type: "button", text: "✕", "aria-label": "Fermer", onclick: () => dlg.close() })),
    el("div", { class: "dbody" },
      !n ? el("p", { class: "sub", text: "Aucun jeu dans la bibliothèque." }) : el("div", {},
        state.remote ? el("div", { class: "kpis" }, kpi(n, "jeux"), kpi(rows.length, "systèmes"), kpi(cnt(g => favs.has(g.id)), "favoris"))
        : el("div", { class: "kpis" }, kpi(n, "jeux"), kpi(rows.length, "systèmes"), kpi(pct(cnt(scraped), n) + " %", "jeux scrappés (jaquette ou description)"),
          kpi(noCover, "jeux sans jaquette"), kpi(cnt(g => g.desc), "avec description"), kpi(cnt(g => g.video), "avec vidéo"), kpi(favs.size, "favoris")),
        state.remote ? el("p", { class: "sub", text: "Mode Recalbox : la présence des jaquettes et descriptions n'est connue qu'à l'ouverture de chaque fiche." }) : null,
        noCover && !state.remote ? el("p", {}, showNc) : null,
        el("h3", { text: "Par système" }), tbl)));
  dlg.showModal();
}
$("#statdlg").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });

// ---------- mode édition (Paramètres › Mode édition) ----------
const api = (url, body) => fetch(url, { method: "POST", headers: { "X-CSRF-Token": csrfToken, "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then(r => r.json()).catch(() => ({ ok: false, error: "Serveur injoignable." }));
const isoDate = d => /^\d{8}/.test(d) ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : "";

async function initEdit() {
  const chip = $("#editChip");
  const box = $("#staleBox");
  if (!chip) return;
  const scrapChip = $("#scrapChip");
  const syncChip = () => {
    chip.hidden = false;
    chip.textContent = state.edit ? "✏️ Désactiver le mode édition" : "✏️ Activer le mode édition";
    chip.setAttribute("aria-pressed", state.edit ? "true" : "false");
    chip.disabled = state.remote || !state.settings?.can_write;
    chip.title = chip.disabled ? "Sélectionnez une source locale accessible en écriture pour modifier les fiches." : "";
    if (scrapChip) {
      scrapChip.hidden = !state.edit;
      scrapChip.disabled = !state.scrapSystems.length;
      scrapChip.title = state.scrapSystems.length ? "Scraper les systèmes des sources ROM configurées." : "Aucun système ROM disponible dans la bibliothèque locale.";
    }
  };
  syncChip();
  if (scrapChip) scrapChip.onclick = launchScrape;
  chip.onclick = async event => {
    event.preventDefault();
    chip.disabled = true;
    const next = !state.edit;
    const result = await api("/gaming/api/edit/toggle", { edit: next });
    if (!result.ok) {
      alert(result.error || "Impossible de modifier le mode édition.");
      syncChip();
      return;
    }
    state.edit = result.edit;
    state.settings.edit = result.edit;
    syncChip();
    if (!state.edit) box.hidden = true;
    else await refreshEditStatus();
    const current = state.currentId && state.games.find(g => g.id === state.currentId);
    if (current && $("#dlg").open) openGame(current, true);
  };
  if (!state.edit) { box.hidden = true; return; }
  await refreshEditStatus();
}

async function launchScrape() {
  const statusBox = $("#scrapLaunchStatus");
  if (!state.edit || state.remote || !state.scrapSystems.length) return;
  const options = await fetch("/gaming/api/scrap/options", { cache: "no-store" }).then(r => r.json()).catch(() => null);
  if (!options?.ok || !options.deps) {
    alert(options?.error || "Le scraper Python n’est pas disponible dans Portal.");
    return;
  }
  if (options.running) {
    alert("Un scraping est déjà en cours. Consultez son avancement dans les paramètres Gaming.");
    return;
  }
  if (!confirm(`Lancer le scraping sur les ${state.scrapSystems.length} système(s) détecté(s) dans toutes les sources ROM configurées ?`)) return;
  const button = $("#scrapChip");
  button.disabled = true;
  try {
    const result = await api("/gaming/api/scrap/start", {
      systems: state.scrapSystems,
      translator: options.translator || "auto",
      hash_max_mb: 512,
      keep_existing: false,
      new_only: false,
      refresh: false,
    });
    if (!result.ok) throw new Error(result.error || "Le scraping n’a pas pu démarrer.");
    statusBox.hidden = false;
    const message = el("span", { text: `Scraping lancé : ${result.total_systems} système(s) sur ${result.target}.` });
    const stop = el("button", { class: "btn", type: "button", text: "Arrêter le scrap" });
    stop.onclick = async () => {
      stop.disabled = true;
      const stopped = await api("/gaming/api/scrap/stop", {});
      if (!stopped.ok) { stop.disabled = false; alert(stopped.error || "Impossible d’arrêter le scraping."); }
    };
    statusBox.replaceChildren(message, stop);
    let since = 0;
    const poll = async () => {
      const current = await fetch("/gaming/api/scrap/status?since=" + since, { cache: "no-store" }).then(r => r.json()).catch(() => null);
      if (!current?.ok) return;
      since = current.next || since;
      if (current.running) {
        const progress = current.progress || {};
        message.textContent = progress.system
          ? `Scraping en cours : ${progress.system} (${progress.i || 0}/${progress.n || 0}) · ${progress.systems_done || 0}/${progress.systems_total || result.total_systems} système(s) terminés.`
          : `Scraping en cours : ${progress.systems_done || 0}/${progress.systems_total || result.total_systems} système(s) terminés.`;
        window.setTimeout(poll, 1800);
      } else {
        message.textContent = current.stopped ? "Scraping arrêté." : current.exit_code === 0 ? "Scraping terminé." : "Scraping terminé avec une erreur ; consultez le journal dans les paramètres.";
        stop.hidden = true;
        button.disabled = false;
      }
    };
    window.setTimeout(poll, 800);
  } catch (error) {
    alert(error.message);
    button.disabled = false;
  }
}

async function refreshEditStatus() {
  let st; try { st = await fetch("/gaming/api/edit/status").then(r => r.json()); } catch (e) { return; }
  const box = $("#staleBox");
  if (!st.stale || !st.stale.length) { box.hidden = true; return; }
  box.hidden = false;
  box.replaceChildren(
    el("div", {}, el("strong", { text: "Le gamelist.xml a été modifié par un autre outil : " }), st.stale.map(sysName).join(", "),
      ". Vos corrections ne sont plus dans ce fichier."),
    el("button", { class: "btn primary", type: "button", text: "Réappliquer mes corrections", onclick: async e => {
      e.currentTarget.disabled = true;
      for (const sid of st.stale) { const d = await api("/gaming/api/edit/reapply", { system: sid }); if (!d.ok) { alert(d.error || "Échec"); e.currentTarget.disabled = false; return; } }
      location.reload();
    } }));
}

// applique les valeurs enregistrées par le serveur à l'objet jeu affiché
function applySaved(g, saved) {
  for (const [k, v] of Object.entries(saved)) {
    if (k === "releasedate") g.date = v;
    else if (k === "genre") g.genres = v.split(",").map(x => x.trim()).filter(Boolean);
    else if (k === "rating") g.rating = parseFloat(v) || 0;
    else if (k === "favorite") { g.favorite = v === "true"; g.favorite ? favs.add(g.id) : favs.delete(g.id); store.set("favs", [...favs]); }
    else if (k === "name") g.name = v || g.file;
    else if (k in g) g[k] = v;
  }
  prep(g);
}
const fileOf = g => g.path || "./" + g.file;
const relOf = p => p.trim().replace(/\\/g, "/").replace(/^(\.\/)+/, "").normalize("NFC");
const findGame = (sid, path) => state.games.find(x => x.system === sid && x.path && relOf(x.path) === relOf(path));

// favori : navigateur seulement, ou aussi gamelist.xml (<favorite>true</favorite>) en mode édition
async function setFavorite(g, on) {
  on ? favs.add(g.id) : favs.delete(g.id);
  store.set("favs", [...favs]);
  if (!state.edit) return true;
  const d = await api("/gaming/api/edit/save", { system: g.system, file: fileOf(g), fields: { favorite: on } });
  if (!d.ok) {
    on ? favs.delete(g.id) : favs.add(g.id); store.set("favs", [...favs]);
    alert("Favori non enregistré dans le gamelist.xml : " + (d.error || "erreur"));
    return false;
  }
  state.manual && delete state.manual[g.system];
  return true;
}

async function manualOf(g) {
  state.manual = state.manual || {};
  if (!state.manual[g.system]) {
    const d = await fetch("/gaming/api/edit/manual?system=" + encodeURIComponent(g.system)).then(r => r.json()).catch(() => ({}));
    state.manual[g.system] = d.ok ? d.games : {};
  }
  return state.manual[g.system][fileOf(g).replace(/^\.\//, "").normalize("NFC")] || [];
}

const EDIT_FIELDS = [
  ["name", "Titre", "text"], ["desc", "Description", "area"], ["releasedate", "Date de sortie (AAAA, AAAA-MM ou AAAA-MM-JJ)", "date"],
  ["developer", "Développeur", "text"], ["publisher", "Éditeur", "text"], ["genre", "Genres (séparés par des virgules)", "text"],
  ["players", "Joueurs (ex. 1-2)", "text"], ["region", "Région", "text"], ["lang", "Langues", "text"],
  ["rating", "Note (0 à 10, par 0,5)", "rating"], ["favorite", "Favori", "check"]];

async function editGame(g) {
  const dlg = $("#dlg"), locked = await manualOf(g);
  const cur = { name: g.unscraped ? g.name : g.name, desc: g.desc, releasedate: isoDate(g.date), developer: g.developer, publisher: g.publisher,
    genre: g.genres.join(", "), players: g.players, region: g.region, lang: g.lang, rating: g.rating ? String(Math.round(g.rating * 20) / 2) : "",
    favorite: favs.has(g.id) };
  const inputs = {}, form = el("div", { class: "eform" });
  for (const [k, label, kind] of EDIT_FIELDS) {
    let inp;
    if (kind === "area") inp = el("textarea", { id: "ef-" + k });
    else if (kind === "check") inp = el("input", { type: "checkbox", id: "ef-" + k });
    else if (kind === "rating") inp = el("input", { type: "number", id: "ef-" + k, min: 0, max: 10, step: 0.5 });
    else inp = el("input", { type: "text", id: "ef-" + k, autocomplete: "off" });
    if (kind === "check") inp.checked = !!cur[k]; else inp.value = cur[k] || "";
    inputs[k] = inp;
    const lab = el("label", { for: "ef-" + k, text: label });
    const cell = el("div", {}, inp);
    if (locked.includes(k)) cell.append(el("span", { class: "lock", text: " ✎ corrigé à la main (conservé lors d'un re-scrap)" }));
    form.append(lab, cell);
  }
  for (const [k, v] of [["Système", sysName(g.system)], ["Fichier", g.file], ["CRC32", g.hash], ["MD5", g.md5]].filter(r => r[1]))
    form.append(el("label", { text: k + " (lecture seule)" }), el("div", { class: "ro", text: v }));
  const msg = el("div", { class: "emsg", role: "status" });
  const save = el("button", { class: "btn primary", type: "button", text: "Enregistrer" });
  const cancel = el("button", { class: "btn", type: "button", text: "Annuler", onclick: () => openGame(g) });
  save.onclick = async () => {
    const fields = {};
    for (const [k, , kind] of EDIT_FIELDS) {
      const v = kind === "check" ? inputs[k].checked : inputs[k].value.trim();
      if (kind === "check") { if (v !== !!cur[k]) fields[k] = v; }
      else if (kind === "rating") { if (v !== cur[k]) fields[k] = v === "" ? "" : String(parseFloat(v) / 10); }
      else if (v !== (cur[k] || "")) fields[k] = v;
    }
    if (!Object.keys(fields).length) { msg.className = "emsg"; msg.textContent = "Aucun changement."; return; }
    save.disabled = true; msg.className = "emsg"; msg.textContent = "Enregistrement…";
    const d = await api("/gaming/api/edit/save", { system: g.system, file: fileOf(g), fields });
    if (!d.ok) { save.disabled = false; msg.className = "emsg bad"; msg.textContent = "✗ " + (d.error || "Échec"); return; }
    if (g.unscraped) {                                   // une entrée vient d'être créée dans le gamelist.xml : on recharge le système
      try { await reloadSystem(g.system); } catch (e) { /* affichage au prochain chargement */ }
      return openGame(findGame(g.system, fileOf(g)) || g);
    }
    applySaved(g, d.saved);
    delete state.manual[g.system];
    render();
    openGame(g);
  };
  dlg.replaceChildren(
    el("div", { class: "dhead" }, el("h2", { text: "✏️ " + g.name }), el("div", {}, el("button", { class: "btn", type: "button", text: "✕", "aria-label": "Fermer", onclick: () => dlg.close() }))),
    el("div", { class: "dbody" }, form, msg, el("div", { class: "actions" }, save, cancel),
      el("p", { class: "sub", text: "Les champs modifiés sont écrits dans le gamelist.xml (sauvegarde .bak) et conservés lors d'un nouveau scrap." })));
  const first = dlg.querySelector("input,textarea"); if (first) first.focus({ preventScroll: true });
}


// recharge un système depuis son gamelist.xml (après une modification ou un re-scrap)
async function reloadSystem(sid) {
  const base = state.bases && state.bases[sid];
  if (!base) return;
  const r = await fetch(base + "gamelist.xml", { cache: "no-store" });
  if (!r.ok) throw new Error("HTTP " + r.status);
  const fresh = parseGamelist(await r.text(), sid, base);
  for (const g of fresh) { prep(g); if (g.favorite) favs.add(g.id); }
  state.games = state.games.filter(g => g.system !== sid).concat(fresh);
  delete (state.manual || {})[sid];
  await checkSaves();
  fillFilters(); syncUI(); render();
}

// ---------- re-scrap d'un seul jeu ----------
async function rescrapeGame(g) {
  const dlg = $("#dlg");
  let opt = null; try { opt = await fetch("/gaming/api/scrap/options").then(r => r.json()); } catch (e) {}
  const cfg = (opt && opt.config) || {};
  const manual = await manualOf(g);
  const msg = el("div", { class: "emsg", role: "status" }), log = el("div", { class: "scrap-progress-log", "aria-hidden": "true" }), bar = el("progress", { max: 100, value: 0, style: "width:100%", hidden: "" });
  const overwrite = el("input", { type: "checkbox", id: "rs-over" });
  const ssId = el("input", { type: "text", inputmode: "numeric", id: "rs-ss", placeholder: "facultatif", maxlength: 10 });
  const igId = el("input", { type: "text", inputmode: "numeric", id: "rs-ig", placeholder: "facultatif", maxlength: 10 });
  const tr = el("select", { id: "rs-tr" });
  for (const m of ["auto", "deepl", "argos", "aucune"]) tr.append(el("option", { value: m, text: ({auto:"Automatique (Argos)", argos:"Argos uniquement", deepl:"DeepL uniquement", aucune:"Aucune"})[m] }));
  tr.value = cfg.translator || "auto";
  const go = el("button", { class: "btn primary", type: "button", text: "🔄 Lancer le re-scrap" });
  const back = el("button", { class: "btn", type: "button", text: "Annuler", onclick: () => openGame(g) });
  const warns = [];
  if (opt && !opt.deps) warns.push("Le module Python « requests » est absent : le scraper ne peut pas démarrer (voir la page Scrap).");
  if (cfg && !cfg.screenscraper && !cfg.igdb) warns.push("Aucune source n'est configurée (ScreenScraper, IGDB) : le re-scrap ne trouvera rien. Configurez-les dans Paramètres › Scrap.");
  if (opt && opt.running) warns.push("Un scrap est déjà en cours.");
  const form = el("div", { class: "eform" },
    el("label", { for: "rs-ss", text: "ID ScreenScraper" }), ssId,
    el("label", { for: "rs-ig", text: "ID IGDB" }), igId,
    el("label", { for: "rs-tr", text: "Traduction" }), tr,
    el("label", { for: "rs-over", text: "Corrections" }),
    el("div", {}, overwrite, " Écraser aussi mes corrections", manual.length ? el("div", { class: "sub", text: "Corrigés à la main : " + manual.join(", ") + ". Ils sont conservés sauf si vous cochez cette case." }) : null));
  dlg.replaceChildren(
    el("div", { class: "dhead" }, el("h2", { text: "🔄 Re-scrapper « " + g.name + " »" }), el("div", {}, el("button", { class: "btn", type: "button", text: "✕", "aria-label": "Fermer", onclick: () => dlg.close() }))),
    el("div", { class: "dbody" },
      el("p", { text: "Le scraper interroge à nouveau les sources pour ce seul jeu. Le gamelist.xml est sauvegardé (.bak) puis régénéré ; les autres jeux ne sont pas retraités. Cela consomme quelques appels de votre quota." }),
      ...warns.map(w => el("p", { class: "emsg bad", text: w })), form, bar, log, msg, el("div", { class: "actions" }, go, back)));
  go.disabled = !!(opt && (!opt.deps || opt.running));
  go.onclick = async () => {
    for (const v of [ssId, igId]) if (v.value.trim() && !/^\d{1,10}$/.test(v.value.trim())) { msg.className = "emsg bad"; msg.textContent = "Un identifiant est un nombre."; return; }
    go.disabled = true; back.disabled = true; bar.hidden = false; msg.className = "emsg"; msg.textContent = "Démarrage…";
    const d = await api("/gaming/api/edit/rescrape", { system: g.system, file: fileOf(g), translator: tr.value, overwrite_manual: overwrite.checked,
      screenscraper: ssId.value.trim(), igdb: igId.value.trim() });
    if (!d.ok) { msg.className = "emsg bad"; msg.textContent = "✗ " + (d.error || "Échec"); go.disabled = false; back.disabled = false; bar.hidden = true; return; }
    let next = 0;
    const lines = [];
    for (;;) {
      await new Promise(r => setTimeout(r, 700));
      let st; try { st = await fetch("/gaming/api/scrap/status?since=" + next).then(r => r.json()); } catch (e) { continue; }
      next = st.next;
      for (const l of st.lines) if (l.trim()) lines.push(l.trim());
      log.replaceChildren(...lines.slice(-6).map(t => el("div", { text: t })));
      bar.value = Math.round(st.progress.fraction * 100);
      if (!st.running) {
        if (st.exit_code !== 0) { msg.className = "emsg bad"; msg.textContent = "✗ Le re-scrap s'est terminé avec une erreur (code " + st.exit_code + ")."; back.disabled = false; return; }
        break;
      }
    }
    bar.value = 100;
    try {
      await reloadSystem(g.system);
      const fresh = state.games.find(x => x.id === g.id) || g;
      msg.className = "emsg ok"; msg.textContent = "✓ Re-scrap terminé.";
      back.textContent = "Voir la fiche"; back.disabled = false; back.onclick = () => openGame(fresh);
    } catch (e) { msg.className = "emsg bad"; msg.textContent = "Re-scrap terminé, mais le rechargement a échoué : " + e.message; back.disabled = false; }
  };
}

// ---------- médias : images, vidéo, manuel, cartes ----------
const KIND_LABEL = { box: "Jaquette (box)", boxart: "Boîte (boxart)", image: "Image", thumbnail: "Vignette", fanart: "Fanart", titleshot: "Écran titre",
  marquee: "Marquee", wheel: "Logo (wheel)", screenshot: "Capture d'écran", video: "Vidéo", manual: "Manuel (PDF)", map: "Carte" };
const IMG_X = ["png", "jpg", "jpeg", "gif", "webp"];
const KIND_RULES = (k) => k === "video" ? { ext: ["mp4", "webm", "m4v", "mkv", "avi"], mb: 1000 } : k === "manual" ? { ext: ["pdf"], mb: 200 } : { ext: IMG_X, mb: 30 };
const AS_COVER = ["image", "boxart", "thumbnail", "fanart", "titleshot", "marquee", "wheel", "screenshot"];

function checkFile(kind, file) {
  const r = KIND_RULES(kind), ext = (file.name.split(".").pop() || "").toLowerCase();
  if (!r.ext.includes(ext)) return "Format non accepté pour ce type (" + r.ext.join(", ") + ").";
  if (file.size > r.mb * 1048576) return "Fichier trop volumineux (" + r.mb + " Mo au maximum).";
  if (!file.size) return "Fichier vide.";
  return "";
}
function uploadFile(g, kind, file, title, onProgress) {
  return new Promise(resolve => {
    const q = new URLSearchParams({ system: g.system, file: fileOf(g), kind, name: file.name, title: title || "" });
    const x = new XMLHttpRequest();
    x.open("POST", "/gaming/api/edit/upload?" + q);
    x.setRequestHeader("X-CSRF-Token", csrfToken);
    x.upload.onprogress = e => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    x.onload = () => { try { resolve(JSON.parse(x.responseText)); } catch (e) { resolve({ ok: false, error: "Réponse illisible." }); } };
    x.onerror = () => resolve({ ok: false, error: "Envoi refusé ou interrompu (fichier trop gros ou serveur injoignable)." });
    x.send(file);
  });
}

async function mediaGame(g, note) {
  const dlg = $("#dlg");
  const msg = el("div", { class: "emsg" + (note ? " ok" : ""), role: "status", text: note || "" });
  const bar = el("progress", { max: 100, value: 0, style: "width:100%", hidden: "" });
  const busy = on => { for (const b of dlg.querySelectorAll("button,input,select")) b.disabled = on; };
  async function refresh(text) {
    try { await reloadSystem(g.system); } catch (e) { /* rechargement au prochain affichage */ }
    mediaGame(findGame(g.system, fileOf(g)) || g, text);
  }
  async function send(kind, file, title) {
    const bad = checkFile(kind, file);
    if (bad) { msg.className = "emsg bad"; msg.textContent = "✗ " + bad; return; }
    busy(true); bar.hidden = false; bar.value = 0; msg.className = "emsg"; msg.textContent = "Envoi de « " + file.name + " »…";
    const d = await uploadFile(g, kind, file, title, f => { bar.value = Math.round(f * 100); });
    if (!d.ok) { busy(false); bar.hidden = true; msg.className = "emsg bad"; msg.textContent = "✗ " + (d.error || "Échec"); return; }
    await refresh("✓ « " + file.name + " » enregistré.");
  }
  const picker = (accept, onFile) => {
    const i = el("input", { type: "file", accept, hidden: "" });
    i.onchange = () => { if (i.files[0]) onFile(i.files[0]); i.value = ""; };
    return i;
  };
  const acceptOf = k => KIND_RULES(k).ext.map(e => "." + e).join(",");
  const thumb = (m, isImg) => isImg ? el("img", { class: "mthumb", src: m.url, alt: "", loading: "lazy" }) : el("div", { class: "mthumb", text: m.tag === "video" ? "🎬" : "📄" });

  const rows = g.media.map(m => {
    const isImg = m.tag !== "video" && m.tag !== "manual";
    const file = picker(acceptOf(m.tag), f => send(m.tag, f));
    const acts = el("div", { class: "actions" },
      el("button", { class: "btn sm", type: "button", text: "Remplacer", onclick: () => file.click() }), file,
      AS_COVER.includes(m.tag) ? el("button", { class: "btn sm", type: "button", text: "Jaquette d'accueil", title: "Utiliser cette image comme jaquette (balise box)", onclick: async () => {
        busy(true); const d = await api("/gaming/api/edit/save", { system: g.system, file: fileOf(g), fields: { box: m.raw } });
        if (!d.ok) { busy(false); msg.className = "emsg bad"; msg.textContent = "✗ " + d.error; return; }
        await refresh("✓ Jaquette d'accueil mise à jour.");
      } }) : null,
      el("button", { class: "btn sm", type: "button", text: "Supprimer", onclick: async () => {
        if (!confirm("Retirer « " + KIND_LABEL[m.tag] + " » de la fiche ?")) return;
        const del = confirm("Supprimer aussi le fichier du disque ?\n\nOK = supprimer le fichier\nAnnuler = le garder (seule la référence est retirée)");
        busy(true); const d = await api("/gaming/api/edit/media-delete", { system: g.system, file: fileOf(g), kind: m.tag, path: m.raw, delete_file: del });
        if (!d.ok) { busy(false); msg.className = "emsg bad"; msg.textContent = "✗ " + d.error; return; }
        await refresh("✓ " + KIND_LABEL[m.tag] + " retiré" + (d.file_removed ? " (fichier supprimé)." : "."));
      } }));
    return el("div", { class: "mrow" }, thumb(m, isImg), el("div", { class: "meta" }, el("strong", { text: KIND_LABEL[m.tag] }), el("div", { class: "sub", text: m.raw })), acts);
  });

  const mapRows = g.maps.map(m => {
    const title = el("input", { type: "text", value: m.title, maxlength: 120, "aria-label": "Titre de la carte", placeholder: "Titre" });
    const saveT = el("button", { class: "btn sm", type: "button", text: "Enregistrer le titre", onclick: async () => {
      const maps = g.maps.map(x => ({ path: x.raw, title: x === m ? title.value.trim() : x.title }));
      busy(true); const d = await api("/gaming/api/edit/save", { system: g.system, file: fileOf(g), fields: { maps } });
      if (!d.ok) { busy(false); msg.className = "emsg bad"; msg.textContent = "✗ " + d.error; return; }
      await refresh("✓ Titre enregistré.");
    } });
    const del = el("button", { class: "btn sm", type: "button", text: "Supprimer", onclick: async () => {
      if (!confirm("Retirer cette carte de la fiche ?")) return;
      const rm = confirm("Supprimer aussi le fichier du disque ?\n\nOK = supprimer le fichier\nAnnuler = le garder");
      busy(true); const d = await api("/gaming/api/edit/media-delete", { system: g.system, file: fileOf(g), kind: "map", path: m.raw, delete_file: rm });
      if (!d.ok) { busy(false); msg.className = "emsg bad"; msg.textContent = "✗ " + d.error; return; }
      await refresh("✓ Carte retirée.");
    } });
    return el("div", { class: "mrow" }, el("img", { class: "mthumb", src: m.url, alt: "", loading: "lazy" }), el("div", { class: "meta" }, title, el("div", { class: "sub", text: m.raw })), el("div", { class: "actions" }, saveT, del));
  });

  // ajout d'un média
  const kindSel = el("select", { "aria-label": "Type de média" });
  for (const k of ["box", "boxart", "image", "thumbnail", "fanart", "titleshot", "marquee", "wheel", "screenshot", "video", "manual"]) kindSel.append(el("option", { value: k, text: KIND_LABEL[k] }));
  const addFile = el("input", { type: "file", "aria-label": "Fichier à envoyer" });
  const addBtn = el("button", { class: "btn primary sm", type: "button", text: "Envoyer", onclick: () => addFile.files[0] ? send(kindSel.value, addFile.files[0]) : (msg.className = "emsg bad", msg.textContent = "Choisissez un fichier.") });
  kindSel.onchange = () => { addFile.accept = acceptOf(kindSel.value); }; addFile.accept = acceptOf(kindSel.value);
  const mapTitle = el("input", { type: "text", maxlength: 120, placeholder: "Titre de la carte", "aria-label": "Titre de la nouvelle carte" });
  const mapFile = el("input", { type: "file", accept: acceptOf("map"), "aria-label": "Image de la carte" });
  const mapBtn = el("button", { class: "btn primary sm", type: "button", text: "Ajouter la carte", onclick: () => mapFile.files[0] ? send("map", mapFile.files[0], mapTitle.value.trim()) : (msg.className = "emsg bad", msg.textContent = "Choisissez une image.") });

  dlg.replaceChildren(
    el("div", { class: "dhead" }, el("h2", { text: "🖼️ Médias de « " + g.name + " »" }), el("div", {}, el("button", { class: "btn", type: "button", text: "✕", "aria-label": "Fermer", onclick: () => dlg.close() }))),
    el("div", { class: "dbody" },
      el("p", { class: "sub", text: "Un média remplacé ou ajouté est conservé lors d'un re-scrap. Formats : images PNG, JPG, GIF, WebP ; vidéos MP4, WebM, M4V, MKV, AVI ; manuels PDF." }),
      g.media.length ? el("div", {}, ...rows) : el("p", { class: "sub", text: "Aucun média pour ce jeu." }),
      el("h3", { text: "Ajouter un média" }), el("div", { class: "actions" }, kindSel, addFile, addBtn),
      el("h3", { text: "Cartes" }), g.maps.length ? el("div", {}, ...mapRows) : el("p", { class: "sub", text: "Aucune carte." }),
      el("div", { class: "actions" }, mapTitle, mapFile, mapBtn),
      bar, msg, el("div", { class: "actions" }, el("button", { class: "btn", type: "button", text: "← Retour à la fiche", onclick: () => openGame(findGame(g.system, fileOf(g)) || g) }))));
}

async function linkedSaveItems(titleId) {
  if (!state.saveInventoryPromise) {
    state.saveInventoryPromise = fetch("/gaming/api/saves", { cache: "no-store" }).then(async response => {
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || "Inventaire des sauvegardes indisponible.");
      state.saveInventory = result.items || [];
      return state.saveInventory;
    }).catch(error => { state.saveInventoryPromise = null; throw error; });
  }
  const items = await state.saveInventoryPromise;
  return items.filter(item => String(item.title_id || "").toUpperCase() === titleId.toUpperCase());
}

function saveSize(value) {
  let bytes = Number(value) || 0, unit = 0;
  const units = ["o", "Ko", "Mo", "Go", "To"];
  while (bytes >= 1024 && unit < units.length - 1) { bytes /= 1024; unit++; }
  return `${bytes.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} ${units[unit]}`;
}

function renderSaveProgress(box, result) {
  box.replaceChildren();
  if (result.status !== "decoded" || !Array.isArray(result.slots) || !result.slots.length) {
    box.append(el("p", { class: "sub", text: result.message || "Progression non décodée pour ce jeu ou cette version." }));
    return;
  }
  box.append(el("p", { class: "sub", text: `${result.game_label || "Jeu"} · lecture seule` }));
  for (const slot of result.slots) {
    const article = el("section", { class: "gaming-linked-save-slot" });
    article.append(el("h5", { text: `Emplacement ${slot.slot}` }));
    const values = slot.values || { play_time_seconds: slot.play_time_seconds };
    for (const field of result.fields || []) {
      const value = values[field.key];
      if (value === undefined || value === null) continue;
      if (field.display === "duration") {
        const seconds = Math.max(0, Number(value) || 0);
        article.append(el("p", { text: `${field.label} : ${Math.floor(seconds / 3600)} h ${Math.floor(seconds % 3600 / 60)} min` }));
      } else {
        const number = Number(value);
        if (Number.isFinite(number)) article.append(el("p", { text: `${field.label} : ${number.toLocaleString("fr-FR", { maximumFractionDigits: 2 })}${field.unit ? " " + field.unit : ""}` }));
      }
    }
    for (const category of slot.inventory || []) {
      article.append(el("h6", { text: `${category.label} · ${(category.items || []).length}` }));
      if (category.items?.length) {
        const list = el("ul", {});
        for (const entry of category.items) {
          const quantity = entry.quantity === null || entry.quantity === undefined ? "" : ` · ${category.quantity_label}: ${Number(entry.quantity).toLocaleString("fr-FR")}`;
          list.append(el("li", { text: `${entry.id}${quantity}` }));
        }
        article.append(list);
      }
    }
    if (slot.save_version) article.append(el("p", { class: "sub", text: `Version reconnue : ${slot.save_version}` }));
    box.append(article);
  }
  for (const warning of result.warnings || []) box.append(el("p", { class: "gaming-save-warning", text: warning }));
}

async function loadSaveProgress(item, output, button) {
  button.disabled = true;
  output.replaceChildren(el("p", { class: "sub", text: "Lecture des champs pris en charge…" }));
  try {
    const response = await fetch(`/gaming/api/saves/progress?id=${encodeURIComponent(item.id)}`, { cache: "no-store" });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || "Lecture de progression indisponible.");
    renderSaveProgress(output, result);
  } catch (error) {
    output.replaceChildren(el("p", { class: "gaming-save-warning", text: error.message || "Progression non décodée." }));
  } finally { button.disabled = false; }
}

async function renderLinkedSaves(game, panel) {
  panel.replaceChildren(el("p", { class: "sub", text: "Chargement de l’inventaire des sauvegardes…" }));
  try {
    const items = await linkedSaveItems(game.saveTitleId);
    if (!items.length) {
      panel.replaceChildren(el("p", { class: "sub", text: "Aucune sauvegarde liée à ce Title ID n’apparaît dans l’inventaire actuel." }));
      return;
    }
    panel.replaceChildren(el("p", { class: "sub", text: `Title ID ${game.saveTitleId} · ${items.length} sauvegarde${items.length === 1 ? "" : "s"} liée${items.length === 1 ? "" : "s"}. Les fichiers restent sur leurs sources.` }));
    for (const item of items) {
      const card = el("article", { class: "gaming-linked-save" });
      card.append(el("h4", { text: item.game?.name || game.name }));
      const dl = el("dl", {});
      for (const [label, value] of [
        ["Format", item.format], ["Profil(s)", (item.profiles || []).join(", ") || "Inconnu"],
        ["Chemin", item.save_path],
        ["Fichiers", item.file_count], ["Taille", saveSize(item.size_bytes)],
        ["Dernière modification", item.modified_at ? new Date(item.modified_at).toLocaleString("fr-FR") : "Inconnue"],
        ["Lecture", item.progression_status === "reader_available" ? "Lecteur disponible" : "Progression non décodée"],
      ]) if (value !== undefined && value !== null && value !== "") dl.append(el("dt", { text: label }), el("dd", { text: value }));
      const progress = el("div", { class: "gaming-linked-save-progress" });
      const button = el("button", { class: "btn sm", type: "button", text: "Afficher la progression" });
      button.onclick = () => loadSaveProgress(item, progress, button);
      card.append(dl, button, progress);
      panel.append(card);
    }
    panel.append(el("p", {}, el("a", { class: "btn", href: "/gaming/sauvegardes", text: "Ouvrir l’inventaire complet" })));
  } catch (error) {
    panel.replaceChildren(el("p", { class: "gaming-save-warning", text: error.message || "Inventaire des sauvegardes indisponible." }));
  }
}

let opener = null;
function nativeTitleId(game) {
  const known = String(game.titleId || "").toUpperCase();
  if (/^(?:01|04)[A-F0-9]{14}$/.test(known)) return known;
  const match = String(game.path || game.file || "").toUpperCase().match(/(?:01|04)[A-F0-9]{14}/);
  return match ? match[0] : "";
}
function launchNativeGame(game, output) {
  output.className = "emsg";
  output.textContent = "Lancement du jeu natif…";
  api("/gaming/api/local/native-play?source=local", {
    system: game.system, path: fileOf(game), title_id: nativeTitleId(game),
  }).then(result => {
    output.className = result.ok ? "emsg ok" : "emsg bad";
    output.textContent = result.ok
      ? `▶ Lancement envoyé à ${result.platform}.`
      : "✗ " + (result.error || "Le jeu n’a pas pu être lancé.");
  });
}
async function addNativePlayButton(game, actions, output, dialog) {
  if (game.remote || game.nativePlay === false) return;
  const query = new URLSearchParams({ system: game.system, path: fileOf(game), title_id: nativeTitleId(game), source: "local" });
  try {
    const result = await fetch("/gaming/api/local/native-play?" + query, { cache: "no-store" }).then(r => r.json());
    if (!result.ok || !result.available) { game.nativePlay = false; return; }
    game.nativePlay = result.platform;
    if (!dialog.open || state.currentId !== game.id || !actions.isConnected) return;
    const isMac = result.platform === "macOS";
    const button = el("button", {
      class: "btn primary", type: "button", text: isMac ? "▶ Jouer sur Mac" : "▶ Jouer sous Windows",
      onclick: () => launchNativeGame(game, output),
    });
    actions.insertBefore(button, actions.firstChild);
  } catch (_) {
    game.nativePlay = false;
  }
}
function openGame(g, noHash) {
  const dlg = $("#dlg");
  if (!dlg.open) opener = document.activeElement;
  state.currentId = g.id;
  if (g.remote && !g.detail) {                       // fiche complète demandée à la Recalbox
    g.detail = "loading";
    remoteDetail(g).then(() => { if (dlg.open && state.currentId === g.id) openGame(g, true); });
  }
  const playMsg = el("div", { class: "emsg", role: "status" });
  const playBtn = g.remote ? el("button", { class: "btn primary", type: "button", text: "▶ Jouer sur la Recalbox", onclick: () => launchRemote(g, playMsg) }) : null;
  const actions = el("div", {});
  const fav = el("button", { class: "btn", type: "button", "aria-pressed": favs.has(g.id) ? "true" : "false", text: "★ Favori" });
  fav.onclick = async () => {
    await setFavorite(g, !favs.has(g.id));
    fav.setAttribute("aria-pressed", favs.has(g.id) ? "true" : "false");
    render();
  };
  const translateBtn = state.edit && !g.remote && g.desc && state.settings?.can_write && appRoot.dataset.configurable === "1"
    ? el("button", {class:"btn", type:"button", text:"Traduire en français"}) : null;
  if (translateBtn) translateBtn.onclick = async () => {
    translateBtn.disabled = true;
    playMsg.textContent = "Détection de la langue et traduction…";
    try {
      const result = await api("/gaming/api/scrap/translate", {system:g.system, file:fileOf(g)});
      if (!result.ok) throw Error(result.error || "Traduction impossible.");
      if (result.translated) {
        await reloadSystem(g.system);
        if (dlg.open && translateBtn.isConnected) openGame(findGame(g.system, fileOf(g)) || g, true);
      } else {
        playMsg.textContent = result.protected ? "Description corrigée manuellement, conservée."
          : result.failed ? "Traduction indisponible. Texte original conservé."
          : "Aucune description anglaise détectée. Texte conservé.";
      }
    } catch (error) { playMsg.textContent = error.message; }
    finally { translateBtn.disabled = false; }
  };
  const editBtn = state.edit ? el("span", {}, el("button", { class: "btn", type: "button", text: "✏️ Modifier", onclick: () => editGame(g) }), " ",
    el("button", { class: "btn", type: "button", text: "🖼️ Médias", onclick: () => mediaGame(g) }), " ",
    el("button", { class: "btn", type: "button", text: "🔄 Re-scrapper ce jeu", onclick: () => rescrapeGame(g) })) : null;
  const close = el("button", { class: "btn", type: "button", text: "✕", "aria-label": "Fermer", onclick: () => dlg.close() });
  const media = [];
  if (g.video) media.push(el("video", { src: g.video, controls: "", preload: "metadata" }));
  for (const p of g.pics) media.push(el("img", { src: p, alt: g.name, loading: "lazy" }));
  const rows = [["Système", sysName(g.system)], ["Date de sortie", fmtDate(g.date)], ["Développeur", g.developer],
    ["Éditeur", g.publisher], ["Joueurs", g.players], ["Région", g.region], ["Langues", g.lang], ["Fichier", g.remote ? g.path : g.file], ["CRC32", g.hash], ["MD5", g.md5],
    ["Parties jouées", g.playCount ? String(g.playCount) : ""], ["Dernière partie", g.lastPlayed ? new Date(g.lastPlayed * 1000).toLocaleString("fr-FR") : ""]]
    .filter(r => r[1]);
  const dl = el("dl", {}); for (const [k, v] of rows) dl.append(el("dt", { text: k }), el("dd", { text: v }));
  const hasLinkedSaves = g.saveStatus === "yes" && !!g.saveTitleId;
  const infoPanel = el("div", { class: "dbody", id: "game-info-panel" }, translateBtn, playMsg,
    g.detail === "loading" ? el("p", { class: "sub", text: "Chargement de la fiche depuis la Recalbox…" }) : null,
    g.detail === "error" ? el("p", { class: "sub", text: "Fiche complète indisponible : " + g.detailError }) : null,
    media.length ? el("div", { class: "car", tabindex: "0", "aria-label": "Médias" }, ...media) : null,
    g.rating ? el("div", { class: "stars", text: stars(g.rating) + "  " + Math.round(g.rating * 20) / 2 + " / 10" }) : null,
    g.genres.length ? el("div", { class: "chips" }, ...g.genres.map(x => el("span", { text: x }))) : null,
    g.manual ? el("p", {}, el("a", { class: "btn", href: g.manual, target: "_blank", rel: "noopener", text: "📄 Manuel (PDF)" })) : null,
    g.unscraped && !g.remote ? el("p", { class: "sub", text: "Pas encore de fiche pour ce jeu : un scrap ajoutera jaquette, description et vidéo." }) : null,
    g.desc ? el("p", { class: "desc", text: g.desc }) : null, dl,
    g.maps.length ? el("h3", { text: "Cartes" }) : null,
    g.maps.length ? el("div", { class: "car", tabindex: "0", "aria-label": "Cartes" }, ...g.maps.map(m => el("img", { src: m.url, alt: m.title, title: m.title, loading: "lazy" }))) : null);
  const savePanel = el("div", { class: "dbody gaming-linked-saves-panel", id: "game-saves-panel" });
  savePanel.hidden = true;
  const tabList = el("div", { class: "gaming-game-tabs", role: "tablist", "aria-label": `Fiche de ${g.name}` });
  const infoTab = el("button", { class: "btn", id: "game-info-tab", type: "button", role: "tab", "aria-selected": "true", "aria-controls": "game-info-panel", text: "Jeu" });
  tabList.append(infoTab);
  if (hasLinkedSaves) {
    infoPanel.setAttribute("role", "tabpanel");
    infoPanel.setAttribute("aria-labelledby", "game-info-tab");
    savePanel.setAttribute("role", "tabpanel");
    savePanel.setAttribute("aria-labelledby", "game-saves-tab");
    const saveTab = el("button", { class: "btn", id: "game-saves-tab", type: "button", role: "tab", "aria-selected": "false", "aria-controls": "game-saves-panel", text: "Sauvegarde" });
    let savesLoaded = false;
    infoTab.onclick = () => { infoTab.setAttribute("aria-selected", "true"); saveTab.setAttribute("aria-selected", "false"); infoPanel.hidden = false; savePanel.hidden = true; };
    saveTab.onclick = () => {
      infoTab.setAttribute("aria-selected", "false"); saveTab.setAttribute("aria-selected", "true"); infoPanel.hidden = true; savePanel.hidden = false;
      if (!savesLoaded) { savesLoaded = true; renderLinkedSaves(g, savePanel); }
    };
    tabList.append(saveTab);
  }
  dlg.replaceChildren(
    el("div", { class: "dhead" }, el("h2", { text: g.name }), actions),
    hasLinkedSaves ? tabList : null, infoPanel, hasLinkedSaves ? savePanel : null);
  actions.append(...[playBtn, playBtn ? " " : null, editBtn, editBtn ? " " : null, fav, " ", close].filter(item => item !== null));
  if (!dlg.open) dlg.showModal();
  addNativePlayButton(g, actions, playMsg, dlg);
  if (!noHash) history.replaceState(null, "", "#" + encodeURIComponent(g.id));
}

function openFromHash() {
  const id = decodeURIComponent(location.hash.slice(1));
  const g = id && state.games.find(x => x.id === id);
  if (g) openGame(g, true);
}

$("#dlg").addEventListener("close", () => {
  history.replaceState(null, "", location.pathname + location.search);
  const t = (state.currentId && cardOf(state.currentId)) || opener;
  if (t && t.isConnected) { t.focus({ preventScroll: true }); t.scrollIntoView({ block: "nearest" }); }
});
$("#dlg").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
for (const id of ["#q", "#sys", "#genre", "#sort", "#pub", "#players", "#minRating", "#yMin", "#yMax", "#saveFilter", "#noCover"]) $(id).addEventListener("input", update);
$("#size").addEventListener("input", () => { readUI(); savePrefs(); applyView(); });
$("#favOnly").onclick = e => { e.currentTarget.setAttribute("aria-pressed", e.currentTarget.getAttribute("aria-pressed") !== "true"); update(); };
$("#filtBtn").onclick = () => { prefs.panel = !prefs.panel; $("#filters").hidden = !prefs.panel; $("#filtBtn").setAttribute("aria-pressed", prefs.panel ? "true" : "false"); savePrefs(); };
$("#resetF").onclick = resetFilters;
for (const b of document.querySelectorAll("[data-view]")) b.onclick = () => setView(b.dataset.view);
// Conserver le geste utilisateur pour l’API plein écran.
document.addEventListener("click", event => {
  const link = event.target.closest('a[href]');
  if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey ||
      event.shiftKey || event.altKey || link.target === "_blank" ||
      link.origin !== location.origin || link.pathname !== "/gaming/tv") return;
  event.preventDefault();
  appRoot.dataset.tvMode = "1";
  if (location.pathname !== "/gaming/tv") history.pushState(null, "", link.pathname + location.search);
  setView("couch");
});
window.addEventListener("popstate", () => {
  const tv = location.pathname === "/gaming/tv";
  if (tv === (appRoot.dataset.tvMode === "1")) return;
  appRoot.dataset.tvMode = tv ? "1" : "0";
  if (tv) setView("couch");
  else leaveCouch();
});
$("#cbExit").onclick = leaveCouch;
$("#cbFull").onclick = () => { try { appRoot.requestFullscreen().catch(() => {}); } catch (e) {} };
document.addEventListener("fullscreenchange", () => { $("#cbFull").hidden = !!document.fullscreenElement; });
$("#statsBtn").onclick = openStats;
document.addEventListener("keydown", e => {                      // équivalents clavier du mode canapé
  if (prefs.view !== "couch" || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target, typing = t.tagName === "INPUT" || t.tagName === "TEXTAREA";
  if (typing) return;
  const dlg = document.querySelector("dialog[open]");
  if (e.key === "PageDown") { e.preventDefault(); dlg ? (dlg.id === "dlg" && stepGame(1)) : stepSystem(1); }
  else if (e.key === "PageUp") { e.preventDefault(); dlg ? (dlg.id === "dlg" && stepGame(-1)) : stepSystem(-1); }
  else if ((e.key === "f" || e.key === "F") && !dlg) { e.preventDefault(); toggleFavFocused(); }
});
window.addEventListener("hashchange", openFromHash);
if (appRoot.dataset.tvMode === "1") setView("couch");
load();
