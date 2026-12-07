// Éléments communs à toutes les pages :
//  - pied de page avec la version (app/version.json) et les liens Aide / Paramètres / À propos ;
//  - bandeau « Mode démo » (avec le bouton pour le désactiver) quand la démo est active.
(function () {
  "use strict";
  var src = document.currentScript && document.currentScript.src;
  if (!src) return;
  var appBase = new URL("../", src);                       // .../app/
  var links = [["Systèmes", "pages/systems.html"], ["Aide", "pages/help.html"], ["Paramètres", "pages/settings.html"], ["À propos", "pages/about.html"]];
  var style = document.createElement("style");
  style.textContent =
    "#site-footer{margin:30px auto 0;padding:18px 20px 28px;max-width:1200px;text-align:center;font-size:14px;color:var(--muted,#6b6f85)}" +
    "#site-footer a{color:inherit;text-underline-offset:3px}" +
    "#demo-banner{background:#f5a623;color:#1b1d29;padding:8px 20px;display:flex;gap:12px;flex-wrap:wrap;align-items:center;justify-content:center;font-size:15px}" +
    "#demo-banner button{font:inherit;font-weight:600;border:0;border-radius:10px;padding:4px 12px;cursor:pointer;background:#1b1d29;color:#fff}";
  document.head.appendChild(style);

  var f = document.createElement("footer");
  f.id = "site-footer";
  document.body.appendChild(f);
  function render(v) {
    f.textContent = "";
    f.append("Ma ludothèque" + (v ? " – " + v : "") + " · ");
    links.forEach(function (l, i) {
      if (i) f.append(" · ");
      var a = document.createElement("a"); a.href = new URL(l[1], appBase).href; a.textContent = l[0]; f.append(a);
    });
  }
  render("");
  fetch(new URL("version.json", appBase)).then(function (r) { return r.json(); })
    .then(function (d) { render(d.stage + " " + d.version); }).catch(function () {});

  // ----- création de la démo avec barre de progression : LudoDemo.run(conteneur) -----
  var st2 = document.createElement("style");
  st2.textContent =
    ".demo-prog progress{width:100%;height:14px;accent-color:var(--accent,#2f5bea)}" +
    ".demo-prog .pct{font-size:14px;margin:4px 0}" +
    ".demo-log{height:7.2em;overflow:hidden;font:13px/1.2 ui-monospace,Menlo,Consolas,monospace;background:var(--chip,#e9ecf8);" +
    "border-radius:10px;padding:8px 10px;margin-top:6px;white-space:pre;text-overflow:ellipsis}" +
    ".demo-log div{overflow:hidden;text-overflow:ellipsis}";
  document.head.appendChild(st2);
  window.LudoDemo = {
    // Lance la création, affiche barre + journal défilant dans `box`, retourne une promesse (résumé final).
    run: function (box) {
      box.textContent = "";
      var wrap = document.createElement("div"); wrap.className = "demo-prog";
      var bar = document.createElement("progress"); bar.max = 100; bar.value = 0;
      var pct = document.createElement("div"); pct.className = "pct"; pct.textContent = "Préparation…";
      var log = document.createElement("div"); log.className = "demo-log"; log.setAttribute("aria-hidden", "true");
      wrap.append(bar, pct, log); box.append(wrap);
      var lines = [];
      function onEvent(ev) {
        if (ev.type !== "progress") return;
        bar.max = ev.total; bar.value = ev.done;
        pct.textContent = "Création de la démo… " + Math.round(100 * ev.done / ev.total) + " % (" + ev.done + " / " + ev.total + ")";
        lines.push(ev.text); if (lines.length > 6) lines.shift();
        log.textContent = "";
        lines.forEach(function (t) { var d = document.createElement("div"); d.textContent = t; log.append(d); });
      }
      return fetch("/api/demo/start", { method: "POST", headers: { "X-Admin": "1" } }).then(function (resp) {
        if (!resp.ok || !resp.body) return resp.json().then(function (d) { throw new Error(d.error || "Échec"); });
        var reader = resp.body.getReader(), dec = new TextDecoder(), buf = "", final = null;
        function pump() {
          return reader.read().then(function (r) {
            if (r.value) buf += dec.decode(r.value, { stream: true });
            var parts = buf.split("\n"); buf = parts.pop();
            parts.forEach(function (l) { if (!l.trim()) return; var ev = JSON.parse(l); if (ev.type === "done") final = ev; else onEvent(ev); });
            return r.done ? final : pump();
          });
        }
        return pump();
      }).then(function (d) {
        if (!d || !d.ok) throw new Error((d && d.error) || "Réponse incomplète");
        bar.value = bar.max; pct.textContent = "Terminé : " + d.created + " fichiers créés, " + d.existing + " déjà présents.";
        return d;
      });
    }
  };

  // ----- bandeau du mode démo -----
  fetch("/api/settings").then(function (r) { return r.json(); }).then(function (s) {
    if (s.ok && s.source === "recalbox") {
      var r = document.createElement("div");
      r.id = "demo-banner"; r.style.background = "#2f5bea"; r.style.color = "#fff";
      r.append("📡 Mode Recalbox : vous consultez la collection de " + ((s.recalbox && s.recalbox.host) || "la Recalbox") + ". ");
      var ln = document.createElement("a"); ln.href = new URL("pages/settings.html#recalbox", appBase).href; ln.textContent = "Réglages";
      ln.style.cssText = "color:#fff;font-weight:600"; r.append(ln);
      document.body.insertBefore(r, document.body.firstChild);
      return;
    }
    if (!s.ok || !s.demo) return;
    var b = document.createElement("div");
    b.id = "demo-banner";
    b.append("🧪 Mode démo : vous parcourez le dossier " + s.demo_dir + ", pas votre vraie ludothèque. ");
    var sc = document.createElement("a");
    sc.href = new URL("pages/scrap.html", appBase).href;
    sc.textContent = "Lancer la récupération des images et des infos";
    sc.style.cssText = "color:#1b1d29;font-weight:600";
    b.append(sc);
    var btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Désactiver la démo";
    btn.disabled = !s.can_write;
    btn.onclick = function () {
      btn.disabled = true;
      fetch("/api/demo/stop", { method: "POST", headers: { "X-Admin": "1" } })
        .then(function (r) { return r.json(); })
        .then(function (d) { if (d.ok) location.reload(); else { btn.disabled = false; alert(d.error || "Échec."); } })
        .catch(function () { btn.disabled = false; });
    };
    b.append(btn);
    document.body.insertBefore(b, document.body.firstChild);
  }).catch(function () {});
})();
