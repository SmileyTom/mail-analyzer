// mail-analyzer: the app's one dialog (markup in base.html) – question, text field or both.
// Used instead of the browser's own alert, confirm and prompt (tests/test_dialogs.py).
//
//   maAsk({ title, text, ok, danger, extra, value, check }) → null when cancelled,
//   { extra: true } for the extra button, else { ok: true, value }.
//   body: a DOM node shown below the text. ok may be missing: then there is only "Cancel".
//   onExtra(): the extra button does this instead of closing; it returns the button's new text.
//   value: shows the text field with this content. check(value): called on OK; a text it
//   returns (also as a promise) is shown as an error and the dialog stays open.
//
// Forms with class "ask-confirm" and links with data-confirm ask before they act:
//   data-confirm         "Question? Explanation." – the question becomes the title
//   data-confirm-ok      text of the button; default: that of the button clicked
//   data-confirm-danger  the action cannot be taken back; default: a .danger button clicked
(function () {
  "use strict";

  window.maAsk = function (opts) {
    const dlg = document.querySelector(".fm-dialog");
    if (!dlg || dlg.open) return Promise.resolve(null);
    const $ = function (sel) { return dlg.querySelector(sel); };
    return new Promise(function (resolve) {
      const text = $(".fm-text"), body = $(".fm-body"), input = $(".fm-name"), err = $(".fm-error");
      const ok = $(".fm-ok"), extra = $(".fm-extra"), cancel = $(".fm-cancel");
      $(".fm-title").textContent = opts.title;
      text.textContent = opts.text || "";
      text.hidden = !opts.text;
      body.textContent = "";
      if (opts.body) body.appendChild(opts.body);
      input.hidden = opts.value === undefined;
      input.value = opts.value || "";
      input.oninput = function () { err.hidden = true; };
      err.hidden = true;
      ok.hidden = !opts.ok;
      ok.textContent = opts.ok || "";
      ok.className = "fm-ok " + (opts.danger ? "danger" : "primary");
      ok.disabled = false;
      extra.hidden = !opts.extra;
      extra.textContent = opts.extra || "";
      let done = false;
      const finish = function (v) {
        if (done) return;
        done = true;
        if (dlg.open) dlg.close();
        resolve(v);
      };
      $(".fm-form").onsubmit = async function (ev) {
        ev.preventDefault();
        if (ok.disabled || ok.hidden) return;
        const value = input.value.trim();
        if (opts.check) {
          ok.disabled = true;
          let problem;
          try { problem = await opts.check(value); }
          catch (e) { problem = e.message || String(e); }
          ok.disabled = false;
          if (done) return;
          if (problem) { err.textContent = problem; err.hidden = false; if (!input.hidden) input.focus(); return; }
        }
        finish({ ok: true, value: value });
      };
      extra.onclick = async function () {
        if (opts.onExtra) extra.textContent = await opts.onExtra(); else finish({ extra: true });
      };
      cancel.onclick = function () { finish(null); };
      // the event comes late: by then the next question may already be open
      dlg.onclose = function () { if (!dlg.open) finish(null); };
      dlg.showModal();
      // Enter must not delete anything by accident
      if (!input.hidden) { input.focus(); input.select(); } else (opts.danger || ok.hidden ? cancel : ok).focus();
    });
  };

  function askFor(el, button) {
    const full = el.dataset.confirm, cut = full.indexOf("?") + 1;
    return window.maAsk({
      title: cut ? full.slice(0, cut) : full,
      text: cut ? full.slice(cut).trim() : "",
      ok: el.dataset.confirmOk || (button && button.textContent.trim()) || "OK",
      danger: el.dataset.confirmDanger !== undefined || !!(button && button.classList.contains("danger")),
    });
  }

  document.addEventListener("submit", async function (ev) {
    const form = ev.target;
    if (ev.defaultPrevented || !form.matches("form.ask-confirm")) return;
    if (form.dataset.confirmed) { delete form.dataset.confirmed; return; }
    // a form with several buttons: the harmless ones say so and act at once
    if (ev.submitter && ev.submitter.dataset.noConfirm !== undefined) return;
    ev.preventDefault();
    const button = ev.submitter || form.querySelector("button[type=submit]");
    if (!await askFor(form, button)) return;
    form.dataset.confirmed = "1";
    form.requestSubmit(button);       // with the button: its name and value belong to the form
    delete form.dataset.confirmed;
  });

  document.addEventListener("click", async function (ev) {
    const a = ev.target.closest && ev.target.closest("a[data-confirm]");
    if (!a) return;
    if (a.dataset.confirmed) { delete a.dataset.confirmed; return; }
    ev.preventDefault();
    if (!await askFor(a, null)) return;
    a.dataset.confirmed = "1";
    a.click();
    delete a.dataset.confirmed;
  });
})();
