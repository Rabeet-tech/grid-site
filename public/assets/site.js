// Shared behaviour: theme, menu, filters and forms.
(function () {
  "use strict";
  var root = document.documentElement, GRID = window.GRID = {};

  // ---------- theme ----------
  var toggle = document.getElementById("theme");
  function paint(theme) {
    root.dataset.theme = theme;
    var other = theme === "dark" ? "graph paper" : "blueprint";
    if (toggle) { toggle.setAttribute("aria-label", "Switch to " + other); toggle.title = "Switch to " + other; }
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === "dark" ? "#0f2d62" : "#fbfcfc";
    document.dispatchEvent(new Event("grid:theme"));
  }
  GRID.switchTheme = function () {
    var theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("grid-theme", theme); } catch (e) {}
    if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) document.startViewTransition(function () { paint(theme); });
    else paint(theme);
  };
  paint(root.dataset.theme);
  if (toggle) toggle.addEventListener("click", GRID.switchTheme);

  // ---------- mobile menu ----------
  var menu = document.querySelector(".menu");
  if (menu) {
    document.addEventListener("click", function (e) { if (menu.open && !menu.contains(e.target)) menu.open = false; });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && menu.open) { menu.open = false; menu.querySelector("summary").focus(); } });
  }

  // ---------- filters: buttons that show matching items ----------
  document.querySelectorAll("[data-filters]").forEach(function (group) {
    var items = document.querySelectorAll(group.dataset.filters), buttons = group.querySelectorAll("button");
    function choose(value) {
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.value === value)); });
      items.forEach(function (i) { i.hidden = !!value && i.dataset.kind !== value; });
    }
    buttons.forEach(function (b) { b.addEventListener("click", function () { choose(b.value); history.replaceState(null, "", b.value ? "#" + b.value : location.pathname); }); });
    var wanted = location.hash.slice(1);
    if (wanted && group.querySelector('button[value="' + CSS.escape(wanted) + '"]')) choose(wanted);
  });

  // ---------- requests ----------
  GRID.api = function (method, path, body, headers) {
    var options = { method: method, headers: Object.assign({}, headers), credentials: "same-origin" };
    if (body !== undefined) {
      if (body instanceof Blob) options.body = body;
      else { options.body = JSON.stringify(body); options.headers["Content-Type"] = "application/json"; }
    }
    return fetch("/api" + path, options).then(function (r) {
      return r.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) {}
        return { ok: r.ok, status: r.status, data: data || {}, message: (data && typeof data.detail === "string" && data.detail) || (r.ok ? "" : "Something went wrong on our side. Try again in a moment.") };
      });
    }, function () { return { ok: false, status: 0, data: {}, message: "No connection. Check your internet and try again." }; });
  };

  // ---------- forms: <form data-post="/path"> sends JSON and shows errors beside each field ----------
  GRID.read = function (form) {
    var body = {};
    Array.prototype.forEach.call(form.elements, function (f) {
      if (!f.name || f.disabled || f.dataset.skip !== undefined) return;
      if (f.type === "checkbox" && f.dataset.list !== undefined) { body[f.name] = body[f.name] || []; if (f.checked) body[f.name].push(f.value); }
      else if (f.type === "checkbox") body[f.name] = f.checked;
      else if (f.type === "radio") { if (f.checked) body[f.name] = f.value; }
      else body[f.name] = f.type === "number" ? (f.value === "" ? null : Number(f.value)) : f.value.trim();
    });
    return body;
  };
  function fieldFor(form, name) { var f = form.elements[name] || form.elements[name.split(".")[0]]; return f && f.length && !f.tagName ? f[0] : f; }
  GRID.showErrors = function (form, errors) {
    form.querySelectorAll(".err").forEach(function (n) { n.remove(); });
    form.querySelectorAll("[aria-invalid]").forEach(function (n) { n.removeAttribute("aria-invalid"); n.removeAttribute("aria-errormessage"); });
    var first = null;
    Object.keys(errors || {}).forEach(function (name, i) {
      var f = fieldFor(form, name), holder = f && f.closest(".field");
      if (!holder) return;
      var note = document.createElement("span");
      note.className = "err"; note.id = "err-" + i + "-" + (form.id || "form"); note.textContent = errors[name];
      holder.appendChild(note);
      f.setAttribute("aria-invalid", "true"); f.setAttribute("aria-errormessage", note.id);
      if (!first || f.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING) first = f;
    });
    if (first) first.focus();
    return !!first;
  };
  function problem(f) {
    var v = f.validity;
    if (v.valueMissing) return f.type === "checkbox" ? "Tick this to continue." : f.tagName === "SELECT" ? "Pick one from the list." : "Fill this in.";
    if (v.typeMismatch) return f.type === "email" ? "Enter a full email address." : "Enter a full link that starts with https://";
    if (v.tooShort) return "Use at least " + f.minLength + " characters.";
    return f.dataset.problem || f.validationMessage;
  }
  GRID.say = function (form, text, kind) {
    var note = form.querySelector(".form-note");
    if (note) { note.textContent = text; note.className = "form-note " + (kind || ""); }
  };
  document.querySelectorAll("form[data-post]").forEach(function (form) {
    form.noValidate = true;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var errors = {};
      Array.prototype.forEach.call(form.elements, function (f) { if (f.name && f.willValidate && !f.validity.valid && !errors[f.name]) errors[f.name] = problem(f); });
      form.querySelectorAll("[data-need]").forEach(function (group) {
        if (!group.querySelector(":checked")) errors[group.querySelector("input").name] = group.dataset.need;
      });
      GRID.showErrors(form, errors);
      if (Object.keys(errors).length) return GRID.say(form, "Check the marked fields.", "bad");
      var button = form.querySelector('[type="submit"]'), label = button.textContent;
      button.disabled = true; button.textContent = "Sending"; GRID.say(form, "");
      GRID.api("POST", form.dataset.post, GRID.read(form)).then(function (r) {
        button.disabled = false; button.textContent = label;
        if (!r.ok) {
          var shown = GRID.showErrors(form, r.data.errors), all = Object.keys(r.data.errors || {});
          return GRID.say(form, all.length && !shown ? r.data.errors[all[0]] : r.message, "bad");
        }
        form.dispatchEvent(new CustomEvent("sent", { detail: r.data, bubbles: true }));
        if (form.dataset.thanks) { form.reset(); GRID.say(form, form.dataset.thanks, "good"); }
      });
    });
  });
})();

