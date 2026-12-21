"use strict";

const list = document.querySelector("#gaming-systems-list");
const status = document.querySelector("#gaming-systems-status");
const search = document.querySelector("#gaming-systems-search");
const brandFilter = document.querySelector("#gaming-systems-brand");
const typeFilter = document.querySelector("#gaming-systems-type");
const timeline = document.querySelector("#gaming-timeline");
const timelineCount = document.querySelector("#gaming-timeline-count");
const yearStart = document.querySelector("#gaming-year-start");
const yearEnd = document.querySelector("#gaming-year-end");
const yearRangeLabel = document.querySelector("#gaming-year-range-label");
const yearMinLabel = document.querySelector("#gaming-year-min-label");
const yearMaxLabel = document.querySelector("#gaming-year-max-label");
let systems = [];
let firstYear = 1970;
let lastYear = new Date().getFullYear();
let rangeTouched = false;

function node(tag, text, attrs = {}) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, value);
  return item;
}
function mediaUrl(path) { return "/gaming/api/systemes/media?path=" + encodeURIComponent(path); }
function releaseYear(system) {
  const date = String(system.ss?.datedebut || system.releasedate || system.year || "");
  const match = date.match(/((?:18|19|20|21)\d{2})/);
  return match ? Number(match[1]) : null;
}
function manufacturer(system) { return String(system.ss?.compagnie || system.brand || "").trim(); }
function systemType(system) { return String(system.ss?.type || system.type || "").trim(); }
function systemAnchor(system) {
  const key = system.id || system.uuid || system.name;
  return `gaming-system-${String(key).toLocaleLowerCase("fr").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-")}`;
}
function optionValues(selector, values, placeholder) {
  const selected = selector.value;
  selector.replaceChildren(node("option", placeholder, { value: "" }));
  [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr")).forEach(value => {
    selector.append(node("option", value, { value }));
  });
  if ([...selector.options].some(option => option.value === selected)) selector.value = selected;
}
function showMedia(container, media, kind, alt) {
  const item = media?.[kind];
  if (!item?.path) return;
  const image = node("img", undefined, { src: mediaUrl(item.path), alt, loading: "lazy" });
  image.addEventListener("error", () => image.closest("figure")?.remove(), { once: true });
  const figure = node("figure", undefined, { class: `gaming-console-media ${kind}` });
  figure.append(image);
  if (item.region) figure.append(node("figcaption", item.region.toUpperCase()));
  container.append(figure);
}
function card(system) {
  const box = node("article", undefined, { class: "gaming-console-card", id: systemAnchor(system) });
  const head = node("header", undefined, { class: "gaming-console-head" });
  const logo = system.media?.logo?.path;
  if (logo) {
    const image = node("img", undefined, { class: "gaming-console-logo", src: mediaUrl(logo), alt: `Logo ${system.name}`, loading: "lazy" });
    image.addEventListener("error", () => image.remove(), { once: true });
    head.append(image);
  } else {
    head.append(node("span", "🎮", { class: "gaming-console-placeholder", "aria-hidden": "true" }));
  }
  head.append(node("h2", system.name));
  box.append(head);
  const facts = node("dl");
  const names = Object.values(system.ss?.noms || {}).filter(value => typeof value === "string" && value);
  const factsToShow = [
    ["Fabricant", manufacturer(system)],
    ["Type", systemType(system)],
    ["Commercialisation", system.ss?.datedebut || system.releasedate || "Date inconnue"],
    ["Fin de production", system.ss?.datefin],
    ["Noms ScreenScraper", [...new Set(names)].join(" · ")],
  ].filter(([, value]) => value);
  for (const [label, value] of factsToShow) facts.append(node("dt", label), node("dd", String(value)));
  if (factsToShow.length) box.append(facts);
  const gallery = node("div", undefined, { class: "gaming-console-gallery", "aria-label": `Visuels de ${system.name}` });
  showMedia(gallery, system.media, "photo", `Photo de ${system.name}`);
  showMedia(gallery, system.media, "fanart", `Illustration de ${system.name}`);
  if (gallery.childElementCount) box.append(gallery);
  return box;
}
function timelineView(visible) {
  const dated = visible.map(system => ({ system, year: releaseYear(system) })).filter(item => item.year !== null);
  timeline.replaceChildren();
  timelineCount.textContent = `${dated.length} système${dated.length === 1 ? "" : "s"} daté${dated.length === 1 ? "" : "s"}`;
  if (!dated.length) {
    timeline.append(node("p", "Aucun système daté ne correspond aux filtres.", { class: "gaming-timeline-empty" }));
    return;
  }
  const from = Math.min(...dated.map(item => item.year));
  const to = Math.max(...dated.map(item => item.year));
  const span = to - from + 1;
  const rail = node("div", undefined, { class: "gaming-timeline-rail" });
  rail.style.setProperty("--timeline-columns", span);
  rail.style.setProperty("--timeline-min-width", `${Math.max(760, span * 44)}px`);
  const years = new Map();
  for (const item of dated) {
    if (!years.has(item.year)) years.set(item.year, []);
    years.get(item.year).push(item.system);
  }
  for (let year = from; year <= to; year++) {
    const column = node("div", undefined, { class: `gaming-timeline-year${years.has(year) ? " has-systems" : ""}` });
    const tick = node("span", year % 5 === 0 || year === from || year === to ? String(year) : "", { class: "gaming-timeline-tick" });
    column.append(tick);
    const entries = node("div", undefined, { class: "gaming-timeline-entries" });
    (years.get(year) || []).sort((a, b) => a.name.localeCompare(b.name, "fr")).forEach(system => {
      const id = systemAnchor(system);
      const entry = node("a", system.name, { class: "gaming-timeline-entry", href: `#${id}`, title: `${system.name} · ${year}${manufacturer(system) ? ` · ${manufacturer(system)}` : ""}` });
      entries.append(entry);
    });
    column.append(entries);
    rail.append(column);
  }
  timeline.append(rail);
}
function render() {
  const query = search.value.trim().toLocaleLowerCase("fr");
  const min = Number(yearStart.value);
  const max = Number(yearEnd.value);
  const visible = systems.filter(system => {
    const year = releaseYear(system);
    const textMatches = !query || [system.name, system.brand, system.type, system.ss?.compagnie,
      ...Object.values(system.ss?.noms || {})].some(value => String(value || "").toLocaleLowerCase("fr").includes(query));
    const yearMatches = year === null ? !rangeTouched : year >= min && year <= max;
    return textMatches && yearMatches && (!brandFilter.value || manufacturer(system) === brandFilter.value)
      && (!typeFilter.value || systemType(system) === typeFilter.value);
  });
  list.replaceChildren(...visible.map(card));
  if (!visible.length) list.append(node("p", "Aucun système ne correspond à la recherche.", { class: "gaming-systems-empty" }));
  status.textContent = `${visible.length} console${visible.length === 1 ? "" : "s"} affichée${visible.length === 1 ? "" : "s"}${systems.updated ? ` · fiches actualisées le ${systems.updated}` : ""}.`;
  timelineView(visible);
  yearRangeLabel.textContent = `${min} — ${max}`;
  const ratio = lastYear === firstYear ? 0 : (min - firstYear) / (lastYear - firstYear) * 100;
  const ratioEnd = lastYear === firstYear ? 100 : (max - firstYear) / (lastYear - firstYear) * 100;
  document.querySelector(".gaming-range-inputs").style.setProperty("--range-start", `${ratio}%`);
  document.querySelector(".gaming-range-inputs").style.setProperty("--range-end", `${ratioEnd}%`);
}

