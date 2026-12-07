// Navigation clavier et manette, commune à toutes les pages.
//
//  Clavier  : flèches = se déplacer · Entrée ou Espace = valider · Échap ou Retour arrière = retour/fermer
//             « / » = aller à la recherche
//  Manette  : croix directionnelle ou stick gauche = se déplacer · A = valider · B = retour/fermer
//             (manette « standard » : Xbox, PlayStation, 8BitDo, Switch Pro… ; appuyez sur un bouton pour la réveiller)
//
// Le déplacement est « spatial » : on va vers l'élément le plus proche dans la direction demandée.
// Une page peut indiquer où mène « retour » avec <body data-back="../../index.html">.
(function () {
  "use strict";

  var SELECTOR = 'a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex]:not([tabindex="-1"])';
  var DEADZONE = 0.5, FIRST_DELAY = 380, REPEAT_DELAY = 120;

  // ---------- style (anneau de focus visible quand on navigue au clavier / à la manette) ----------
  var st = document.createElement("style");
  st.textContent =
    "body.nav-active :focus{outline:3px solid var(--accent,#2f5bea)!important;outline-offset:2px}" +
    ".car:focus{outline:none}.car:focus>.sel{outline:3px solid var(--accent,#2f5bea);outline-offset:-3px}" +
    ".card{scroll-margin-top:90px;scroll-margin-bottom:24px}" +
    "dialog.nav-picker{border:0;border-radius:16px;padding:8px;min-width:min(320px,90vw);max-width:94vw;max-height:80vh;overflow:auto;background:var(--surface,#fff);color:var(--text,#1b1d29)}" +
    "dialog.nav-picker::backdrop{background:rgba(0,0,0,.55)}" +
    "dialog.nav-picker h2{font-size:15px;font-weight:600;color:var(--muted,#6b6f85);margin:6px 10px 8px}" +
    "dialog.nav-picker button{display:block;width:100%;text-align:left;border:0;background:transparent;color:inherit;font:inherit;padding:10px 14px;border-radius:10px;cursor:pointer}" +
    "dialog.nav-picker button:hover{background:var(--chip,#e9ecf8)}" +
    "dialog.nav-picker button[aria-selected=true]{font-weight:700;background:var(--chip,#e9ecf8)}";
  document.head.appendChild(st);

  function active(on) { document.body.classList.toggle("nav-active", on); }
  document.addEventListener("pointerdown", function () { active(false); }, true);

  // ---------- outils ----------
  function openDialog() { var l = document.querySelectorAll("dialog[open]"); return l[l.length - 1] || null; }   // la plus haute
  function visible(el) {
    if (el.tagName === "VIDEO" || el.disabled || el.closest("[inert]")) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
  }
  function focusables() {
    var root = openDialog() || document;
    return Array.prototype.filter.call(root.querySelectorAll(SELECTOR), visible);
  }
  function setFocus(el) {
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function gap(a1, a2, b1, b2) {            // distance entre deux intervalles (0 s'ils se recouvrent)
    return Math.max(0, Math.max(a1, b1) - Math.min(a2, b2));
  }

  // ---------- carrousel (.car, focalisable) : gauche/droite changent d'élément ----------
  function carSel(c, delta) {
    var items = Array.prototype.slice.call(c.children);
    if (!items.length) return false;
    var i = parseInt(c.dataset.sel || "0", 10);
    var n = Math.max(0, Math.min(items.length - 1, i + delta));
    c.dataset.sel = n;
    items.forEach(function (it, k) { it.classList.toggle("sel", k === n); });
    items[n].scrollIntoView({ block: "nearest", inline: "center" });
    return n !== i;
  }
  document.addEventListener("focusin", function (e) {
    if (e.target.classList && e.target.classList.contains("car")) carSel(e.target, 0);
  });

  // ---------- déplacement ----------
  function move(dir) {
    var cands = focusables();
    if (!cands.length) return;
    var cur = document.activeElement;
    if (!cur || cur === document.body || cands.indexOf(cur) < 0) {
      var first = cands.filter(function (c) { return c.classList.contains("card"); })[0] || cands[0];
      return setFocus(first);
    }
    if (cur.classList.contains("car") && (dir === "left" || dir === "right")) {
      carSel(cur, dir === "right" ? 1 : -1);
      return;
    }
    var r = cur.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    var best = null, bestScore = Infinity;
    cands.forEach(function (c) {
      if (c === cur) return;
      var b = c.getBoundingClientRect(), bx = b.left + b.width / 2, by = b.top + b.height / 2;
      var primary, perp;
      if (dir === "right") { primary = bx - cx; perp = gap(r.top, r.bottom, b.top, b.bottom); }
      else if (dir === "left") { primary = cx - bx; perp = gap(r.top, r.bottom, b.top, b.bottom); }
      else if (dir === "down") { primary = by - cy; perp = gap(r.left, r.right, b.left, b.right); }
      else { primary = cy - by; perp = gap(r.left, r.right, b.left, b.right); }
      if (primary <= 1) return;
      var score = primary + perp * 3;
      if (score < bestScore) { bestScore = score; best = c; }
    });
    if (best) return setFocus(best);
    // rien dans cette direction : faire défiler la fiche ou la page
    if (dir === "up" || dir === "down") {
      var box = (openDialog() && openDialog().querySelector(".dbody")) || window;
      box.scrollBy({ top: dir === "down" ? 160 : -160, behavior: "smooth" });
    }
  }

  // ---------- liste déroulante utilisable à la manette ----------
  // La liste native d'un <select> ne peut pas être pilotée par la manette : on affiche à la place
  // une liste de boutons (déplacement + A pour choisir + B pour fermer).
  function openPicker(sel) {
    var dlg = document.createElement("dialog");
    dlg.className = "nav-picker";
    var title = sel.getAttribute("aria-label") || sel.name || "Choisir";
    var h = document.createElement("h2"); h.textContent = title; dlg.appendChild(h);
    var current = null;
    Array.prototype.forEach.call(sel.options, function (o) {
      if (o.disabled || o.hidden) return;
      var b = document.createElement("button");
      b.type = "button"; b.textContent = o.textContent;
      b.setAttribute("role", "option");
      b.setAttribute("aria-selected", o.value === sel.value ? "true" : "false");
      if (o.value === sel.value) current = b;
      b.addEventListener("click", function () {
        sel.value = o.value;
        sel.dispatchEvent(new Event("input", { bubbles: true }));
        sel.dispatchEvent(new Event("change", { bubbles: true }));
        dlg.close();
      });
      dlg.appendChild(b);
    });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", function () {
      dlg.remove();
      if (sel.isConnected) sel.focus({ preventScroll: true });
    });
    document.body.appendChild(dlg);
    dlg.showModal();
    var first = current || dlg.querySelector("button");
    if (first) { first.focus({ preventScroll: true }); first.scrollIntoView({ block: "center" }); }
  }

  // ---------- valider / retour ----------
  function isTextInput(el) {
    if (el.tagName === "TEXTAREA") return true;
    if (el.tagName !== "INPUT") return false;
    return ["checkbox", "radio", "button", "submit", "reset", "range", "color", "file"].indexOf(el.type) < 0;
  }
  function activate() {
    var el = document.activeElement;
    if (!el || el === document.body || !focusables().includes(el)) return move("down");
    var tag = el.tagName;
    if (tag === "SELECT") openPicker(el);
    else if (isTextInput(el)) { /* la saisie se fait au clavier */ }
    else if (el.classList.contains("car")) {
      var v = el.children[parseInt(el.dataset.sel || "0", 10)];
      if (v && v.tagName === "VIDEO") { if (v.paused) v.play(); else v.pause(); }
    } else el.click();
  }

  function back() {
    var dlg = openDialog();
    if (dlg) { dlg.close(); return; }
    if (window.NavHooks && window.NavHooks.back && window.NavHooks.back()) return;   // la page peut intercepter « retour »
    var el = document.activeElement;
    if (el && (isTextInput(el) || el.tagName === "SELECT")) {
      el.blur();
      var c = document.querySelector(".card");
      if (c) setFocus(c);
      return;
    }
    var target = document.body.dataset.back;
    if (target) location.href = target;
  }

  // ---------- clavier ----------
  var KEYDIR = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    var t = e.target, tag = t.tagName;
    var typing = isTextInput(t);
    if (tag === "VIDEO") { if (e.key === "Escape") return; if (KEYDIR[e.key]) return; }
    var dir = KEYDIR[e.key];
    if (dir) {
      if (typing) {                                      // ne pas voler les flèches gauche/droite pendant la saisie
        var atStart = t.selectionStart === 0 && t.selectionEnd === 0;
        var atEnd = t.selectionStart === t.value.length && t.selectionEnd === t.value.length;
        if ((dir === "left" && !atStart) || (dir === "right" && !atEnd)) return;
      }
      e.preventDefault(); active(true); move(dir);
    } else if (e.key === "Enter" && tag === "INPUT" && !typing) {
      e.preventDefault(); active(true); t.click();
    } else if (e.key === "Enter" && tag === "SELECT") {
      e.preventDefault(); active(true); activate();
    } else if (e.key === "Enter" && t.classList && t.classList.contains("car")) {
      e.preventDefault(); activate();
    } else if (e.key === "Escape") {
      if (openDialog() || !typing) { e.preventDefault(); active(true); back(); }
    } else if (e.key === "Backspace" && !typing && tag !== "SELECT") {
      e.preventDefault(); active(true); back();
    } else if (e.key === "/" && !typing && tag !== "SELECT") {
      var q = document.querySelector('input[type=search]');
      if (q && !openDialog()) { e.preventDefault(); active(true); q.focus(); q.select(); }
    } else if (e.key === "Tab") {
      active(true);
    }
  });

  // ---------- manette ----------
  var padLoop = false, prev = { a: false, b: false }, held = null, nextAt = 0, extra = { 2: true, 3: true, 4: true, 5: true };

  function readPad() {
    var pads = navigator.getGamepads ? navigator.getGamepads() : [];
    for (var i = 0; i < pads.length; i++) if (pads[i] && pads[i].connected) return pads[i];
    return null;
  }
  function padDir(gp) {
    var b = gp.buttons;
    if (b[12] && b[12].pressed) return "up";
    if (b[13] && b[13].pressed) return "down";
    if (b[14] && b[14].pressed) return "left";
    if (b[15] && b[15].pressed) return "right";
    var x = gp.axes[0] || 0, y = gp.axes[1] || 0;
    if (Math.max(Math.abs(x), Math.abs(y)) < DEADZONE) return null;
    return Math.abs(x) > Math.abs(y) ? (x > 0 ? "right" : "left") : (y > 0 ? "down" : "up");
  }
  function tick(now) {
    var gp = readPad();
    if (!gp) { padLoop = false; return; }
    var dir = padDir(gp);
    if (dir) {
      if (dir !== held) { held = dir; nextAt = now + FIRST_DELAY; active(true); move(dir); }
      else if (now >= nextAt) { nextAt = now + REPEAT_DELAY; move(dir); }
    } else held = null;
    var a = !!(gp.buttons[0] && gp.buttons[0].pressed), b = !!(gp.buttons[1] && gp.buttons[1].pressed);
    if (a && !prev.a) { active(true); activate(); }
    if (b && !prev.b) { active(true); back(); }
    prev.a = a; prev.b = b;
    // boutons supplémentaires (X, Y, LB, RB) : transmis à la page via window.NavHooks.button(index)
    [2, 3, 4, 5].forEach(function (i) {
      var on = !!(gp.buttons[i] && gp.buttons[i].pressed);
      if (on && !extra[i] && window.NavHooks && window.NavHooks.button) { active(true); window.NavHooks.button(i); }
      extra[i] = on;
    });
    requestAnimationFrame(tick);
  }
  function startPad() {
    if (padLoop || !readPad()) return;
    padLoop = true; prev = { a: true, b: true }; extra = { 2: true, 3: true, 4: true, 5: true };       // ignore un bouton déjà enfoncé au branchement
    requestAnimationFrame(tick);
  }
  window.addEventListener("gamepadconnected", startPad);
  window.addEventListener("focus", startPad);
  startPad();
})();
