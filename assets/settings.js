"use strict";

const page = document.querySelector(".gaming-settings");
const token = page?.dataset.csrf || "";
const message = document.querySelector("#gaming-scrap-message");
const log = document.querySelector("#gaming-scrap-log");
const progress = document.querySelector("#gaming-scrap-progress");
const startButton = document.querySelector("#gaming-scrap-start");
const stopButton = document.querySelector("#gaming-scrap-stop");
const systemsRefreshButton = document.querySelector("#gaming-systems-refresh");
const systemsBox = document.querySelector("#gaming-scrap-systems");
const estimateBox = document.querySelector("#gaming-scrap-estimate-result");
const unmatchedBox = document.querySelector("#gaming-unmatched-list");
let nextLine = 0;
let timer = null;
let systems = [];

async function post(url, data) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error(result.error || "La requête a échoué.");
  return result;
}
function show(text, error = false) {
  if (!message) return;
  message.textContent = text;
  message.classList.toggle("erreur", error);
}
function element(tag, text, attrs = {}) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
function selectedSystems() { return [...systemsBox.querySelectorAll("input:checked")].map(input => input.value); }
function scrapeOptions() {
  return {
    systems: selectedSystems(),
    translator: document.querySelector("#gaming-translator").value,
    hash_max_mb: Number.parseInt(document.querySelector("#gaming-hash-max").value, 10) || 512,
    keep_existing: document.querySelector("#gaming-keep-existing").checked,
    new_only: document.querySelector("#gaming-new-only").checked,
    refresh: document.querySelector("#gaming-refresh").checked,
  };
}
function renderSystems() {
  systemsBox.replaceChildren();
  for (const system of systems) {
    const check = element("input", undefined, { type: "checkbox", value: system.folder || system.id });
    check.addEventListener("change", updateButtons);
    const label = element("label", undefined, { class: "gaming-scrap-system" });
    label.append(check, element("span", `Source ${system.source || 1} · ${system.name} (${system.games} jeu${system.games > 1 ? "x" : ""})`));
    systemsBox.append(label);
  }
  updateButtons();
}
function updateButtons(running = !!timer) {
  startButton.disabled = running || !systemsBox.querySelector("input:checked") || !systemsBox.querySelector("input");
  stopButton.disabled = !running;
  if (systemsRefreshButton) systemsRefreshButton.disabled = running;
}
async function loadConfiguration() {
  try {
    const [config, options, systemList] = await Promise.all([
      fetch("/gaming/api/scrap/config", { cache: "no-store" }).then(r => r.json()),
      fetch("/gaming/api/scrap/options", { cache: "no-store" }).then(r => r.json()),
      fetch("/gaming/api/systems", { cache: "no-store" }).then(r => r.json()),
    ]);
    if (!config.ok) throw new Error(config.error || "Impossible de lire la configuration.");
    if (!options.ok) throw new Error(options.error || "Le scraper n’est pas disponible.");
    if (!options.deps) throw new Error("Python 3 et le module requests sont requis dans l’environnement Portal.");
    const values = Object.fromEntries((config.fields || []).map(field => [field.id, field]));
    const assign = (id, field) => {
      const input = document.querySelector(id), value = values[field];
      if (!input || !value) return;
      if (value.secret) input.placeholder = (value.set || value.env) ? "Valeur enregistrée ; laissez vide pour la conserver." : "Non configuré";
      else if (value.value) input.value = value.value;
    };
    assign("#gaming-ss-user", "screenscraper.user");
    assign("#gaming-ss-pass", "screenscraper.password");
    assign("#gaming-ss-devid", "screenscraper.devid");
    assign("#gaming-ss-devpassword", "screenscraper.devpassword");
    assign("#gaming-igdb-id", "igdb.client_id");
    assign("#gaming-igdb-secret", "igdb.client_secret");
    assign("#gaming-deepl", "traduction.deepl_key");
    if (values["traduction.mode"]?.value) document.querySelector("#gaming-translator").value = values["traduction.mode"].value;
    if (!systemList.ok) throw new Error(systemList.error || "Impossible de lire les systèmes locaux.");
    systems = systemList.systems || [];
    renderSystems();
    if (options.running) beginPolling();
    else show("Réglages lus. Les clés enregistrées ne sont jamais réaffichées.");
    await loadUnmatched();
  } catch (error) { show(error.message, true); }
}

