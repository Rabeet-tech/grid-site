// The logo, made of cells, running Conway's Game of Life.
(function () {
  "use strict";
  var canvas = document.getElementById("life");
  if (!canvas) return;
  var ctx = canvas.getContext("2d");
  var runBtn = document.getElementById("life-run"), readout = document.getElementById("life-count");
  var calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var LOGO = new Path2D("M0,0H172V60H57V118H113L86,90H172V179H0Z M202,0H345L371,60H202Z M202,90H371L345,120L371,179H318L291,120H253V179H202Z M403,0H461V60H403Z M403,90H461V179H403Z M489,0H660V179H489V90H574L548,118H603V60H489Z");

  var LOST = new Path2D("M0,0H57V60H115V0H172V179H115V118H0Z M244,0H416V179H244Z M301,60H359V118H301Z M488,0H545V60H603V0H660V179H603V118H488Z");
  var WORD = canvas.dataset.word === "404" ? LOST : LOGO;

  // age: 0 empty, 1 born this generation, 2 and up survived
  var cols, rows, cell, width, height, age, next, generation = 0, timer = 0, sweep = Infinity, hover = -1, colors;

  function readColors() {
    var s = getComputedStyle(document.documentElement);
    colors = { ink: s.getPropertyValue("--ink").trim(), orange: s.getPropertyValue("--orange").trim() };
  }

  function layout() {
    var box = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = box.width; height = box.height;
    cell = width >= 1130 ? 12 : width >= 720 ? 8 : 6;
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    cols = Math.ceil(width / cell); rows = Math.floor(height / cell);
    age = new Uint8Array(cols * rows); next = new Uint8Array(cols * rows);
  }

  // Ask, for the middle of every cell, whether it falls inside the real logo outline.
  function plotLogo() {
    age.fill(0); generation = 0;
    var wrap = document.querySelector(".top .brand").getBoundingClientRect().left;
    var left = Math.round(wrap / cell), room = Math.floor((width - 2 * wrap) / cell);
    var unit = 660 / Math.min(88, room), high = Math.round(179 / unit), top = Math.max(1, Math.floor((rows - high) / 2));
    ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
    for (var y = 0; y < high; y++) {
      for (var x = 0; x * unit < 660; x++) {
        var px = (x + .5) * unit, py = (y + .5) * unit, i = (top + y) * cols + left + x;
        if (left + x >= cols) break;
        if (ctx.isPointInPath(WORD, px, py, "evenodd")) age[i] = 2;
        else if (WORD === LOGO && Math.abs(py - 75) < unit * .75 && px > 57 && px < 603) age[i] = 1;   // the orange line
      }
    }
    ctx.restore();
  }

  function draw() {
    ctx.clearRect(0, 0, width, height);
    var gap = cell > 8 ? 1 : .75;
    for (var pass = 0; pass < 2; pass++) {
      ctx.fillStyle = pass ? colors.orange : colors.ink;
      for (var i = 0; i < age.length; i++) {
        if (!age[i] || (age[i] === 1) !== !!pass) continue;
        var x = i % cols;
        if (x > sweep) continue;
        ctx.fillRect(x * cell + gap, Math.floor(i / cols) * cell + gap, cell - gap, cell - gap);
      }
    }
    if (hover >= 0) {
      ctx.strokeStyle = colors.orange; ctx.lineWidth = 2;
      ctx.strokeRect((hover % cols) * cell + 1, Math.floor(hover / cols) * cell + 1, cell - 1, cell - 1);
    }
  }

  function count() {
    var alive = 0;
    for (var i = 0; i < age.length; i++) if (age[i]) alive++;
    readout.textContent = "gen " + generation + ", " + alive + " alive";
    return alive;
  }

  // Conway's rules, on a surface whose edges join up.
  function step() {
    for (var y = 0; y < rows; y++) {
      var up = ((y + rows - 1) % rows) * cols, mid = y * cols, down = ((y + 1) % rows) * cols;
      for (var x = 0; x < cols; x++) {
        var l = (x + cols - 1) % cols, r = (x + 1) % cols;
        var n = !!age[up + l] + !!age[up + x] + !!age[up + r] + !!age[mid + l] + !!age[mid + r] + !!age[down + l] + !!age[down + x] + !!age[down + r];
        var now = age[mid + x];
        next[mid + x] = now ? (n === 2 || n === 3 ? 2 : 0) : (n === 3 ? 1 : 0);
      }
    }
    var t = age; age = next; next = t;
    generation++;
    if (!count()) stop();
    draw();
  }

  function stop() { clearInterval(timer); timer = 0; runBtn.textContent = "Run"; }
  function run() { finishSweep(); timer = setInterval(step, calm ? 400 : 90); runBtn.textContent = "Pause"; }
  function finishSweep() { sweep = Infinity; }

  runBtn.addEventListener("click", function () { timer ? stop() : run(); });
  document.getElementById("life-step").addEventListener("click", function () { stop(); finishSweep(); step(); });
  document.getElementById("life-reset").addEventListener("click", function () { stop(); plotLogo(); count(); plotIn(); });
  document.getElementById("life-glider").addEventListener("click", function () {
    finishSweep();
    var x0 = Math.floor(Math.random() * (cols - 6)), y0 = Math.floor(Math.random() * (rows - 6));
    [[1, 0], [2, 1], [0, 2], [1, 2], [2, 2]].forEach(function (p) { age[(y0 + p[1]) * cols + x0 + p[0]] = 1; });
    count(); draw();
    if (!timer) run();
  });

  // Draw with the mouse, a pen or a finger.
  var pen = 0, last = -1;
  function at(e) {
    var b = canvas.getBoundingClientRect(), x = Math.floor((e.clientX - b.left) / cell), y = Math.floor((e.clientY - b.top) / cell);
    return x < 0 || y < 0 || x >= cols || y >= rows ? -1 : y * cols + x;
  }
  function mark(i) {
    if (i < 0) return;
    if (last >= 0) {   // fill the cells a fast drag skipped
      var x0 = last % cols, y0 = Math.floor(last / cols), dx = i % cols - x0, dy = Math.floor(i / cols) - y0, n = Math.max(Math.abs(dx), Math.abs(dy));
      for (var k = 1; k <= n; k++) age[Math.round(y0 + dy * k / n) * cols + Math.round(x0 + dx * k / n)] = pen;
    }
    age[i] = pen; last = i;
  }
  canvas.addEventListener("pointerdown", function (e) {
    if (e.button) return;
    finishSweep();
    var i = at(e); if (i < 0) return;
    pen = age[i] ? 0 : 1; last = -1; mark(i); drawing = true;
    canvas.setPointerCapture(e.pointerId); count(); draw();
  });
  var drawing = false;
  canvas.addEventListener("pointermove", function (e) {
    var i = at(e);
    if (drawing) { mark(i); count(); }
    if (i !== hover || drawing) { hover = e.pointerType === "mouse" ? i : -1; draw(); }
  });
  ["pointerup", "pointercancel"].forEach(function (n) { canvas.addEventListener(n, function () { drawing = false; }); });
  canvas.addEventListener("pointerleave", function () { hover = -1; draw(); });

  // On arrival the logo is plotted once, left to right.
  function plotIn() {
    if (calm) { finishSweep(); return draw(); }
    var began = performance.now();
    sweep = 0;
    requestAnimationFrame(function frame(t) {
      if (sweep === Infinity) return;
      sweep = (t - began) / 900 * cols;
      if (sweep >= cols) sweep = Infinity;
      draw();
      if (sweep !== Infinity) requestAnimationFrame(frame);
    });
  }

  function start(animate) { stop(); readColors(); layout(); plotLogo(); count(); animate ? plotIn() : draw(); }
  var lastWidth = window.innerWidth;
  window.addEventListener("resize", function () { if (window.innerWidth !== lastWidth) { lastWidth = window.innerWidth; start(false); } });
  document.addEventListener("visibilitychange", function () { if (document.hidden && timer) stop(); });
  document.addEventListener("grid:theme", function () { readColors(); draw(); });
  start(true);
})();