// A mirrored cell pattern drawn from any piece of text: the same text always gives the same pattern.
GRID.pattern = function (text) {
  "use strict";
  var h = 2166136261, bits = [], NS = "http://www.w3.org/2000/svg";
  for (var i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  for (i = 0; i < 28; i++) { h = Math.imul(h ^ (h >>> 15), 2246822519) ^ (h >>> 13); bits.push(h & 1); }
  var d = "";
  bits.forEach(function (on, n) {
    if (!on) return;
    var x = n % 4, y = Math.floor(n / 4);
    d += "M" + (x + 1) + " " + (y + 1) + "h1v1h-1z";
    if (x < 3) d += "M" + (7 - x) + " " + (y + 1) + "h1v1h-1z";
  });
  var svg = document.createElementNS(NS, "svg"), path = document.createElementNS(NS, "path");
  svg.setAttribute("viewBox", "0 0 9 9"); svg.setAttribute("shape-rendering", "crispEdges"); svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", d); path.setAttribute("fill", "currentColor"); svg.appendChild(path);
  return svg;
};

// Countdowns: <span data-countdown="2027-01-01T10:00:00+05:00">
(function () {
  "use strict";
  var clocks = document.querySelectorAll("[data-countdown]");
  if (!clocks.length) return;
  function two(n) { return (n < 10 ? "0" : "") + n; }
  function tick() {
    clocks.forEach(function (c) {
      var s = Math.floor((new Date(c.dataset.countdown) - Date.now()) / 1000);
      if (s <= 0) { c.textContent = "a moment"; return; }
      var d = Math.floor(s / 86400);
      c.textContent = (d ? d + (d === 1 ? " day " : " days ") : "") + two(Math.floor(s / 3600) % 24) + ":" + two(Math.floor(s / 60) % 60) + ":" + two(s % 60);
    });
  }
  tick(); setInterval(tick, 1000);
})();

// Quick menu: Ctrl K, Cmd K or "/" anywhere.
(function () {
  "use strict";
  var box = document.getElementById("menu"), button = document.getElementById("find");
  if (!box || !box.showModal) { if (button) button.hidden = true; return; }
  var input = document.getElementById("menu-q"), list = document.getElementById("menu-list"), items = null, shown = [], at = 0;

  function load() {
    if (items) return;
    items = [{ name: "Home", go: "/" }];
    document.querySelectorAll(".foot nav a").forEach(function (a) { items.push({ name: a.textContent, go: a.getAttribute("href") }); });
    items.push({ name: "Switch between graph paper and blueprint", kind: "Theme", run: GRID.switchTheme });
    items.push({ name: "Add all events to your calendar", kind: "Calendar", go: "/calendar.ics" });
    items.push({ name: "Admin area", kind: "Leads only", go: "/admin" });
    GRID.api("GET", "/events").then(function (r) {
      if (!r.ok) return;
      r.data.forEach(function (e) { items.push({ name: e.title, kind: e.phase === "past" ? "Past " + e.kind.toLowerCase() : e.kind, go: "/events/" + e.slug }); });
      if (box.open) paint();
    });
  }
  // Every letter has to appear in order; matches at the start of a word rank first.
  function score(text, q) {
    text = text.toLowerCase();
    if (text.indexOf(q) >= 0) return text.indexOf(q) === 0 || text.indexOf(" " + q) >= 0 ? 0 : 1;
    var i = 0;
    for (var n = 0; n < text.length && i < q.length; n++) if (text[n] === q[i]) i++;
    return i === q.length ? 2 : -1;
  }
  function paint() {
    var q = input.value.trim().toLowerCase();
    shown = items.map(function (it, n) { return { it: it, s: q ? score(it.name + " " + (it.kind || ""), q) : 0, n: n }; }).filter(function (x) { return x.s >= 0; })
      .sort(function (a, b) { return a.s - b.s || a.n - b.n; }).slice(0, 9).map(function (x) { return x.it; });
    at = Math.min(at, Math.max(0, shown.length - 1));
    list.textContent = "";
    shown.forEach(function (it, n) {
      var li = document.createElement("li"), kind = document.createElement("span");
      li.id = "menu-" + n; li.setAttribute("role", "option"); li.setAttribute("aria-selected", String(n === at));
      li.textContent = it.name; kind.textContent = it.kind || ""; li.appendChild(kind);
      li.addEventListener("click", function () { pick(it); });
      li.addEventListener("pointermove", function () { if (at !== n) { at = n; mark(); } });
      list.appendChild(li);
    });
    if (!shown.length) { var none = document.createElement("li"); none.className = "none"; none.textContent = "Nothing matches that."; list.appendChild(none); }
    mark();
  }
  function mark() {
    Array.prototype.forEach.call(list.children, function (li, n) { if (li.id) li.setAttribute("aria-selected", String(n === at)); });
    if (shown.length) input.setAttribute("aria-activedescendant", "menu-" + at); else input.removeAttribute("aria-activedescendant");
  }
  function pick(it) { box.close(); if (it.run) it.run(); else location.href = it.go; }
  function open() { load(); input.value = ""; at = 0; paint(); box.showModal(); input.focus(); }

  button.addEventListener("click", open);
  document.addEventListener("keydown", function (e) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey)) { e.preventDefault(); box.open ? box.close() : open(); }
  });
  input.addEventListener("input", function () { at = 0; paint(); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (shown.length) at = (at + (e.key === "ArrowDown" ? 1 : shown.length - 1)) % shown.length; mark(); }
    if (e.key === "Enter" && shown[at]) { e.preventDefault(); pick(shown[at]); }
  });
  box.addEventListener("click", function (e) { if (e.target === box) box.close(); });
})();