async function saveProvider(form) {
  const set = Object.fromEntries([...form.querySelectorAll("[data-setting]")].map(input => [input.dataset.setting, input.value]));
  const clearInputs = [...form.querySelectorAll("[data-clear-secret]:checked")];
  const clear = clearInputs.map(input => input.dataset.clearSecret);
  await post("/gaming/api/scrap/config", { set, clear });
  clearInputs.forEach(input => { input.checked = false; });
  for (const input of form.querySelectorAll('input[type="password"][data-setting]')) {
    if (clear.includes(input.dataset.setting)) input.placeholder = "Non configuré";
    else if (input.value) input.placeholder = "Valeur enregistrée ; laissez vide pour la conserver.";
    input.value = "";
  }
}
document.querySelectorAll("[data-provider-form]").forEach(form => form.addEventListener("submit", async event => {
  event.preventDefault();
  const status = form.querySelector("[data-provider-status]");
  status.textContent = "Enregistrement des réglages…";
  status.classList.remove("erreur", "provider-success");
  try {
    await saveProvider(form);
    status.textContent = `Réglages ${form.dataset.provider} enregistrés. Les secrets sont chiffrés.`;
    status.classList.add("provider-success");
  } catch (error) {
    status.textContent = `Enregistrement impossible : ${error.message}`;
    status.classList.add("erreur");
  }
}));
for (const button of document.querySelectorAll("[data-test]")) button.addEventListener("click", async () => {
  const form = button.closest("[data-provider-form]");
  const status = form.querySelector("[data-provider-status]");
  status.textContent = `Enregistrement des champs puis test ${button.dataset.test}…`;
  status.classList.remove("erreur", "provider-success");
  button.disabled = true;
  try {
    await saveProvider(form);
    const response = await post("/gaming/api/scrap/test", { service: button.dataset.test });
    const result = response.result || {};
    let summary = result.message || result.error || (result.ok ? "Connexion établie." : "Le service a refusé le test sans fournir de détail.");
    if (result.quota?.max) summary += ` Quota du jour : ${result.quota.used || 0} / ${result.quota.max}.`;
    if (result.usage?.max !== undefined) summary += ` Utilisation DeepL : ${result.usage.used || 0} / ${result.usage.max} caractères.`;
    status.textContent = `${result.ok ? "Test réussi" : "Échec du test"} : ${summary}`;
    status.classList.toggle("erreur", !result.ok);
    status.classList.toggle("provider-success", !!result.ok);
  } catch (error) {
    status.textContent = `Test impossible : ${error.message}. Vérifiez la configuration enregistrée et la connexion de Portal.`;
    status.classList.add("erreur");
  } finally {
    button.disabled = false;
  }
});

