"use strict";

const list = document.querySelector("#gaming-systems-list");
const status = document.querySelector("#gaming-systems-status");
const search = document.querySelector("#gaming-systems-search");
let systems = [];

function node(tag, text, attrs = {}) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, value);
  return item;
}
function mediaUrl(path) { return "/gaming/api/systemes/media?path=" + encodeURIComponent(path); }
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
  const box = node("article", undefined, { class: "gaming-console-card" });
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
    ["Fabricant", system.ss?.compagnie || system.brand],
    ["Type", system.ss?.type || system.type],
    ["Sortie", system.ss?.datedebut || system.releasedate],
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
function render() {
  const query = search.value.trim().toLocaleLowerCase("fr");
  const visible = systems.filter(system => !query || [system.name, system.brand, system.type,
    system.ss?.compagnie, ...Object.values(system.ss?.noms || {})].some(value => String(value || "").toLocaleLowerCase("fr").includes(query)));
  list.replaceChildren(...visible.map(card));
  if (!visible.length) list.append(node("p", "Aucun système ne correspond à la recherche.", { class: "gaming-systems-empty" }));
  status.textContent = `${visible.length} console${visible.length === 1 ? "" : "s"} affichée${visible.length === 1 ? "" : "s"}${systems.updated ? ` · fiches actualisées le ${systems.updated}` : ""}.`;
}

search.addEventListener("input", render);
fetch("/gaming/api/systemes/catalogue", { cache: "no-store" })
  .then(async response => {
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "Le catalogue des consoles est indisponible.");
    systems = data.systems || [];
    systems.updated = data.updated || "";
    render();
  })
  .catch(error => {
    status.textContent = error.message;
    status.classList.add("erreur");
  });
