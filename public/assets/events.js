// Registering for an event, and giving a ticket back.
(function () {
  "use strict";
  var form = document.getElementById("register");
  // Team events: one person registers everyone, or asks to be matched.
  var crew = document.getElementById("crew");
  if (crew) {
    var list = crew.querySelector(".crew-list"), more = document.getElementById("add-mate");
    var min = +crew.dataset.min, max = +crew.dataset.max, made = 0;
    var input = function (label, extra) {
      var i = document.createElement("input");
      i.placeholder = label; i.setAttribute("aria-label", "Teammate's " + label.toLowerCase()); i.required = true; i.dataset.skip = "";
      Object.keys(extra).forEach(function (k) { i.setAttribute(k, extra[k]); });
      return i;
    };
    var refresh = function () { more.hidden = list.children.length >= max - 1; };
    var addMate = function (focus) {
      var row = document.createElement("div"), n = made++;
      row.className = "mate";
      var name = input("Full name", { name: "mate-name-" + n, minlength: 2, maxlength: 100 }), id = input("CMS ID", { name: "mate-id-" + n, minlength: 4, maxlength: 24 });
      var drop = document.createElement("button");
      drop.type = "button"; drop.textContent = "\u00d7"; drop.setAttribute("aria-label", "Remove this teammate");
      drop.addEventListener("click", function () { row.remove(); refresh(); more.focus(); });
      row.append(name, id, drop); list.appendChild(row); refresh();
      if (focus) name.focus();
    };
    for (var i = 1; i < min; i++) addMate(false);
    refresh();
    more.addEventListener("click", function () { addMate(true); });
    form.addEventListener("change", function (e) {
      if (e.target.name !== "mode") return;
      var solo = e.target.value === "solo";
      form.querySelectorAll("[data-team]").forEach(function (part) {
        part.hidden = solo;
        part.querySelectorAll("input").forEach(function (f) { f.disabled = solo; });
      });
    });
    var plain = GRID.read;
    GRID.read = function (f) {
      var body = plain(f);
      if (f !== form) return body;
      if (f.elements.mode.value === "solo") body.needs_team = true;
      else body.teammates = Array.prototype.map.call(list.children, function (row) { var v = row.querySelectorAll("input"); return { name: v[0].value.trim(), reg_no: v[1].value.trim() }; });
      return body;
    };
  }

  if (form) form.addEventListener("sent", function (e) { location.href = "/ticket/" + encodeURIComponent(e.detail.code); });

  var cancel = document.getElementById("cancel");
  if (cancel) cancel.addEventListener("click", function () {
    if (!cancel.dataset.sure) { cancel.dataset.sure = "1"; cancel.textContent = "Press again to give up your place"; return; }
    cancel.disabled = true;
    GRID.api("POST", "/tickets/" + encodeURIComponent(cancel.dataset.code) + "/cancel").then(function (r) {
      if (r.ok) return location.reload();
      cancel.disabled = false;
      var note = document.getElementById("cancel-note"); note.textContent = r.message; note.className = "form-note bad";
    });
  });

  // Every square is an hour. Before the event, the squares left until it starts. During it, the hours spent and left.
  document.querySelectorAll(".hours").forEach(function (box) {
    var canvas = box.querySelector("canvas"), ctx = canvas.getContext("2d");
    var start = new Date(box.dataset.start), end = new Date(box.dataset.end), HOUR = 3600000;
    function paint() {
      var now = Date.now(), live = now >= start, over = now >= end;
      var target = live ? end : start, left = Math.max(0, (target - now) / HOUR), whole = Math.ceil(left);
      var total = live ? Math.ceil((end - start) / HOUR) : whole;
      box.querySelector("[data-hours-count]").textContent = whole.toLocaleString();
      box.querySelector("[data-hours-text]").textContent = over ? "hours left. Hands off the keyboard." : (whole === 1 ? "hour" : "hours") + (live ? " left to build. Each square is one of them." : " until it starts. Each square is one of them.");
      var css = getComputedStyle(document.documentElement), ink = css.getPropertyValue("--ink"), edge = css.getPropertyValue("--edge"), orange = css.getPropertyValue("--orange");
      var width = box.clientWidth, shown = Math.min(total, 24 * 60), size = shown > 400 ? 12 : shown > 100 ? 24 : 36, pad = 12;
      var cols = Math.max(1, Math.floor((width - 2 * pad) / size)), rows = Math.max(1, Math.ceil(shown / cols)), dpr = window.devicePixelRatio || 1;
      canvas.width = width * dpr; canvas.height = (rows * size + 2 * pad) * dpr; canvas.style.height = rows * size + 2 * pad + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, width, canvas.height);
      for (var i = 0; i < shown; i++) {
        var x = pad + (i % cols) * size, y = pad + Math.floor(i / cols) * size, s = size - 2;
        var spent = i < total - whole, current = i === total - whole;
        ctx.strokeStyle = edge; ctx.lineWidth = 1; ctx.strokeRect(x + 1.5, y + 1.5, s - 1, s - 1);
        if (!spent && !current) { ctx.fillStyle = ink; ctx.fillRect(x + 1, y + 1, s, s); }
        if (current && left > 0) { var part = left % 1 || 1; ctx.fillStyle = orange; ctx.fillRect(x + 1, y + 1 + s * (1 - part), s, s * part); }   // this hour, draining
      }
    }
    paint(); setInterval(paint, 30000);
    window.addEventListener("resize", paint); document.addEventListener("grid:theme", paint);
  });
})();