function beginPolling() {
  if (timer) return;
  updateButtons(true);
  timer = setInterval(readStatus, 1500);
  readStatus();
}
async function readStatus() {
  try {
    const response = await fetch("/gaming/api/scrap/status?since=" + nextLine, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "État de scraping indisponible.");
    if (data.lines?.length) { log.textContent += data.lines.join("\n") + "\n"; log.scrollTop = log.scrollHeight; }
    nextLine = data.next || nextLine;
    progress.value = Math.round((data.progress?.fraction || 0) * 100);
    if (!data.running && timer) {
      clearInterval(timer); timer = null; updateButtons(false);
      const systemsRefresh = data.target === "Référentiel des systèmes";
      show(data.stopped ? "Scraping arrêté." : data.exit_code === 0
        ? (systemsRefresh ? "Fiches des consoles et visuels actualisés." : "Scraping terminé.")
        : (systemsRefresh ? "Échec de l’actualisation des consoles ; consultez le journal." : "Scraping terminé avec une erreur ; consultez le journal."), data.exit_code !== 0 && !data.stopped);
      await loadUnmatched();
    }
  } catch (error) {
    if (timer) { clearInterval(timer); timer = null; }
    updateButtons(false); show(error.message, true);
  }
}
startButton?.addEventListener("click", async () => {
  if (document.querySelector("#gaming-refresh").checked && document.querySelector("#gaming-new-only").checked) return show("Le mode incrémental et le rafraîchissement complet sont incompatibles.", true);
  if (!confirm("Le scraping va écrire des gamelists et des médias dans toutes les sources ROM configurées. Continuer ?")) return;
  try {
    nextLine = 0; log.textContent = ""; progress.value = 0;
    await post("/gaming/api/scrap/start", scrapeOptions());
    show("Scraping lancé. Il continue sur Portal si vous quittez cette page.");
    beginPolling();
  } catch (error) { show(error.message, true); }
});
systemsRefreshButton?.addEventListener("click", async () => {
  if (timer) return show("Un scraping est déjà en cours. Attendez sa fin avant d’actualiser les consoles.", true);
  try {
    nextLine = 0; log.textContent = ""; progress.value = 0;
    await post("/gaming/api/scrap/systems-refresh", {});
    show("Actualisation ScreenScraper des fiches de consoles et des visuels lancée.");
    beginPolling();
  } catch (error) { show(error.message, true); }
});
stopButton?.addEventListener("click", async () => {
  try { await post("/gaming/api/scrap/stop", {}); show("Arrêt demandé…"); }
  catch (error) { show(error.message, true); }
});
document.querySelector("#gaming-refresh")?.addEventListener("change", event => {
  if (event.target.checked) document.querySelector("#gaming-new-only").checked = false;
});
document.querySelector("#gaming-new-only")?.addEventListener("change", event => {
  if (event.target.checked) document.querySelector("#gaming-refresh").checked = false;
});
document.querySelector("#gaming-scrap-all")?.addEventListener("click", () => { systemsBox.querySelectorAll("input").forEach(input => { input.checked = true; }); updateButtons(); });
document.querySelector("#gaming-scrap-none")?.addEventListener("click", () => { systemsBox.querySelectorAll("input").forEach(input => { input.checked = false; }); updateButtons(); });

function duration(seconds) { return seconds < 90 ? `${seconds} s` : seconds < 5400 ? `${Math.round(seconds / 60)} min` : `${(seconds / 3600).toFixed(1).replace(".", ",")} h`; }
document.querySelector("#gaming-scrap-estimate")?.addEventListener("click", async () => {
  estimateBox.replaceChildren(element("p", "Estimation en cours…"));
  try {
    const result = await post("/gaming/api/scrap/estimate", scrapeOptions());
    const table = element("table", undefined, { class: "gaming-scrap-table" });
    const header = element("tr");
    for (const label of ["Système", "Jeux", "À interroger", "En cache"]) header.append(element("th", label));
    table.append(header);
    for (const system of result.systems || []) {
      const row = element("tr");
      for (const value of [system.name, system.games, system.skipped ? "rien de nouveau" : system.to_scrape, system.cached]) row.append(element("td", String(value)));
      table.append(row);
    }
    const text = element("p", `${result.to_scrape || 0} jeu(x) à interroger · durée estimée ${duration(result.seconds_min || 0)}${result.seconds_max > result.seconds_min ? ` à ${duration(result.seconds_max)}` : ""}.`);
    const notes = element("p", `ScreenScraper : ${result.screenscraper?.calls_min || 0} à ${result.screenscraper?.calls_max || 0} appels ; IGDB : jusqu’à ${result.igdb?.calls_max || 0} appels.`);
    const quota = result.screenscraper?.quota;
    if (quota?.max) notes.textContent += ` Quota ScreenScraper : ${quota.used || 0} / ${quota.max} requêtes utilisées.`;
    estimateBox.replaceChildren(table, text, notes);
  } catch (error) { estimateBox.replaceChildren(element("p", error.message, { class: "erreur" })); }
});

