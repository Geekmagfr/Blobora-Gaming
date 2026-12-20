(() => {
  const list = document.getElementById('gaming-saves-list');
  const status = document.getElementById('gaming-saves-status');
  const warnings = document.getElementById('gaming-saves-warnings');
  const dialog = document.getElementById('gaming-save-detail');
  const button = document.getElementById('gaming-saves-refresh');
  const titleDbButton = document.getElementById('gaming-saves-titledb');
  const app = document.getElementById('gaming-saves');
  if (!list || !status || !dialog || !button || !app) return;

  const node = (tag, text, className = '') => {
    const item = document.createElement(tag);
    if (text !== null && text !== undefined) item.textContent = String(text);
    if (className) item.className = className;
    return item;
  };
  const date = value => {
    if (!value) return 'Inconnue';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? 'Inconnue' : parsed.toLocaleString();
  };
  const size = value => {
    let bytes = Number(value) || 0;
    const units = ['o', 'Ko', 'Mo', 'Go'];
    let unit = 0;
    while (bytes >= 1024 && unit < units.length - 1) { bytes /= 1024; unit++; }
    return `${bytes.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${units[unit]}`;
  };
  const origins = { gamelist: 'gamelist.xml', rom: 'Dossier ROM', titledb: 'TitleDB', scraper: 'IGDB', manual: 'Saisie manuelle' };

  function identification(item) {
    const box = node('details', null, 'gaming-identification');
    box.append(node('summary', 'Identifier ou enrichir ce jeu'));
    const input = node('input');
    input.type = 'text';
    input.maxLength = 160;
    input.placeholder = 'Nom du jeu';
    input.setAttribute('aria-label', 'Nom du jeu à rechercher');
    input.value = item.game?.name || '';
    const info = node('p');
    info.setAttribute('role', 'status');
    const actions = node('div', null, 'actions');
    function action(label, mode, candidate) {
      const btn = node('button', label, 'bouton');
      btn.type = 'button';
      btn.onclick = async () => {
        if (mode !== 'reset' && !input.value.trim()) { input.focus(); return; }
        input.disabled = true;
        box.querySelectorAll('button').forEach(b => b.disabled = true);
        info.textContent = 'Traitement…';
        try {
          const response = await fetch('/gaming/api/saves/identify', {
            method: 'POST', headers: {'Content-Type':'application/json', 'X-CSRF-Token': app.dataset.csrf},
            body: JSON.stringify({id:item.id, action:mode, name:input.value, candidate})
          });
          const result = await response.json();
          if (!result.ok) throw Error(result.error || 'Identification impossible.');
          if (mode === 'search') {
            info.textContent = [result.game.name, result.game.publisher, result.game.releasedate?.slice(0,4)].filter(Boolean).join(' · ');
            info.append(action('Associer cette fiche', 'confirm', result.game.igdb_id));
          } else {
            dialog.close();
            await refresh();
          }
        } catch (error) { info.textContent = error.message; }
        finally { input.disabled = false; box.querySelectorAll('button').forEach(b => b.disabled = false); }
      };
      return btn;
    }
    input.oninput = () => info.replaceChildren();
    actions.append(action('Rechercher sur IGDB', 'search'));
    if (!item.game?.name || item.game.source === 'manual') actions.append(action('Enregistrer le nom manuellement', 'manual'));
    if (item.game?.association) actions.append(action('Retirer l’association', 'reset'));
    box.append(node('p', 'IGDB reçoit le nom recherché et la plateforme. Les fiches locales restent prioritaires.'), input, actions, info);
    return box;
  }

  const detail = async item => {
    const response = await fetch(`/gaming/api/saves/detail?id=${encodeURIComponent(item.id)}`, { cache: 'no-store' });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || 'Fiche de sauvegarde indisponible.');
    item = result.item;
    dialog.replaceChildren();
    const head = node('header', null, 'dhead');
    head.append(node('h2', item.title_id, ''));
    const close = node('button', 'Fermer', 'bouton');
    close.type = 'button';
    close.addEventListener('click', () => dialog.close());
    head.append(close);
    const body = node('section', null, 'dbody');
    body.append(node('p', `${item.format} · ${item.profiles.join(', ') || 'profil non déterminé'}`));
    if (item.game) {
      body.append(node('h3', item.game.name || item.title_id));
      if (item.game.cover) {
        const cover = node('img');
        cover.src = item.game.cover;
        cover.alt = item.game.name || '';
        cover.loading = 'lazy';
        cover.className = 'gaming-save-cover';
        body.append(cover);
      }
      if (item.game.description) body.append(node('p', item.game.description, 'desc'));
      const media = [];
      if (item.game.video) {
        const video = node('video');
        video.src = item.game.video;
        video.controls = true;
        video.preload = 'metadata';
        media.push(video);
      }
      for (const url of item.game.pics || []) {
        const image = node('img');
        image.src = url;
        image.alt = item.game.name || '';
        image.loading = 'lazy';
        media.push(image);
      }
      if (media.length) {
        const gallery = node('div', null, 'car');
        gallery.setAttribute('aria-label', 'Médias du jeu');
        media.forEach(item => gallery.append(item));
        body.append(gallery);
      }
      if (item.game.rating) body.append(node('p', `Note : ${item.game.rating}`));
      if (item.game.genres?.length) {
        const genres = node('div', null, 'chips');
        item.game.genres.forEach(genre => genres.append(node('span', genre)));
        body.append(genres);
      }
      if (item.game.manual) {
        const manual = node('a', '📄 Manuel', 'bouton');
        manual.href = item.game.manual;
        manual.target = '_blank';
        manual.rel = 'noopener';
        body.append(manual);
      }
    } else {
      body.append(node('p', 'Aucun titre trouvé dans les données locales disponibles.'));
    }
    if (titleDbButton) body.append(identification(item));
    const dl = node('dl');
    if (item.game) {
      for (const [label, value] of [
        ['Identification', origins[item.game.source]],
        ['Version ROM', item.game.version],
        ['Éditeur', item.game.publisher],
        ['Développeur', item.game.developer],
        ['Date de sortie', item.game.releasedate],
        ['Genre', item.game.genre],
        ['Joueurs', item.game.players],
        ['Note', item.game.rating],
        ['Système', item.game.system],
        ['Région', item.game.region],
        ['Langues', item.game.lang],
        ['CRC32', item.game.hash],
        ['MD5', item.game.md5],
      ]) if (value) dl.append(node('dt', label), node('dd', value));
    }
    for (const [label, value] of [
      ['Fichiers recensés', item.file_count],
      ['Taille totale', size(item.size_bytes)],
      ['Dernière modification', date(item.modified_at)],
      ['Données de sauvegarde conservées dans Portal', item.save_data_stored ? 'Oui' : 'Non'],
    ]) {
      dl.append(node('dt', label), node('dd', value));
    }
    body.append(dl);
    if (item.game?.maps?.length) {
      body.append(node('h3', 'Cartes'));
      const maps = node('div', null, 'car');
      maps.setAttribute('aria-label', 'Cartes du jeu');
      item.game.maps.forEach(map => {
        const image = node('img');
        image.src = map.url;
        image.alt = map.title || '';
        image.title = map.title || '';
        image.loading = 'lazy';
        maps.append(image);
      });
      body.append(maps);
    }
    body.append(node('h3', 'Progression en jeu'));
    const progression = node('section', null, 'gaming-save-progression');
    progression.append(node('p', 'Lecture des champs pris en charge…'));
    body.append(progression);
    dialog.append(head, body);
    dialog.showModal();
    try {
      const response = await fetch(`/gaming/api/saves/progress?id=${encodeURIComponent(item.id)}`, { cache: 'no-store' });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Lecture de progression indisponible.');
      progression.replaceChildren();
      if (result.status === 'decoded' && Array.isArray(result.slots) && result.slots.length) {
        progression.append(node('p', `${result.game_label || 'Jeu'} · lecture seule. La durée provient du champ propre à ce jeu et à ce format.`));
        for (const slot of result.slots) {
          const entry = node('article', null, 'gaming-save-slot');
          entry.append(node('h4', `Emplacement ${slot.slot}`));
          const values = slot.values || { play_time_seconds: slot.play_time_seconds };
          for (const field of result.fields || []) {
            const value = values[field.key];
            if (value === undefined || value === null) continue;
            if (field.display === 'duration') {
              const seconds = Math.max(0, Number(value) || 0);
              const hours = Math.floor(seconds / 3600);
              const minutes = Math.floor((seconds % 3600) / 60);
              entry.append(node('p', `${field.label} : ${hours} h ${minutes} min`));
            } else if (field.display === 'stamina') {
              const units = Number(value);
              if (!Number.isFinite(units)) continue;
              const wheels = units / 1000;
              const wheelLabel = wheels <= 1 ? 'roue' : 'roues';
              entry.append(node('p', `${field.label} : ${wheels.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${wheelLabel} (${units.toLocaleString(undefined, { maximumFractionDigits: 1 })} unités TOTK)`));
            } else {
              const number = Number(value);
              if (!Number.isFinite(number)) continue;
              entry.append(node('p', `${field.label} : ${number.toLocaleString(undefined, { maximumFractionDigits: 2 })}${field.unit ? ` ${field.unit}` : ''}`));
            }
          }
          if (Array.isArray(slot.inventory)) {
            entry.append(node('h5', 'Inventaire reconnu'));
            entry.append(node('p', 'Identifiants internes du jeu. Les quantités ne sont montrées que pour les pochettes qui les stockent explicitement ; les noms lisibles et la durabilité ne sont pas décodés.'));
            for (const category of slot.inventory) {
              const details = node('details', null, 'gaming-save-inventory-category');
              const items = Array.isArray(category.items) ? category.items : [];
              details.append(node('summary', `${category.label} · ${items.length}`));
              const itemList = node('ul');
              for (const item of items) {
                const hasQuantity = item.quantity !== null && item.quantity !== undefined;
                const suffix = hasQuantity ? ` · ${category.quantity_label} : ${Number(item.quantity).toLocaleString()}` : '';
                itemList.append(node('li', `${item.id}${suffix}`));
              }
              if (!items.length) itemList.append(node('li', 'Aucun objet recensé'));
              details.append(itemList);
              entry.append(details);
            }
          }
          if (slot.save_version) entry.append(node('p', `Version du fichier reconnue : ${slot.save_version}`));
          entry.append(node('p', `Fichier modifié : ${date(Number(slot.modified_at) * 1000)}`));
          progression.append(entry);
        }
      } else {
        progression.append(node('p', result.message || 'Progression non décodée pour ce jeu ou cette version.'));
      }
      for (const warning of result.warnings || []) progression.append(node('p', warning, 'gaming-save-warning'));
    } catch (error) {
      progression.replaceChildren(node('p', error.message || 'Progression non décodée.'));
    }
  };

  const afficher = (items, erreur = null) => {
    list.replaceChildren();
    if (titleDbButton) titleDbButton.hidden = !items.length;
    if (!items.length) {
      const empty = node('section', null, 'empty');
      empty.append(node('p', erreur || 'Aucune sauvegarde détectée.', erreur ? 'gaming-save-warning' : ''));
      if (titleDbButton) {
        const settings = node('a', 'Choisir un dossier de sauvegardes', 'bouton');
        settings.href = '/admin/gaming#sauvegardes-switch';
        empty.append(settings);
      }
      list.append(empty);
      return;
    }
    for (const item of items) {
      const card = node('article', null, 'gaming-save-card');
      const open = node('button', null, 'gaming-save-open');
      open.type = 'button';
      if (item.game?.cover) {
        const image = node('img', null, 'gaming-save-cover');
        image.src = item.game.cover;
        image.alt = '';
        image.loading = 'lazy';
        image.onerror = () => image.remove();
        open.append(image);
      }
      open.append(node('strong', item.game?.name || 'Jeu non identifié'), node('span', item.title_id), node('span', origins[item.game?.source] || 'À identifier'), node('span', item.format), node('span', `${item.profiles.join(', ') || 'Profil inconnu'} · ${item.file_count} fichier(s) · ${size(item.size_bytes)}`), node('span', `Modifiée : ${date(item.modified_at)}`));
      open.addEventListener('click', () => detail(item).catch(error => { status.textContent = error.message || 'Fiche indisponible'; }));
      card.append(open);
      list.append(card);
    }
  };

  const refresh = async () => {
    status.textContent = 'Analyse des dossiers…';
    warnings.replaceChildren();
    button.disabled = true;
    try {
      const response = await fetch('/gaming/api/saves', { cache: 'no-store' });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Inventaire indisponible.');
      afficher(result.items || []);
      status.textContent = `${(result.items || []).length} sauvegarde(s) · index actualisé ${date(result.scanned_at)}`;
      for (const warning of result.warnings || []) warnings.append(node('p', warning, 'gaming-save-warning'));
    } catch (error) {
      afficher([], error.message || 'Inventaire indisponible.');
      status.textContent = 'Échec de l’inventaire';
    } finally {
      button.disabled = false;
    }
  };

  button.addEventListener('click', refresh);
  titleDbButton?.addEventListener('click', async () => {
    titleDbButton.disabled = true;
    button.disabled = true;
    status.textContent = 'Téléchargement et indexation de TitleDB français…';
    try {
      const response = await fetch('/gaming/api/saves/title-db', {
        method: 'POST',
        headers: { 'X-CSRF-Token': app.dataset.csrf || '', 'Content-Type': 'application/json' },
        body: '{}',
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'TitleDB indisponible.');
      const inventory = result.inventory || { items: [] };
      afficher(inventory.items || []);
      status.textContent = `TitleDB indexé · ${result.title_count || 0} fiches · ${result.matched || 0} correspondance(s)`;
    } catch (error) {
      status.textContent = error.message || 'Échec de la mise à jour TitleDB';
    } finally {
      titleDbButton.disabled = false;
      button.disabled = false;
    }
  });
  refresh();
})();