search.addEventListener("input", render);
brandFilter.addEventListener("change", render);
typeFilter.addEventListener("change", render);
yearStart.addEventListener("input", () => {
  rangeTouched = true;
  if (Number(yearStart.value) > Number(yearEnd.value)) yearEnd.value = yearStart.value;
  render();
});
yearEnd.addEventListener("input", () => {
  rangeTouched = true;
  if (Number(yearEnd.value) < Number(yearStart.value)) yearStart.value = yearEnd.value;
  render();
});
fetch("/gaming/api/systemes/catalogue", { cache: "no-store" })
  .then(async response => {
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "Le catalogue des consoles est indisponible.");
    systems = data.systems || [];
    systems.updated = data.updated || "";
    const years = systems.map(releaseYear).filter(year => year !== null);
    if (years.length) {
      firstYear = Math.min(...years);
      lastYear = Math.max(...years);
    }
    for (const input of [yearStart, yearEnd]) {
      input.min = String(firstYear);
      input.max = String(lastYear);
      input.step = "1";
    }
    yearStart.value = String(firstYear);
    yearEnd.value = String(lastYear);
    yearMinLabel.textContent = String(firstYear);
    yearMaxLabel.textContent = String(lastYear);
    optionValues(brandFilter, systems.map(manufacturer), "Tous les fabricants");
    optionValues(typeFilter, systems.map(systemType), "Tous les types");
    render();
  })
  .catch(error => {
    status.textContent = error.message;
    status.classList.add("erreur");
  });
