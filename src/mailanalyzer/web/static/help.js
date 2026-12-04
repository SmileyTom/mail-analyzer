// Help center: search over all pages. The index is loaded on first use and kept.
(function () {
  "use strict";
  const q = document.getElementById("help-q");
  const box = document.getElementById("help-results");
  if (!q || !box) return;
  let index = null, loading = null, active = -1;

  const norm = (s) => (s || "").toLowerCase().replace(/ß/g, "ss").normalize("NFD").replace(/[̀-ͯ]/g, "");

  function load() {
    if (index) return Promise.resolve(index);
    if (!loading) {
      loading = fetch(q.dataset.index, { credentials: "same-origin" }).then((r) => r.json()).then((items) => {
        index = items.map((it) => Object.assign(it, {
          _t: norm(it.t), _k: norm((it.k || []).join(" ")), _h: it.h.map(([a, t]) => [a, t, norm(t)]),
          _s: norm(it.sum), _x: norm(it.x),
        }));
        return index;
      });
    }
    return loading;
  }

  function score(it, terms) {
    let total = 0, anchor = null;
    for (const term of terms) {
      let s = 0;
      if (it._t.startsWith(term)) s += 16; else if (it._t.includes(term)) s += 10;
      if (it._k.includes(term)) s += 6;
      const h = it._h.find((x) => x[2].includes(term));
      if (h) { s += 4; anchor = anchor || h[0]; }
      if (it._s.includes(term)) s += 3;
      if (it._x.includes(term)) s += 1;
      if (!s) return [0, null];          // every word has to occur somewhere
      total += s;
    }
    const all = terms.length > 1 && it._h.find((x) => terms.every((term) => x[2].includes(term)));
    if (all) { total += 8; anchor = all[0]; }     // one heading holds every word: the best place to land
    return [total, anchor];
  }

  function snippet(it, term) {
    const i = it._x.indexOf(term);
    if (i < 0) return it.sum;
    const start = Math.max(0, i - 50);
    return (start ? "… " : "") + it.x.slice(start, i + 110).trim() + " …";
  }

  function show(list, terms) {
    box.replaceChildren();
    active = -1;
    if (!list.length) {
      const p = document.createElement("p");
      p.className = "muted none";
      p.textContent = q.dataset.none;
      box.append(p);
    }
    for (const [it, anchor] of list) {
      const a = document.createElement("a");
      a.href = "/help/" + it.id + (anchor ? "#" + anchor : "");
      const head = document.createElement("strong");
      head.textContent = it.t;
      const sec = document.createElement("span");
      sec.className = "muted sec";
      sec.textContent = it.s + (anchor ? " › " + it.h.find((x) => x[0] === anchor)[1] : "");
      const text = document.createElement("span");
      text.className = "muted";
      text.textContent = snippet(it, terms[0]);
      a.append(head, sec, text);
      box.append(a);
    }
    box.hidden = false;
  }

  function search() {
    const terms = norm(q.value).split(/\s+/).filter((t) => t.length > 1);
    if (!terms.length) { box.hidden = true; return; }
    load().then((items) => {
      const hits = [];
      for (const it of items) {
        const [s, anchor] = score(it, terms);
        if (s) hits.push([s, it, anchor]);
      }
      hits.sort((a, b) => b[0] - a[0]);
      show(hits.slice(0, 12).map((h) => [h[1], h[2]]), terms);
    }).catch(() => { box.hidden = true; });
  }

  let timer = 0;
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 120); });
  q.addEventListener("focus", () => { load().catch(() => {}); if (q.value.trim()) search(); });
  q.addEventListener("keydown", (ev) => {
    const links = [...box.querySelectorAll("a")];
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      if (!links.length) return;
      ev.preventDefault();
      active = (active + (ev.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
      links.forEach((l, i) => l.classList.toggle("sel", i === active));
      links[active].scrollIntoView({ block: "nearest" });
    } else if (ev.key === "Enter") {
      const target = links[Math.max(active, 0)];
      if (target) { ev.preventDefault(); window.location.href = target.href; }
    } else if (ev.key === "Escape") {
      q.value = ""; box.hidden = true;
    }
  });
  document.addEventListener("click", (ev) => { if (!ev.target.closest(".help-search")) box.hidden = true; });
  // "/" jumps into the help search here, as it does into the mail search elsewhere
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "/" && !ev.target.closest("input, textarea, select, [contenteditable]")) {
      ev.preventDefault(); q.focus(); q.select();
    }
  });
  // open the section of the page an anchor points to, and the folded part around it
  function reveal() {
    let el = null;
    try { el = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1))); }
    catch (e) { el = null; }       // a broken "%" in the address is no reason for an error
    const d = el && el.closest("details");
    if (d) d.open = true;
  }
  window.addEventListener("hashchange", reveal);
  reveal();
})();
