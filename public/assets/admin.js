// The admin dashboard. Every rule is enforced by the server; this file only decides what to show.
(function () {
  "use strict";
  const app = document.getElementById("app"), toastBox = document.getElementById("toast");
  const RANK = { editor: 1, lead: 2, president: 3 };
  const TEAMS = { rnd: "R&D", software: "Software", comms: "Comms" };
  const PKT = 5 * 3600e3;   // Pakistan time, no daylight saving
  let me = null, dirty = false, leaving = null;

  // ---------- small helpers ----------
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "value" || k === "checked") el[k] = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...kids.flat(Infinity).filter(k => k != null && k !== false).map(k => (k instanceof Node ? k : String(k))));
    return el;
  }
  const logo = () => { const d = h("div"); const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use"); s.setAttribute("class", "logo"); s.setAttribute("aria-label", "G.R.I.D"); s.setAttribute("role", "img"); u.setAttribute("href", "#logo"); s.append(u); d.append(s); return d.firstChild; };
  const can = role => me && RANK[me.role] >= RANK[role];
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const local = iso => new Date(new Date(iso).getTime() + PKT);
  const day = iso => local(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const stamp = iso => day(iso) + ", " + local(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" });
  function toast(text, bad) {
    const p = h("p", { class: bad ? "bad" : null }, text);
    toastBox.append(p); setTimeout(() => p.remove(), bad ? 6000 : 3000);
  }
  async function call(method, path, body) {
    const r = await GRID.api(method, path, body, method === "GET" ? {} : { "X-CSRF-Token": me ? me.csrf : "" });
    if (r.ok) return r.data;
    if (r.status === 401 && me) { me = null; dirty = false; gate(); }
    const e = new Error(r.message); e.errors = r.data.errors; e.status = r.status;
    throw e;
  }
  const attempt = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
  function sure(label, warning, fn, cls) {
    const b = h("button", { type: "button", class: cls || "btn bad" }, label);
    let timer;
    b.addEventListener("click", attempt(async () => {
      if (!b.dataset.sure) { b.dataset.sure = "1"; b.textContent = warning; timer = setTimeout(() => { delete b.dataset.sure; b.textContent = label; }, 5000); return; }
      clearTimeout(timer); b.disabled = true;
      try { await fn(); } finally { b.disabled = false; delete b.dataset.sure; b.textContent = label; }
    }));
    return b;
  }
  async function download(path, name) {
    const r = await fetch("/api" + path, { credentials: "same-origin" });
    if (!r.ok) throw new Error("The export didn't work. Try again.");
    const url = URL.createObjectURL(await r.blob());
    h("a", { href: url, download: name }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  const copy = attempt(async (text, done) => { await navigator.clipboard.writeText(text); toast(done); });

  // ---------- fields ----------
  let ids = 0;
  function field(def, value) {
    const id = "f" + ++ids, touch = () => { dirty = true; };
    const wrap = (...kids) => h("div", { class: "field", "data-field": def.name }, h("label", { for: id }, def.label, def.optional && h("span", { class: "hint" }, " (optional)")), def.hint && h("span", { class: "hint" }, def.hint), ...kids);
    const common = { id, oninput: touch, onchange: touch, required: def.required, maxlength: def.max, placeholder: def.placeholder };
    if (def.type === "check") {
      const box = h("input", { type: "checkbox", checked: value ?? def.default ?? false, onchange: touch });
      return { node: h("div", { class: "field", "data-field": def.name }, h("label", { class: "pick" }, box, h("span", null, def.label))), get: () => box.checked };
    }
    if (def.type === "select") {
      const sel = h("select", common, def.options.map(([v, l]) => h("option", { value: v }, l)));
      sel.value = value ?? def.default ?? def.options[0][0];
      return { node: wrap(sel), get: () => sel.value };
    }
    if (def.type === "area" || def.type === "lines") {
      const t = h("textarea", { ...common, rows: def.rows || 5, value: def.type === "lines" ? (value || []).join("\n") : value ?? "" });
      return { node: wrap(t), get: () => (def.type === "lines" ? t.value.split("\n").map(s => s.trim()).filter(Boolean) : t.value) };
    }
    if (def.type === "tags") {
      const t = h("input", { ...common, value: (value || []).join(", ") });
      return { node: wrap(t), get: () => t.value.split(",").map(s => s.trim()).filter(Boolean) };
    }
    if (def.type === "rows") {
      const list = h("div", { class: "rows" });
      const addRow = (v, focus) => {
        const inputs = def.cols.map(c => h("input", { "data-key": c.name, placeholder: c.label, "aria-label": c.label, value: v?.[c.name] ?? "", oninput: touch, style: `flex:${c.grow || 1}` }));
        const row = h("div", null, inputs, h("button", { type: "button", "aria-label": "Remove this row", onclick: () => { row.remove(); touch(); } }, "\u00d7"));
        list.append(row); if (focus) inputs[0].focus();
      };
      (value || []).forEach(v => addRow(v));
      return {
        node: h("div", { class: "field", "data-field": def.name }, h("b", null, def.label), def.hint && h("span", { class: "hint" }, def.hint), list, h("div", null, h("button", { type: "button", class: "btn small", onclick: () => addRow(null, true) }, def.add))),
        get: () => [...list.children].map(r => Object.fromEntries([...r.querySelectorAll("input")].map(i => [i.dataset.key, i.value.trim()]))).filter(o => Object.values(o).some(Boolean)),
      };
    }
    if (def.type === "datetime") {
      const i = h("input", { ...common, type: "datetime-local", value: value ? local(value).toISOString().slice(0, 16) : "" });
      return { node: wrap(i), get: () => (i.value ? i.value + ":00+05:00" : null) };
    }
    const i = h("input", { ...common, type: def.type || "text", min: def.min, value: value ?? def.default ?? "" });
    return { node: wrap(i), get: () => (def.type === "number" ? (i.value === "" ? (def.empty ?? null) : Number(i.value)) : i.value.trim()) };
  }
  function build(groups, data) {
    const fields = {};
    const nodes = groups.map(g => h("fieldset", { class: "panel" }, g.title && h("legend", null, g.title), g.hint && h("p", { class: "soft" }, g.hint),
      g.rows.map(row => {
        const made = [].concat(row).map(def => { const parts = def.name.split("."); return (fields[def.name] = field(def, parts.reduce((o, k) => o?.[k], data || {}))).node; });
        return made.length > 1 ? h("div", { class: "two" }, made) : made[0];
      })));
    return {
      nodes,
      read() {
        const out = {};
        for (const [name, f] of Object.entries(fields)) { const p = name.split("."); if (p.length > 1) (out[p[0]] ??= {})[p[1]] = f.get(); else out[name] = f.get(); }
        return out;
      },
      mark(errors) {
        nodes.forEach(n => n.querySelectorAll(".err").forEach(e => e.remove()));
        let first = null;
        for (const [name, text] of Object.entries(errors || {})) {
          const key = fields[name] ? name : Object.keys(fields).find(k => name.startsWith(k + "."));
          if (!key) continue;
          fields[key].node.append(h("span", { class: "err" }, text)); first ||= fields[key].node;
        }
        first?.scrollIntoView({ block: "center" });
      },
    };
  }

  // Shrinks a photo in the browser. This also strips the GPS position phones hide inside pictures.
  async function shrink(file, most) {
    let bmp;
    try { bmp = await createImageBitmap(file); } catch (e) { throw new Error("That file isn't an image this browser can read."); }
    const k = Math.min(1, most / Math.max(bmp.width, bmp.height)), c = h("canvas", { width: Math.round(bmp.width * k), height: Math.round(bmp.height * k) }), x = c.getContext("2d");
    x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height);
    return new Promise(ok => c.toBlob(ok, "image/jpeg", .86));
  }
  function photoField(current, most) {
    let blob = null;
    const frame = h("div"), show = src => frame.replaceChildren(src ? h("img", { src, alt: "" }) : "");
    show(current && (/^https:/.test(current) ? current : "/" + current));
    const input = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", onchange: attempt(async () => { if (!input.files[0]) return; blob = await shrink(input.files[0], most); dirty = true; show(URL.createObjectURL(blob)); }) });
    return { node: h("fieldset", { class: "panel" }, h("legend", null, "Photo"), h("div", { class: "drop" }, frame, h("div", { class: "field" }, h("label", null, "Choose an image", input), h("span", { class: "hint" }, "JPEG, PNG or WebP. It's resized for you, and location data is removed.")))), get: () => blob };
  }

  // ---------- content types that share one list and one editor ----------
  const teamOptions = Object.entries(TEAMS);
  const TYPES = {
    projects: {
      title: "Projects", one: "project", photo: 1200, empty: "Add what your teams are building, even if it's only an idea.",
      cells: p => [h("td", null, h("b", null, p.title), h("small", null, p.people)), h("td", { class: "wide" }, TEAMS[p.team]), h("td", null, h("span", { class: "tag " + p.stage }, p.stage)), h("td", { class: "wide" }, p.published ? "On the site" : "Hidden")],
      head: ["Project", "Team", "Stage", "Visibility"], wide: [1, 3],
      groups: [{ rows: [
        { name: "title", label: "Title", required: true, max: 100 }, { name: "summary", label: "One or two sentences about it", type: "area", rows: 3, max: 400 },
        [{ name: "team", label: "Team", type: "select", options: teamOptions }, { name: "stage", label: "Stage", type: "select", options: [["idea", "Idea"], ["building", "Building"], ["testing", "Testing"], ["shipped", "Shipped"]] }],
        { name: "people", label: "Who's working on it", optional: true, placeholder: "Names, separated by commas" }, { name: "stack", label: "Built with", type: "tags", optional: true, placeholder: "Python, PostGIS" },
        [{ name: "repo_url", label: "Source code link", optional: true, placeholder: "https://" }, { name: "demo_url", label: "Live link", optional: true, placeholder: "https://" }],
        [{ name: "sort", label: "Order", type: "number", default: 0, empty: 0, hint: "Lower numbers come first." }, { name: "published", label: "Show on the site", type: "check", default: true }],
      ] }],
    },
    announcements: {
      title: "Announcements", one: "announcement", empty: "The newest or pinned one shows on the front page.",
      cells: a => [h("td", null, h("b", null, a.title)), h("td", { class: "wide" }, day(a.created_at)), h("td", null, a.pinned ? h("span", { class: "tag live" }, "pinned") : ""), h("td", { class: "wide" }, !a.published ? "Hidden" : a.expires_at && new Date(a.expires_at) < new Date() ? "Expired" : "On the site")],
      head: ["Title", "Posted", "", "Visibility"], wide: [1, 3],
      groups: [{ rows: [
        { name: "title", label: "Title", required: true, max: 140 }, { name: "body", label: "Details", type: "area", optional: true, hint: "You can use **bold**, lists and [links](https://example.com)." },
        [{ name: "link_url", label: "Button link", optional: true, placeholder: "https://" }, { name: "link_label", label: "Button text", optional: true }],
        [{ name: "expires_at", label: "Take down on", type: "datetime", optional: true }, { name: "pinned", label: "Pin to the top", type: "check" }],
        { name: "published", label: "Show on the site", type: "check", default: true },
      ] }],
    },
    members: {
      title: "Members", one: "member", photo: 800, empty: "Add the president and team leads first.",
      cells: m => [h("td", null, h("b", null, m.name), h("small", null, m.dept)), h("td", null, m.role), h("td", { class: "wide" }, TEAMS[m.team]), h("td", { class: "wide" }, m.photo ? "Has a photo" : "Pattern")],
      head: ["Name", "Role", "Team", "Picture"], wide: [2, 3],
      groups: [{ rows: [
        { name: "name", label: "Name", required: true, max: 100 }, [{ name: "role", label: "Role", placeholder: "President, Software lead, Member" }, { name: "team", label: "Team", type: "select", options: teamOptions }],
        { name: "dept", label: "Department and batch", optional: true, placeholder: "Computer Science, 2028" },
        { name: "links.github", label: "GitHub", optional: true, placeholder: "https://github.com/" }, [{ name: "links.linkedin", label: "LinkedIn", optional: true, placeholder: "https://" }, { name: "links.instagram", label: "Instagram", optional: true, placeholder: "https://" }],
        { name: "sort", label: "Order", type: "number", default: 0, empty: 0, hint: "Lower numbers come first. The first five show on the front page." },
      ] }],
    },
    log: {
      title: "Log", one: "log entry", list: "/log", empty: "Record what the society finishes: hackathons, papers, launches, events.",
      cells: e => [h("td", null, h("b", null, e.title)), h("td", null, e.when), h("td", { class: "wide" }, e.kind)], head: ["Entry", "When", "Kind"], wide: [2],
      groups: [{ rows: [
        { name: "title", label: "What happened", required: true, max: 160 },
        [{ name: "date", label: "Date", type: "date", required: true }, { name: "kind", label: "Kind", type: "select", options: ["Hackathon", "Project", "Research", "Event"].map(k => [k, k]) }],
        [{ name: "result_url", label: "Link", optional: true, placeholder: "https://" }, { name: "result_label", label: "Link text", optional: true, placeholder: "Write-up" }],
      ] }],
    },
    faqs: {
      title: "FAQ", one: "question", empty: "Answer what people keep asking. It shows on the contact page.",
      cells: q => [h("td", null, h("b", null, q.question))], head: ["Question"], wide: [],
      groups: [{ rows: [{ name: "question", label: "Question", required: true, max: 200 }, { name: "answer", label: "Answer", type: "area", required: true }, { name: "sort", label: "Order", type: "number", default: 0, empty: 0, hint: "Lower numbers come first." }] }],
    },
  };
  const table = (head, wide, rows) => h("div", { class: "scroll" }, h("table", { class: "table" }, h("thead", null, h("tr", null, head.map((t, i) => h("th", { class: wide.includes(i) ? "wide" : null, scope: "col" }, t || h("span", { class: "vh" }, "Actions"))))), h("tbody", null, rows)));
  const openRow = (href, cells) => h("tr", { tabindex: 0, onclick: e => { if (!e.target.closest("a,button")) location.hash = href; }, onkeydown: e => { if (e.key === "Enter" && e.target === e.currentTarget) location.hash = href; } }, cells);
  const heading = (title, ...actions) => h("div", { class: "bar" }, h("h1", null, title), h("div", { class: "row" }, actions));
  const nothing = (title, text, ...more) => h("div", { class: "empty" }, h("h2", null, title), h("p", null, text), ...more);

  async function typeList(key, view) {
    const t = TYPES[key], rows = await call("GET", t.list || "/admin/" + key);
    view.append(heading(t.title, h("a", { class: "btn go", href: `#/${key}/new` }, "Add " + t.one)),
      rows.length ? table(t.head, t.wide, rows.map(r => openRow(`#/${key}/${r.id}`, t.cells(r)))) : nothing("Nothing here yet", t.empty));
  }
  async function typeEdit(key, id, view) {
    const t = TYPES[key];
    const row = id === "new" ? null : (await call("GET", t.list || "/admin/" + key)).find(r => String(r.id) === id);
    if (id !== "new" && !row) return view.append(nothing("Not found", "It may have been deleted."));
    editor(view, { title: row ? "Edit " + t.one : "Add " + t.one, back: "#/" + key, groups: t.groups, row, path: "/admin/" + key, photo: t.photo, one: t.one });
  }
  function editor(view, o) {
    const form = build(o.groups, o.row), photo = o.photo && photoField(o.row?.photo, o.photo), note = h("p", { class: "form-note", role: "status" });
    const save = h("button", { class: "btn go", type: "submit" }, o.row ? "Save changes" : "Add " + o.one);
    let id = o.row?.id;
    const el = h("form", { class: "form", novalidate: true, onsubmit: async e => {
      e.preventDefault(); save.disabled = true; note.textContent = ""; form.mark();
      try {
        const saved = await call(id ? "PATCH" : "POST", id ? `${o.path}/${id}` : o.path, form.read());
        id = saved.id;   // if only the photo fails, trying again edits instead of adding twice
        if (photo?.get()) await call("PUT", `${o.path}/${id}/photo`, photo.get());
        dirty = false; toast(o.row ? "Saved" : "Added"); location.hash = o.after ? o.after(saved) : o.back;
      } catch (err) { form.mark(err.errors); note.className = "form-note bad"; note.textContent = err.message; }
      save.disabled = false;
    } }, form.nodes, photo && photo.node, h("div", { class: "savebar" }, save, h("a", { class: "btn", href: o.back }, "Cancel"), note,
      o.row && o.canDelete !== false && sure("Delete", "Press again to delete", async () => { await call("DELETE", `${o.path}/${id}`); dirty = false; toast("Deleted"); location.hash = o.back; })));
    view.append(h("div", { class: "edit" }, heading(o.title, o.extra), el));
  }

  // ---------- overview ----------
  function dailyChart(days) {
    const box = h("div", { class: "chart" }), NS = "http://www.w3.org/2000/svg";
    const s = (tag, at, text) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); if (text) e.textContent = text; return e; };
    const nice = d => new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
    const paint = () => {
      const W = box.clientWidth || 600, H = 180, L = 26, B = 24, T = 8, top = Math.max(4, Math.ceil(Math.max(...days.map(d => d.count)) / 2) * 2), y = v => T + (H - T - B) * (1 - v / top), step = (W - L) / days.length;
      const svg = s("svg", { role: "img", "aria-label": "Applications per day for the last 30 days. The table below has the numbers." });
      [0, top / 2, top].forEach(v => { svg.append(s("line", { class: v ? "grid-line" : "axis", x1: L, x2: W, y1: y(v), y2: y(v) }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, String(v) || "0")); });
      days.forEach((d, i) => {
        const x = L + i * step;
        const hit = s("rect", { class: "hit", x, y: 0, width: step, height: H - B, tabindex: d.count ? 0 : -1 });
        const tip = () => { box.querySelector(".tip")?.remove(); const t = h("div", { class: "tip" }, `${nice(d.date)}: ${d.count}`); t.style.left = Math.min(W - 44, Math.max(44, x + step / 2)) + "px"; t.style.top = Math.max(26, y(d.count) - 6) + "px"; box.append(t); };
        hit.addEventListener("pointerenter", tip); hit.addEventListener("focus", tip);
        ["pointerleave", "blur"].forEach(n => hit.addEventListener(n, () => box.querySelector(".tip")?.remove()));
        svg.append(hit, s("rect", { class: "mark", "pointer-events": "none", x: x + 1, y: y(d.count), width: Math.max(2, step - 2), height: Math.max(0, y(0) - y(d.count)) }));
        if (i % (W < 480 ? 14 : 7) === 0) svg.append(s("text", { x: x + 1, y: H - 6 }, nice(d.date)));
      });
      box.replaceChildren(svg);
    };
    new ResizeObserver(paint).observe(box);
    return box;
  }
  function bars(pairs) {
    const most = Math.max(1, ...pairs.map(p => p[1]));
    return h("div", { class: "bars" }, pairs.map(([label, n]) => h("div", null, h("span", null, label), h("b", null, n), h("i", { style: `--w:${n / most * 100}%` }))));
  }
  async function overview(view) {
    const d = await call("GET", "/admin/overview"), a = d.applications;
    const tile = (href, n, label, hot) => h("a", { href, class: hot && n ? "hot" : null }, h("b", null, n), label);
    view.append(heading(`Hello, ${me.name.split(" ")[0]}`), h("div", { class: "tiles" },
      a && tile("#/applications", a.status.new || 0, "waiting for review", true), d.messages != null && tile("#/messages", d.messages, "new messages", true), a && tile("#/applications", a.status.accepted || 0, "accepted"),
      tile("#/events", d.events.coming.length, "events coming up"), tile("#/members", d.members, "members listed"), tile("#/projects", d.projects, "projects")));
    const todo = [!d.members && ["#/members/new", "Add the president and team leads"], !d.events.coming.length && !d.events.past && ["#/events/new", "Create the first event"], can("president") && !d.members && ["#/settings", "Set the contact email and social handle"]].filter(Boolean);
    if (todo.length) view.append(h("section", { class: "panel", style: "margin-bottom:24px" }, h("h2", null, "Get the site ready"), h("ul", { class: "feed" }, todo.map(([href, text]) => h("li", null, h("a", { href }, text))))));
    const events = h("section", { class: "panel" }, h("h2", null, "Coming up"), d.events.coming.length ? h("ul", { class: "feed" }, d.events.coming.map(e => h("li", null, h("a", { href: can("lead") ? `#/events/${e.id}/people` : `#/events/${e.id}` }, h("b", null, e.title)), h("div", { class: "soft" }, e.when, e.published ? "" : ", draft"), e.registration && h("div", null, plural(e.taken, "registration"), e.capacity ? ` of ${e.capacity}` : "", e.capacity && h("span", { class: "gauge" }, h("i", { style: `width:${Math.min(100, e.taken / e.capacity * 100)}%` })))))) : h("p", { class: "soft" }, "No events planned."));
    if (!a) return view.append(events);
    view.append(h("div", { class: "cols" }, h("div", null,
      h("section", { class: "panel" }, h("h2", null, "Applications, last 30 days"), dailyChart(a.days), h("details", null, h("summary", null, "Show as a table"), h("ul", null, a.days.filter(x => x.count).map(x => h("li", null, `${x.date}: ${x.count}`)), !a.days.some(x => x.count) && h("li", null, "No applications in this period.")))),
      h("section", { class: "panel" }, h("h2", null, "Where applicants come from"), a.departments.length ? bars(a.departments) : h("p", { class: "soft" }, "No applications yet.")),
        h("section", { class: "panel" }, h("h2", null, "Teams they picked"), bars(teamOptions.map(([k, l]) => [l, a.teams[k] || 0])))),
      h("div", null, events, d.activity && h("section", { class: "panel" }, h("h2", null, "Latest changes"), h("ul", { class: "feed" }, d.activity.map(feedLine)), h("p", { style: "margin-top:12px" }, h("a", { href: "#/activity" }, "Everything"))))));
  }
  const feedLine = x => h("li", null, h("b", null, x.actor), " ", x.action.charAt(0).toLowerCase() + x.action.slice(1), x.subject && `: ${x.subject}`, h("span", { class: "soft" }, " " + stamp(x.created_at)));

  // ---------- applications ----------
  const STATUSES = { new: "New", interview: "Interview", accepted: "Accepted", waitlist: "Waitlist", rejected: "Rejected" };
  const appState = { status: "new", team: "", q: "" };
  async function applications(view, id) {
    const all = await call("GET", "/admin/applications");
    const list = h("div"), side = h("section", { class: "panel" }), filters = h("div", { class: "filters", role: "group", "aria-label": "Status" });
    let shown = [], open = null;
    const search = h("input", { class: "search", type: "search", placeholder: "Search name, email, CMS ID, code", "aria-label": "Search applications", value: appState.q, oninput: () => { appState.q = search.value; paint(); } });
    const team = h("select", { class: "search", style: "min-width:0", "aria-label": "Team", onchange: () => { appState.team = team.value; paint(); } }, h("option", { value: "" }, "All teams"), teamOptions.map(([v, l]) => h("option", { value: v }, l)));
    team.value = appState.team;
    const paint = () => {
      const q = appState.q.toLowerCase();
      const base = all.filter(a => (!appState.team || a.teams.includes(appState.team)) && (!q || [a.name, a.email, a.reg_no, a.reference, a.skills].join(" ").toLowerCase().includes(q)));
      filters.replaceChildren(...[["", "All"], ...Object.entries(STATUSES)].map(([v, l]) => h("button", { type: "button", "aria-pressed": String(appState.status === v), onclick: () => { appState.status = v; paint(); } }, l, h("span", { class: "n" }, v ? base.filter(a => a.status === v).length : base.length))));
      shown = base.filter(a => !appState.status || a.status === appState.status);
      list.replaceChildren(shown.length ? table(["Name", "Department", "Teams", "Applied"], [1, 3], shown.map(a => h("tr", { tabindex: 0, "aria-selected": String(open === a), onclick: () => show(a), onkeydown: e => { if (e.key === "Enter") show(a); } },
        h("td", null, h("b", null, a.name), h("small", null, a.year)), h("td", { class: "wide" }, a.department), h("td", null, a.teams.map(t => TEAMS[t]).join(", ")), h("td", { class: "wide" }, appState.status ? day(a.created_at) : h("span", { class: "tag " + a.status }, STATUSES[a.status]))))) : nothing(all.length ? "No matches" : "No applications yet", all.length ? "Try another status, or clear the search." : "They show up here as soon as someone sends the join form."));
    };
    const show = a => {
      open = a;
      const notes = h("textarea", { rows: 4, value: a.notes, placeholder: "Only leads and the president see this.", oninput: () => { dirty = true; } });
      const set = attempt(async body => { Object.assign(a, await call("PATCH", "/admin/applications/" + a.id, body)); dirty = false; paint(); show(a); toast("Saved"); });
      const mark = h("div"); mark.append(GRID.pattern(a.reference));
      side.hidden = false;
      side.replaceChildren(h("div", { class: "person-top" }, mark, h("div", null, h("h2", null, a.name), h("a", { href: "mailto:" + a.email }, a.email))),
        h("div", { class: "decide", role: "group", "aria-label": "Set status" }, Object.entries(STATUSES).map(([v, l]) => h("button", { type: "button", "aria-pressed": String(a.status === v), onclick: () => a.status !== v && set({ status: v }) }, l))),
        h("p", { class: "quote" }, a.why),
        h("dl", { class: "pairs" }, [["Code", a.reference], ["CMS ID", a.reg_no], ["Department", `${a.department}, ${a.year}`], ["Teams", a.teams.map(t => TEAMS[t]).join(", ")], ["Phone", a.phone], ["Knows", a.skills], ["Link", a.link && h("a", { href: a.link, target: "_blank", rel: "noopener noreferrer" }, a.link)], ["Applied", stamp(a.created_at)], ["Decided by", a.reviewed_by]].filter(p => p[1]).map(([k, v]) => h("div", null, h("dt", null, k), h("dd", null, v)))),
        h("div", { class: "field", style: "margin-top:16px" }, h("label", null, "Notes", notes), h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: () => set({ notes: notes.value }) }, "Save notes"),
          can("president") && sure("Delete", "Press again to delete for good", async () => { await call("DELETE", "/admin/applications/" + a.id); all.splice(all.indexOf(a), 1); open = null; dirty = false; side.hidden = true; paint(); toast("Deleted"); }))));
      paint();
      if (innerWidth <= 1080) side.scrollIntoView();
    };
    view.append(heading("Applications", h("button", { type: "button", class: "btn", onclick: () => copy(shown.map(a => a.email).join(", "), `Copied ${plural(shown.length, "email")}`) }, "Copy these emails"), h("button", { type: "button", class: "btn", onclick: attempt(() => download("/admin/applications.csv", "applications.csv")) }, "Download CSV")),
      h("div", { class: "bar" }, filters, h("div", { class: "row" }, team, search)), h("div", { class: "desk" }, list, side));
    side.hidden = true; paint();
    const wanted = all.find(a => String(a.id) === id); if (wanted) show(wanted);
  }

  // ---------- events ----------
  const EVENT_GROUPS = [
    { title: "The basics", rows: [
      { name: "title", label: "Title", required: true, max: 120 }, [{ name: "kind", label: "Kind", type: "select", options: ["Hackathon", "Workshop", "Talk", "Competition", "Meetup"].map(k => [k, k]) }, { name: "venue", label: "Venue" }],
      [{ name: "starts_at", label: "Starts", type: "datetime", required: true }, { name: "ends_at", label: "Ends", type: "datetime", required: true }],
      { name: "summary", label: "One sentence about it", max: 240, hint: "Shown in lists and when the link is shared." }, { name: "body", label: "Full description", type: "area", rows: 8, optional: true, hint: "You can use **bold**, lists, ### headings and [links](https://example.com)." },
      { name: "agenda", label: "Schedule", type: "rows", add: "Add a time", cols: [{ name: "time", label: "2:00 PM", grow: 1 }, { name: "title", label: "What happens", grow: 3 }] },
    ] },
    { title: "Registration", rows: [
      { name: "registration", label: "People have to register", type: "check", default: true },
      [{ name: "capacity", label: "Places", type: "number", min: 1, optional: true, hint: "Empty means no limit. Past the limit, people join a waitlist." }, { name: "closes_at", label: "Registration closes", type: "datetime", optional: true, hint: "Empty means it stays open until the end." }],
    ] },
    { title: "Hackathons and team events", hint: "Leave the team sizes at 1 for ordinary events. For team events, a place is a team.", rows: [
      [{ name: "team_min", label: "Smallest team", type: "number", min: 1, default: 1, empty: 1 }, { name: "team_max", label: "Largest team", type: "number", min: 1, default: 1, empty: 1 }],
      { name: "tracks", label: "Tracks", type: "rows", add: "Add a track", cols: [{ name: "name", label: "Track" }, { name: "about", label: "What it's about", grow: 2 }] },
      { name: "prizes", label: "Prizes", type: "rows", add: "Add a prize", cols: [{ name: "place", label: "First" }, { name: "reward", label: "What they win", grow: 2 }] },
      { name: "rules", label: "Rules", type: "area", optional: true },
    ] },
    { title: "Afterwards", rows: [
      { name: "winners", label: "Winners", type: "rows", add: "Add a winner", cols: [{ name: "place", label: "First" }, { name: "team", label: "Team or person", grow: 2 }, { name: "project", label: "Project", grow: 2 }, { name: "url", label: "https://", grow: 2 }] },
      { name: "recap", label: "What happened", type: "area", optional: true },
    ] },
    { title: "Visibility", rows: [{ name: "published", label: "Show on the site", type: "check", default: false }] },
  ];
  async function events(view, id, sub) {
    if (id === "new") return editor(view, { title: "Add event", back: "#/events", groups: EVENT_GROUPS, path: "/admin/events", photo: 1600, one: "event" });
    const all = await call("GET", "/admin/events");
    if (id) {
      const e = all.find(x => String(x.id) === id);
      if (!e) return view.append(nothing("Not found", "This event may have been deleted."));
      if (sub === "people") return people(view, e);
      return editor(view, { title: "Edit event", back: "#/events", groups: EVENT_GROUPS, row: e, path: "/admin/events", photo: 1600, one: "event", canDelete: can("lead"), extra: [e.published && h("a", { class: "btn", href: "/events/" + e.slug, target: "_blank" }, "View page"), can("lead") && h("a", { class: "btn", href: `#/events/${id}/people` }, "Registrations")] });
    }
    view.append(heading("Events", h("a", { class: "btn go", href: "#/events/new" }, "Add event")), all.length ? table(["Event", "When", "Registered", ""], [1], all.map(e => openRow(`#/events/${e.id}`, [
      h("td", null, h("b", null, e.title), h("small", null, e.kind)), h("td", { class: "wide" }, e.when),
      h("td", null, e.registration ? (can("lead") ? h("a", { href: `#/events/${e.id}/people` }, e.taken + (e.capacity ? " of " + e.capacity : "")) : e.taken) : "Not needed"),
      h("td", null, h("span", { class: "tag " + (e.published ? e.phase : "draft") }, e.published ? e.phase : "draft"))]))) : nothing("No events yet", "Add the next workshop, talk or hackathon. It stays a draft until you publish it."));
  }
  async function people(view, e) {
    const all = await call("GET", `/admin/events/${e.id}/registrations`), teamed = e.team_max > 1;
    const picked = new Set(), solo = all.filter(p => p.needs_team && p.status !== "cancelled"), reload = () => route();
    const count = s => all.filter(p => p.status === s).length;
    view.append(heading(e.title, h("a", { class: "btn", href: "#/events/" + e.id }, "Edit event"), h("a", { class: "btn", href: "#/door/" + e.id }, "Check people in"), h("button", { type: "button", class: "btn", onclick: () => { const on = all.filter(p => p.status === "confirmed"); copy(on.map(p => p.email).join(", "), `Copied ${plural(on.length, "email")}`); } }, "Copy emails"), h("button", { type: "button", class: "btn", onclick: attempt(() => download(`/admin/events/${e.id}/registrations.csv`, e.slug + ".csv")) }, "Download CSV")),
      h("p", { style: "margin-bottom:16px" }, `${count("confirmed")} confirmed${e.capacity ? " of " + e.capacity : ""}, ${count("waitlisted")} waiting, ${count("cancelled")} cancelled, ${all.filter(p => p.checked_in_at).length} checked in`));
    if (solo.length) {
      const name = h("input", { class: "search", placeholder: "Team name", "aria-label": "Team name" });
      view.append(h("section", { class: "panel", style: "margin-bottom:24px" }, h("h2", null, "Looking for a team"), h("div", { class: "picks" }, solo.map(p => h("label", { class: "pick" }, h("input", { type: "checkbox", onchange: x => (x.target.checked ? picked.add(p.id) : picked.delete(p.id)) }), h("span", null, h("b", null, p.name), `, ${p.department}${p.track ? ", " + p.track : ""}`)))),
        h("div", { class: "row", style: "margin-top:14px" }, name, h("button", { type: "button", class: "btn go", onclick: attempt(async () => { if (picked.size < 2) throw new Error("Tick at least two people."); await call("POST", `/admin/events/${e.id}/match`, { team_name: name.value, registrations: [...picked] }); toast("Team made"); reload(); }) }, "Make a team"))));
    }
    const act = (p, status, label) => h("button", { type: "button", class: "btn small", onclick: attempt(async () => { await call("PATCH", "/admin/registrations/" + p.id, { status }); reload(); }) }, label);
    view.append(all.length ? table([teamed ? "Team" : "Name", "CMS ID", "Status", ""], [1], all.map(p => h("tr", null,
      h("td", null, h("b", null, teamed && p.team_name ? p.team_name : p.name), h("small", null, teamed && p.team_name ? [p.name, ...p.teammates.map(m => m.name)].join(", ") : p.email), p.track && h("small", null, p.track)), h("td", { class: "wide" }, p.reg_no),
      h("td", null, h("span", { class: "tag " + p.status }, p.checked_in_at ? "checked in" : p.status)),
      h("td", { class: "end" }, p.checked_in_at ? h("button", { type: "button", class: "btn small", onclick: attempt(async () => { await call("DELETE", `/admin/registrations/${p.id}/checkin`); reload(); }) }, "Undo check-in") : p.status === "confirmed" ? sure("Cancel", "Sure?", async () => { await call("PATCH", "/admin/registrations/" + p.id, { status: "cancelled" }); reload(); }, "btn small") : act(p, "confirmed", "Give a place"))))) : nothing("Nobody yet", "Registrations show up here as they come in."));
  }

  // ---------- door ----------
  async function door(view, id) {
    const all = (await call("GET", "/admin/events")).filter(e => e.registration && e.phase !== "past");
    if (!all.length) return view.append(heading("Check-in"), nothing("No events to check in", "Upcoming events that need registration show up here."));
    const pick = h("select", null, all.slice().reverse().map(e => h("option", { value: e.id }, e.title))); if (id) pick.value = id;
    const input = h("input", { class: "code", placeholder: "XXXX-XXXX-XXXX", autocomplete: "off", spellcheck: "false", maxlength: 200 }), verdict = h("div", { class: "verdict", role: "status" }, h("p", null, "Scan a ticket or type its code."));
    let busy = false, recent = "", stream = null, timer = 0;
    const check = async code => {
      if (busy || !code) return; busy = true;
      try {
        const r = await call("POST", "/admin/checkin", { code, event_id: Number(pick.value) });
        verdict.className = "verdict ok"; verdict.replaceChildren(h("b", null, r.name), h("p", null, r.team ? `${r.team}, ${plural(r.people, "person", "people")}` : r.department)); navigator.vibrate?.(80);
      } catch (e) { verdict.className = "verdict no"; verdict.replaceChildren(h("b", null, "Not checked in"), h("p", null, e.message)); navigator.vibrate?.([80, 60, 80]); }
      input.value = ""; busy = false;
    };
    const video = h("video", { muted: true, playsinline: true, hidden: true }), canvas = h("canvas");
    const reader = async () => {
      if ("BarcodeDetector" in window && (await BarcodeDetector.getSupportedFormats()).includes("qr_code")) { const d = new BarcodeDetector({ formats: ["qr_code"] }); return async () => (await d.detect(video))[0]?.rawValue; }
      if (!window.jsQR) await new Promise((ok, no) => document.head.append(h("script", { src: "/assets/vendor/jsqr.js", onload: ok, onerror: no })));
      const x = canvas.getContext("2d", { willReadFrequently: true });
      return async () => { const w = canvas.width = 480, hh = canvas.height = Math.round(480 * video.videoHeight / video.videoWidth) || 360; x.drawImage(video, 0, 0, w, hh); return jsQR(x.getImageData(0, 0, w, hh).data, w, hh)?.data; };
    };
    const stop = () => { clearInterval(timer); stream?.getTracks().forEach(t => t.stop()); stream = null; video.hidden = true; cam.textContent = "Scan with the camera"; };
    const cam = h("button", { type: "button", class: "btn go", onclick: async () => {
      if (stream) return stop();
      try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }); } catch (e) { return toast("No camera. Allow access in the browser, or type the code.", true); }
      video.srcObject = stream; video.hidden = false; await video.play(); cam.textContent = "Stop the camera";
      const read = await reader(); let working = false;
      timer = setInterval(async () => {
        if (working || busy || !video.videoWidth) return; working = true;
        try { const code = await read(); if (code && code !== recent) { recent = code; setTimeout(() => { recent = ""; }, 4000); await check(code); } } catch (e) {} working = false;
      }, 200);
    } }, "Scan with the camera");
    leaving = stop;
    view.append(heading("Check-in"), h("div", { class: "door" }, h("div", { class: "form" }, h("div", { class: "field" }, h("label", null, "Event", pick)), video, h("div", { class: "row" }, cam),
      h("form", { class: "field", onsubmit: e => { e.preventDefault(); check(input.value.trim()); } }, h("label", null, "Ticket code", input), h("div", null, h("button", { class: "btn" }, "Check in")))), verdict));
  }

  // ---------- inbox, settings, accounts, activity, me ----------
  async function messages(view) {
    const all = await call("GET", "/admin/messages");
    view.append(heading("Messages"), all.length ? h("div", { class: "form" }, all.map(m => {
      const card = h("article", { class: "panel" }), draw = () => card.replaceChildren(h("div", { class: "bar", style: "margin:0" }, h("h2", null, m.name), h("span", { class: "tag " + m.status }, m.status === "new" ? "new" : "done")), h("p", { class: "soft" }, `${m.topic}, ${stamp(m.created_at)}`), h("p", { class: "quote" }, m.body),
        h("div", { class: "row" }, h("a", { class: "btn small", href: `mailto:${encodeURIComponent(m.email)}?subject=${encodeURIComponent("Re: " + m.topic + " (G.R.I.D)")}` }, "Reply to " + m.email), h("button", { type: "button", class: "btn small", onclick: attempt(async () => { Object.assign(m, await call("PATCH", "/admin/messages/" + m.id, { status: m.status === "new" ? "done" : "new" })); draw(); badge(); }) }, m.status === "new" ? "Mark as done" : "Mark as new"), sure("Delete", "Sure?", async () => { await call("DELETE", "/admin/messages/" + m.id); card.remove(); badge(); }, "btn small bad")));
      draw(); return card;
    })) : nothing("No messages", "What people send from the contact page lands here."));
  }
  async function settings(view) {
    const s = await call("GET", "/admin/settings");
    const form = build([{ title: "Applications", rows: [{ name: "applications_open", label: "Applications are open", type: "check" }, { name: "applications_label", label: "Status line", hint: "Shown on the join banner, like \"Applications close 30 January\"." }] },
      { title: "Society", rows: [[{ name: "contact_email", label: "Contact email", type: "email", optional: true }, { name: "handle", label: "Social handle", optional: true, placeholder: "@" }], { name: "departments", label: "Departments", type: "lines", hint: "One per line. These fill the lists in every form." }] }], s);
    const note = h("p", { class: "form-note", role: "status" });
    view.append(h("div", { class: "edit" }, heading("Settings"), h("form", { class: "form", novalidate: true, onsubmit: async e => { e.preventDefault(); form.mark(); note.textContent = ""; try { await call("PATCH", "/admin/settings", form.read()); dirty = false; toast("Saved"); } catch (err) { form.mark(err.errors); note.className = "form-note bad"; note.textContent = err.message; } } }, form.nodes, h("div", { class: "savebar" }, h("button", { class: "btn go" }, "Save changes"), note))));
  }
  async function accounts(view) {
    const all = await call("GET", "/admin/accounts"), out = h("div");
    const reveal = (email, pw) => out.replaceChildren(h("section", { class: "panel", style: "margin-bottom:24px" }, h("h2", null, "Give this to " + email), h("p", null, "They'll be asked to pick their own when they sign in. You won't see this one again."), h("p", { class: "secret code", style: "margin:14px 0" }, pw), h("button", { type: "button", class: "btn", onclick: () => copy(pw, "Copied") }, "Copy password")));
    const roles = [["editor", "Editor: events and content"], ["lead", "Lead: also applications and check-in"], ["president", "President: everything"]];
    const form = build([{ title: "Give someone access", rows: [[{ name: "name", label: "Name", required: true }, { name: "email", label: "Email", type: "email", required: true }], { name: "role", label: "Role", type: "select", options: roles }] }]);
    const rows = h("div"), draw = () => rows.replaceChildren(table(["Person", "Role", "Last signed in", ""], [2], all.map(a => h("tr", null, h("td", null, h("b", null, a.name), h("small", null, a.email)), h("td", null, (() => { const s = h("select", { class: "search", style: "min-width:0", "aria-label": "Role for " + a.name, onchange: attempt(async () => { try { Object.assign(a, await call("PATCH", "/admin/accounts/" + a.id, { role: s.value })); toast("Saved"); } finally { draw(); } }) }, roles.map(([v]) => h("option", { value: v }, v))); s.value = a.role; return s; })()), h("td", { class: "wide" }, a.last_login ? stamp(a.last_login) : "Never"),
      h("td", { class: "end" }, h("div", { class: "row", style: "justify-content:flex-end" }, a.id !== me.id && [h("button", { type: "button", class: "btn small", onclick: attempt(async () => { Object.assign(a, await call("PATCH", "/admin/accounts/" + a.id, { active: !a.active })); draw(); }) }, a.active ? "Turn off" : "Turn on"), sure("Reset password", "Sure?", async () => reveal(a.email, (await call("POST", `/admin/accounts/${a.id}/reset`)).temporary_password), "btn small"), sure("Delete", "Sure?", async () => { await call("DELETE", "/admin/accounts/" + a.id); all.splice(all.indexOf(a), 1); draw(); }, "btn small bad")]))))));
    draw();
    view.append(heading("Admin accounts"), out, rows, h("div", { class: "edit", style: "margin-top:24px" }, h("form", { class: "form", novalidate: true, onsubmit: async e => { e.preventDefault(); form.mark(); try { const r = await call("POST", "/admin/accounts", form.read()); all.push(r); draw(); reveal(r.email, r.temporary_password); e.target.reset(); dirty = false; scrollTo({ top: 0 }); } catch (err) { form.mark(err.errors); toast(err.message, true); } } }, form.nodes, h("div", null, h("button", { class: "btn go" }, "Create account")))));
  }
  async function activity(view) {
    const list = h("ul", { class: "feed" }), more = h("button", { type: "button", class: "btn", onclick: attempt(async () => page()) }, "Show older");
    let last = null;
    const page = async () => { const rows = await call("GET", "/admin/activity" + (last ? "?before=" + last : "")); list.append(...rows.map(feedLine)); last = rows.at(-1)?.id; more.hidden = rows.length < 100; };
    await page();
    view.append(heading("Activity"), h("p", { class: "soft", style: "margin-bottom:16px" }, "Every change made in the admin area, and who made it."), h("section", { class: "panel" }, list), h("p", { style: "margin-top:16px" }, more));
  }
  function passwordForm(done) {
    const cur = h("input", { type: "password", autocomplete: "current-password", required: true }), next = h("input", { type: "password", autocomplete: "new-password", required: true }), note = h("p", { class: "form-note bad", role: "status" });
    return h("form", { class: "form", novalidate: true, onsubmit: async e => { e.preventDefault(); note.textContent = ""; try { await call("POST", "/auth/password", { current: cur.value, new: next.value }); done(); } catch (err) { note.textContent = err.errors ? Object.values(err.errors)[0] : err.message; } } },
      h("div", { class: "field" }, h("label", null, "Current password", cur)), h("div", { class: "field" }, h("label", null, "New password", next), h("span", { class: "hint" }, "At least 12 characters. A few random words work well.")), h("div", null, h("button", { class: "btn go" }, "Change password")), note);
  }
  async function account(view) {
    view.append(heading("Your account"), h("div", { class: "edit" }, h("section", { class: "panel" }, h("p", { style: "margin-bottom:16px" }, `${me.name}, ${me.email}, ${me.role}`), passwordForm(() => { toast("Password changed. Other devices are signed out."); route(); }))));
  }

  // ---------- frame and routing ----------
  const PAGES = [
    ["", "Overview", "editor", overview], ["applications", "Applications", "lead", applications], ["events", "Events", "editor", events], ["door", "Check-in", "lead", door], ["messages", "Messages", "lead", messages], null,
    ...Object.entries(TYPES).map(([k, t]) => [k, t.title, "editor", (v, id) => (id ? typeEdit(k, id, v) : typeList(k, v))]), null,
    ["settings", "Settings", "president", settings], ["accounts", "Admin accounts", "president", accounts], ["activity", "Activity", "president", activity], ["me", "Your account", "editor", account, true],
  ];
  let counts = {};
  async function badge() {
    if (!can("lead")) return;
    try { const o = await call("GET", "/admin/overview"); counts = { applications: o.applications.status.new, messages: o.messages }; } catch (e) { return; }
    app.querySelectorAll(".side [data-page]").forEach(a => { a.querySelector(".n")?.remove(); const n = counts[a.dataset.page]; if (n) a.append(h("span", { class: "n" }, n)); });
  }
  let drawn = 0, here = "";
  async function route() {
    if (!me) return;
    if (dirty && location.hash !== here) { if (!confirm("Leave without saving your changes?")) { history.replaceState(null, "", here || "#/"); return; } }
    dirty = false; here = location.hash; leaving?.(); leaving = null;
    const [name = "", id, sub] = location.hash.replace(/^#\/?/, "").split("/"), page = PAGES.find(p => p && p[0] === name) || PAGES[0], mine = ++drawn;
    let shell = app.querySelector(".shell");
    if (!shell) {
      const side = h("aside", { class: "side", "aria-label": "Admin menu" }, h("a", { href: "#/", "aria-label": "Overview" }, logo()), h("button", { type: "button", class: "side-toggle", onclick: () => side.classList.toggle("open") }, "Menu"),
        h("nav", { "aria-label": "Admin" }, PAGES.map((p, i) => (p ? can(p[2]) && !p[4] && h("a", { href: "#/" + p[0], "data-page": p[0] }, p[1]) : (i < 6 || can("president")) && h("hr")))),
        h("div", { class: "me" }, h("p", null, h("b", null, me.name)), h("p", { class: "soft" }, me.role), h("p", { class: "row" }, h("a", { href: "/" }, "View site"), h("a", { href: "#/me" }, "Account")), h("p", { class: "row" }, h("button", { type: "button", class: "link", onclick: GRID.switchTheme }, "Theme"), h("button", { type: "button", class: "link", onclick: attempt(async () => { await call("POST", "/auth/logout"); me = null; gate(); }) }, "Sign out"))));
      shell = h("div", { class: "shell" }, side, h("main", { class: "view", id: "view" })); app.replaceChildren(shell); badge();
    }
    shell.querySelector(".side").classList.remove("open");
    shell.querySelectorAll("[data-page]").forEach(a => (a.dataset.page === page[0] ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
    document.title = page[1] + " | G.R.I.D admin";
    const view = h("div");
    try { if (!can(page[2])) throw new Error("Your role can't open this page."); await page[3](view, id && decodeURIComponent(id), sub); } catch (e) { if (!me) return; view.replaceChildren(nothing("That didn't load", e.message, h("button", { type: "button", class: "btn", onclick: route }, "Try again"))); }
    if (mine !== drawn || !me) return;   // a newer page was opened while this one was loading
    shell.querySelector("#view").replaceChildren(...view.childNodes); scrollTo(0, 0);
  }

  // ---------- setup and sign-in ----------
  const card = (...kids) => { app.replaceChildren(h("main", { class: "gate" }, h("div", { class: "sheet pad" }, logo(), ...kids))); app.querySelector("input")?.focus(); };
  function gateForm(fields, button, send) {
    const note = h("p", { class: "form-note bad", role: "status" }), go = h("button", { class: "btn go" }, button);
    const inputs = fields.map(f => h("input", { name: f.name, type: f.type || "text", autocomplete: f.auto, required: true }));
    const el = h("form", { class: "form", novalidate: true, onsubmit: async e => {
      e.preventDefault(); go.disabled = true; note.textContent = "";
      const r = await GRID.api("POST", send, Object.fromEntries(inputs.map(i => [i.name, i.type === "password" ? i.value : i.value.trim()])));
      go.disabled = false;
      if (!r.ok) { note.textContent = r.data.errors ? "" : r.message; return GRID.showErrors(el, r.data.errors); }
      start();
    } }, fields.map((f, i) => h("div", { class: "field" }, h("label", null, f.label, inputs[i]), f.hint && h("span", { class: "hint" }, f.hint))), h("div", null, go), note);
    return el;
  }
  const SETUP = [{ name: "token", label: "Owner token", type: "password", auto: "off", hint: "The ADMIN_TOKEN value from the site's environment variables." }, { name: "name", label: "Your name", auto: "name" }, { name: "email", label: "Your email", type: "email", auto: "username" }, { name: "password", label: "New password", type: "password", auto: "new-password", hint: "At least 12 characters. A few random words work well." }];
  async function gate(lost) {
    const step = (await GRID.api("GET", "/auth/setup")).data.step;
    if (step === "database") return card(h("h1", null, "Connect the database"), h("p", null, "Set DATABASE_URL to your Supabase transaction pooler string (port 6543), then redeploy. The steps are in the README."));
    if (step === "token") return card(h("h1", null, "Set an owner token"), h("p", null, "Add ADMIN_TOKEN to the environment variables, with 32 or more random characters, then redeploy. It lets you create the first account here."));
    if (step === "account") return card(h("h1", null, "First-time setup"), h("p", null, "This creates the tables and the president's account."), gateForm(SETUP, "Set up the site", "/auth/setup"));
    if (lost) return card(h("h1", null, "Reset a password"), h("p", null, "If you run the site's hosting, use the owner token. Otherwise ask the president to reset it for you."), gateForm(SETUP, "Set new password", "/auth/setup"), h("p", { style: "margin-top:16px" }, h("button", { type: "button", class: "link", onclick: () => gate() }, "Back to sign in")));
    card(h("h1", null, "Sign in"), h("p", null, "For G.R.I.D's president, leads and editors."), gateForm([{ name: "email", label: "Email", type: "email", auto: "username" }, { name: "password", label: "Password", type: "password", auto: "current-password" }], "Sign in", "/auth/login"), h("p", { class: "row", style: "margin-top:16px" }, h("button", { type: "button", class: "link", onclick: () => gate(true) }, "Forgot your password?"), h("a", { href: "/" }, "Back to the site")));
  }
  async function start() {
    const r = await GRID.api("GET", "/auth/me");
    if (!r.ok) { me = null; return gate(); }
    me = r.data;
    if (me.must_change) return card(h("h1", null, "Pick your password"), h("p", null, "You signed in with a temporary one."), passwordForm(start));
    app.replaceChildren(); route();
  }
  addEventListener("hashchange", route);
  addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });
  start();
})();
