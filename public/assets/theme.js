// Runs before first paint so nobody sees the wrong theme flash by.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("grid-theme"); } catch (e) {}
  if (saved !== "dark" && saved !== "light") saved = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = saved;
  document.documentElement.classList.add("js");
})();