async function loadUnmatched() {
  document.querySelector("#gaming-unmatched-apply").disabled = true;
  unmatchedBox.replaceChildren(element("p", "Chargement de la liste…"));
  try {
    const response = await fetch("/gaming/api/scrap/unmatched", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "Liste indisponible.");
    unmatchedBox.replaceChildren();
    if (!(data.unmatched || []).length) { unmatchedBox.append(element("p", "Aucun jeu non reconnu (ou aucun scraping effectué).")); return; }
    for (const game of data.unmatched.slice(0, 300)) {
      const row = element("div", undefined, { class: "gaming-unmatched-row" });
      row.append(element("strong", game.title || game.file || "Jeu"));
      const ss = element("input", undefined, { type: "text", inputmode: "numeric", maxlength: "10", placeholder: "ID ScreenScraper", "aria-label": `ID ScreenScraper pour ${game.file}` });
      const igdb = element("input", undefined, { type: "text", inputmode: "numeric", maxlength: "10", placeholder: "ID IGDB", "aria-label": `ID IGDB pour ${game.file}` });
      ss.dataset.system = igdb.dataset.system = game.system;
      ss.dataset.file = igdb.dataset.file = game.file;
      ss.dataset.kind = "screenscraper"; igdb.dataset.kind = "igdb";
      row.append(ss, igdb, element("small", `${game.root} · ${game.system_label || game.system} · ${game.file}`));
      unmatchedBox.append(row);
    }
    document.querySelector("#gaming-unmatched-apply").disabled = false;
  } catch (error) { unmatchedBox.replaceChildren(element("p", error.message, { class: "erreur" })); }
}
document.querySelector("#gaming-unmatched-refresh")?.addEventListener("click", loadUnmatched);
document.querySelector("#gaming-unmatched-apply")?.addEventListener("click", async () => {
  const entries = new Map();
  for (const input of unmatchedBox.querySelectorAll("input")) {
    const value = input.value.trim();
    if (!value) continue;
    if (!/^\d{1,10}$/.test(value)) { show("Un identifiant doit contenir 1 à 10 chiffres.", true); input.focus(); return; }
    const key = `${input.dataset.system}\u0000${input.dataset.file}`;
    if (!entries.has(key)) entries.set(key, { system: input.dataset.system, file: input.dataset.file });
    entries.get(key)[input.dataset.kind] = value;
  }
  if (!entries.size) return show("Saisissez au moins un identifiant.", true);
  try {
    nextLine = 0; log.textContent = ""; progress.value = 0;
    await post("/gaming/api/scrap/override", { items: [...entries.values()], translator: document.querySelector("#gaming-translator").value });
    show("Re-scraping ciblé lancé."); beginPolling();
  } catch (error) { show(error.message, true); }
});

(() => {
  const tabs = [...page.querySelectorAll('[role="tab"]')];
  const source = page.querySelector('#gaming-source');
  const romRoots = page.querySelector('#rom-roots');
  const tools = page.querySelector('#library-tools');
  const groups = [...tools.querySelectorAll('details')];
  const aliases = {scrap: 0, 'scrap-selection': 1, 'scrap-unmatched': 2};
  let loaded = false;
  function refresh() {
    const key = location.hash.slice(1);
    const group = Object.hasOwn(aliases, key) ? aliases[key] : null;
    const id = group !== null ? 'organisation' : key;
    const selected = tabs.find(tab => tab.getAttribute('aria-controls') === id) || tabs[0];
    for (const tab of tabs) {
      const current = tab === selected;
      tab.setAttribute('aria-selected', String(current));
      tab.tabIndex = current ? 0 : -1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden = !current;
    }
    for (const block of page.querySelectorAll('[data-source]')) {
      block.hidden = block.dataset.source !== source.value;
      for (const field of block.querySelectorAll('input')) field.disabled = block.hidden;
    }
    const local = source.value === 'local';
    tools.hidden = !local;
    const ready = local && source.selectedOptions[0].defaultSelected && romRoots.querySelectorAll('input[name="rom_roots[]"]').length > 0;
    page.querySelector('#local-required').hidden = !!ready;
    for (const field of tools.querySelectorAll('fieldset')) field.disabled = !ready;
    if (selected === tabs[2]) {
      if (group !== null) groups[group].open = true;
      if (ready && !loaded) {
        loaded = true;
        loadConfiguration();
      }
    }
  }
  tabs.forEach((tab, i) => {
    tab.onclick = () => {
      history.replaceState(null, '', '#' + tab.getAttribute('aria-controls'));
      refresh();
    };
    tab.onkeydown = event => {
      const next = {ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: tabs.length - 1}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const target = tabs[(next + tabs.length) % tabs.length];
      target.click();
      target.focus();
    };
  });
  source.addEventListener('change', refresh);
  romRoots.addEventListener('click', event => { if (event.target.matches('button')) event.target.closest('.root-row').remove(); refresh(); });
  window.addEventListener('hashchange', refresh);
  refresh();
})();

