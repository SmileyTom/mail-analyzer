// Explanations on hover, focus or tap: a short text, a small diagram and a link into the help.
// Loaded only when explanations are switched on; the texts are fetched on first use.
(function () {
  "use strict";
  const me = document.currentScript;
  if (!me || !document.documentElement.classList.contains("explain")) return;
  let terms = null, loading = null, pop = null, current = null, showT = 0, hideT = 0, pointer = "mouse";

  function load() {
    if (terms) return Promise.resolve(terms);
    if (!loading) {
      loading = fetch(me.dataset.terms, { credentials: "same-origin" })
        .then((r) => r.json()).then((t) => (terms = t))
        .catch((e) => { loading = null; throw e; });
    }
    return loading;
  }

  function build() {
    pop = document.createElement("div");
    pop.className = "help-pop";
    pop.id = "help-pop";
    pop.setAttribute("role", "tooltip");
    pop.hidden = true;
    pop.addEventListener("mouseenter", () => clearTimeout(hideT));
    pop.addEventListener("mouseleave", laterHide);
    document.body.append(pop);
  }

  function render(el, t) {
    pop.replaceChildren();
    const title = document.createElement("strong");
    title.className = "pop-title";
    title.textContent = t.title;
    pop.append(title);
    if (t.svg) {                       // our own diagram files, cleaned on the server
      const fig = document.createElement("div");
      fig.className = "pop-fig";
      fig.innerHTML = t.svg;
      pop.append(fig);
    }
    const text = document.createElement("p");
    text.textContent = t.text;
    pop.append(text);
    const r = el.dataset.helpR;
    if (r && t.results && t.results[r]) {
      const p = document.createElement("p");
      p.className = "pop-result";
      const pill = document.createElement("span");
      if (/^(red|yellow|green|grey)$/.test(r)) pill.className = "light l-" + r;     // the traffic light itself
      else { pill.className = "st s-" + r; pill.textContent = r; }
      p.append(pill, " ", t.results[r]);
      pop.append(p);
    }
    if (t.more) {
      const a = document.createElement("a");
      a.className = "pop-more";
      a.href = t.more;
      a.textContent = me.dataset.more + " →";
      pop.append(a);
    }
  }

  function place(el) {
    const r = el.getBoundingClientRect();
    const w = pop.offsetWidth, h = pop.offsetHeight;
    let top = r.bottom + 8;
    if (top + h > window.innerHeight - 8 && r.top - h - 8 > 8) top = r.top - h - 8;
    const left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
    pop.style.top = (top + window.scrollY) + "px";
    pop.style.left = (left + window.scrollX) + "px";
  }

  function show(el) {
    clearTimeout(hideT);
    load().then((all) => {
      const t = all[el.dataset.help];
      if (!t || !document.contains(el)) return;
      if (!pop) build();
      if (current && current !== el) current.removeAttribute("aria-describedby");
      current = el;
      render(el, t);
      pop.hidden = false;
      place(el);
      el.setAttribute("aria-describedby", "help-pop");
    }).catch(() => {});
  }

  function hide() {
    clearTimeout(showT);
    if (pop) pop.hidden = true;
    if (current) current.removeAttribute("aria-describedby");
    current = null;
  }
  function laterHide() { clearTimeout(hideT); hideT = setTimeout(hide, 250); }

  const marked = (ev) => (ev.target.closest ? ev.target.closest("[data-help]") : null);

  document.addEventListener("pointerdown", (ev) => { pointer = ev.pointerType || "mouse"; }, true);
  document.addEventListener("mouseover", (ev) => {
    const el = marked(ev);
    if (!el || pointer === "touch") return;
    if (el === current) { clearTimeout(hideT); return; }
    clearTimeout(showT);
    showT = setTimeout(() => show(el), 300);
  });
  document.addEventListener("mouseout", (ev) => {
    const el = marked(ev);
    if (!el || el.contains(ev.relatedTarget)) return;
    clearTimeout(showT);
    if (el === current) laterHide();
  });
  document.addEventListener("focusin", (ev) => {
    const el = marked(ev);
    if (el && pointer !== "touch") show(el);
    else if (!el && current && !(pop && pop.contains(ev.target))) hide();
  });
  // on a touch screen the first tap explains; a second tap on a "?" follows the link
  document.addEventListener("click", (ev) => {
    const el = marked(ev);
    if (el && pointer === "touch" && el !== current) { ev.preventDefault(); ev.stopPropagation(); show(el); return; }
    if (!el && current && !(pop && pop.contains(ev.target))) hide();
  }, true);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && current) hide();
  });
  window.addEventListener("resize", hide);
  document.addEventListener("scroll", () => { if (current) hide(); }, true);
})();
