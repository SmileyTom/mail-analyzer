// mail-analyzer: passkey login/registration (WebAuthn)
// on the security page. No inline scripts (CSP script-src 'self').
(function () {
  "use strict";

  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Passkeys werden von diesem Browser nicht unterstützt.": "This browser does not support passkeys.",
    "Warte auf Passkey …": "Waiting for passkey …",
    "Abgebrochen.": "Cancelled.",
    "Fehlgeschlagen": "Failed",
    "Passkeys gehen nur, wenn die App über ihren Namen mit https geöffnet ist – nicht über eine IP-Adresse.":
      "Passkeys only work when the app is opened by its name over https – not by an IP address.",
    "Passkey hinzugefügt.": "Passkey added.",
    "In dieser App-Ansicht gehen Passkeys nicht – nimm den Einmalcode oder öffne mail-analyzer direkt im Browser.":
      "Passkeys do not work in this in-app view – use the one-time code or open mail-analyzer directly in your browser.",
  };
  function T(t) { return (LANG === "en" && EN[t]) || t; }
  // the Home Assistant app: a passkey is refused there at once (NotAllowedError) – say why (SR7 C7)
  const HA_APP = /Home Assistant\//.test(navigator.userAgent);
  function failed(e) {
    if (e.name === "NotAllowedError" && HA_APP) {
      return T("In dieser App-Ansicht gehen Passkeys nicht – nimm den Einmalcode oder öffne mail-analyzer direkt im Browser.");
    }
    // the browser refuses a passkey for a page opened by its IP address or without https
    if (e.name === "SecurityError") return T("Passkeys gehen nur, wenn die App über ihren Namen mit https geöffnet ist – nicht über eine IP-Adresse.");
    return e.name === "NotAllowedError" ? T("Abgebrochen.") : T("Fehlgeschlagen") + ": " + e.message;
  }

  function b64urlToBuf(s) {
    s = s.replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) s += "=";
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }
  function bufToB64url(buf) {
    const bytes = new Uint8Array(buf);
    let bin = "";
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function creationOptions(o) {
    o.challenge = b64urlToBuf(o.challenge);
    o.user.id = b64urlToBuf(o.user.id);
    (o.excludeCredentials || []).forEach(function (c) { c.id = b64urlToBuf(c.id); });
    return o;
  }
  function requestOptions(o) {
    o.challenge = b64urlToBuf(o.challenge);
    (o.allowCredentials || []).forEach(function (c) { c.id = b64urlToBuf(c.id); });
    // PRF: the salt of the key ring, so a passkey can also open the encryption keys
    const prf = o.extensions && o.extensions.prf;
    if (prf && prf.eval && typeof prf.eval.first === "string") prf.eval.first = b64urlToBuf(prf.eval.first);
    return o;
  }
  function extensionResults(cred) {
    const ext = cred.getClientExtensionResults ? cred.getClientExtensionResults() : {};
    const out = {};
    Object.keys(ext || {}).forEach(function (k) { out[k] = ext[k]; });
    if (ext && ext.prf) {
      const prf = { enabled: ext.prf.enabled };
      if (ext.prf.results && ext.prf.results.first) prf.results = { first: bufToB64url(ext.prf.results.first) };
      out.prf = prf;
    }
    return out;
  }
  function credentialJSON(cred) {
    const r = cred.response;
    const out = {
      id: cred.id, rawId: bufToB64url(cred.rawId), type: cred.type,
      clientExtensionResults: extensionResults(cred),
      response: { clientDataJSON: bufToB64url(r.clientDataJSON) },
    };
    if (cred.authenticatorAttachment) out.authenticatorAttachment = cred.authenticatorAttachment;
    if (r.attestationObject) {
      out.response.attestationObject = bufToB64url(r.attestationObject);
      if (r.getTransports) out.response.transports = r.getTransports();
    } else {
      out.response.authenticatorData = bufToB64url(r.authenticatorData);
      out.response.signature = bufToB64url(r.signature);
      if (r.userHandle) out.response.userHandle = bufToB64url(r.userHandle);
    }
    return out;
  }

  async function post(url, body) {
    const res = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && data.reauth) { window.location.href = data.reauth; throw new Error("reauth"); }
    if (!res.ok) throw new Error(data.error || data.detail || ("HTTP " + res.status));
    return data;
  }

  function say(box, text) {
    const m = box.querySelector(".passkey-msg");
    if (m) { m.hidden = false; m.textContent = text; }
  }

  // ------------------------------------------------------------- login
  const login = document.querySelector(".passkey-login");
  if (login) {
    const go = login.querySelector(".passkey-go");
    async function run() {
      if (!window.PublicKeyCredential) { say(login, T("Passkeys werden von diesem Browser nicht unterstützt.")); return; }
      say(login, T("Warte auf Passkey …"));
      try {
        const opts = await post(login.dataset.options || "/login/passkey/options");
        const cred = await navigator.credentials.get({ publicKey: requestOptions(opts) });
        const r = await post(login.dataset.verify || "/login/passkey", {
          credential: credentialJSON(cred), next: login.dataset.next, reauth: login.dataset.reauth,
        });
        window.location.href = r.next;
      } catch (e) {
        if (e.message === "reauth") return;
        say(login, failed(e));
      }
    }
    go.addEventListener("click", run);
    if (!login.dataset.options && !document.querySelector(".login-step form")) go.focus();
  }

  // ------------------------------------------------------ registration
  const reg = document.querySelector(".passkey-register");
  if (reg) {
    reg.querySelector(".passkey-add").addEventListener("click", async function () {
      if (!window.PublicKeyCredential) { say(reg, T("Passkeys werden von diesem Browser nicht unterstützt.")); return; }
      say(reg, T("Warte auf Passkey …"));
      try {
        const opts = await post(reg.dataset.options || "/settings/security/passkey/options");
        const cred = await navigator.credentials.create({ publicKey: creationOptions(opts) });
        await post(reg.dataset.verify || "/settings/security/passkey", {
          credential: credentialJSON(cred), name: reg.querySelector(".passkey-name").value,
        });
        say(reg, T("Passkey hinzugefügt."));
        window.location.href = reg.dataset.next || "/settings/security?saved=1#passkeys";
      } catch (e) {
        if (e.message === "reauth") return;
        say(reg, failed(e));
      }
    });
  }
})();
