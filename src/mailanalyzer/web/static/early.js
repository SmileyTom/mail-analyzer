/* Runs before the page renders (no defer): applies saved column widths so
   the layout does not jump. Kept tiny; everything else lives in app.js. */
(function () {
  try {
    var w = JSON.parse(localStorage.getItem("ma.cols") || "{}");
    var root = document.documentElement.style;
    if (w.sidebar) root.setProperty("--sidebar-w", w.sidebar + "px");
    if (w.list) root.setProperty("--list-w", w.list + "px");
  } catch (e) { /* storage disabled – use defaults */ }
})();