(() => {
  const roots = document.querySelector('#save-roots');
  const romRoots = document.querySelector('#rom-roots');
  const dialog = document.querySelector('#root-picker');
  const dirs = document.querySelector('#root-dirs');
  const status = document.querySelector('#root-path');
  const add = document.querySelector('#root-add');
  const countText = n => '(' + n + (n === 1 ? ' jeu)' : ' jeux)');
  function button(label, action) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'bouton';
    b.textContent = label;
    b.onclick = action;
    return b;
  }
  let romMode = false;
  async function browse(path) {
    add.disabled = true;
    dirs.replaceChildren();
    status.textContent = 'Lecture…';
    try {
      const result = await (await fetch('/admin/gaming?browse=' + encodeURIComponent(path))).json();
      if (result.error) throw Error(result.error);
      status.textContent = path || 'Emplacements du serveur';
      if (path) dirs.append(button('↑ Retour', () => browse(path.slice(0, path.lastIndexOf('/')))));
      for (const dir of result.dirs) dirs.append(button('▸ ' + dir.split('/').pop(), () => browse(dir)));
      if (!result.dirs.length) dirs.append('Aucun sous-dossier accessible.');
      if (result.count == null) return;
      if (romMode) {
        add.disabled = Array.from(romRoots.querySelectorAll('input')).some(input => input.value === path);
        if (add.disabled) status.append(' • Déjà ajouté');
        add.onclick = () => {
          const row = document.createElement('div');
          row.className = 'root-row';
          const input = document.createElement('input');
          input.type = 'hidden'; input.name = 'rom_roots[]'; input.value = path;
          const text = document.createElement('span'); text.textContent = path;
          row.append(input, text, button('Retirer'));
          romRoots.append(row); refresh(); dialog.close();
        };
        return;
      }
      const label = path + ' ' + countText(result.count);
      status.textContent = label;
      add.disabled = Array.from(roots.querySelectorAll('input')).some(input => input.value === path);
      if (add.disabled) status.append(' • Déjà ajouté');
      add.onclick = () => {
        const row = document.createElement('div');
        row.className = 'root-row';
        const input = document.createElement('input');
        input.type = 'hidden';
        input.name = 'roots[]';
        input.value = path;
        const text = document.createElement('span');
        text.textContent = label;
        row.append(input, text, button('Retirer'));
        roots.append(row);
        dialog.close();
      };
    } catch {
      status.textContent = 'Lecture impossible. Vérifiez le montage et vos droits.';
      dirs.append(button('Retour aux emplacements', () => browse('')));
    }
  }
  roots.onclick = e => { if (e.target.matches('button')) e.target.closest('.root-row').remove(); };
  function openPicker(roms) {
    romMode = roms;
    document.querySelector('#root-title').textContent = roms ? 'Choisir le dossier ROM' : 'Ajouter une bibliothèque de sauvegardes';
    add.textContent = roms ? 'Utiliser ce dossier' : 'Ajouter ce dossier';
    dialog.showModal();
    browse('');
  }
  document.querySelector('#browse-roms').onclick = () => openPicker(true);
  document.querySelector('#browse-roots').onclick = () => openPicker(false);
  document.querySelector('#root-close').onclick = () => dialog.close();
})();

document.querySelector('#translate-all').onclick = async event => {
  const button = event.currentTarget;
  const output = document.querySelector('#translate-result');
  const translator = document.querySelector('#gaming-translator').value;
  if (translator === 'aucune') {
    output.textContent = 'Sélectionnez un moteur dans Services de scraping et traduction.';
    return;
  }
  button.disabled = true;
  output.textContent = 'Détection des langues et traduction en cours…';
  try {
    const data = await post('/gaming/api/scrap/translate', {all:true, translator});
    output.textContent = [data.translated + ' description(s) traduite(s)', data.protected + ' correction(s) protégée(s)',
      data.skipped + ' fiche(s) inchangée(s)', data.failed + ' échec(s)'].join(' · ');
  } catch (error) { output.textContent = error.message; }
  finally { button.disabled = false; }
};
