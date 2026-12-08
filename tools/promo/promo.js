/* The promo video's timeline. Every animation is created paused; promo.seek(t)
   sets all of them to one point in time, so tools/promo_video.py can take the
   frames one by one and always gets the same picture for the same time.

   window.PROMO (set by the script before this file runs):
     lang    "en" | "de"
     cut     "full" | "short"
     assets  folder with <lang>/<name>.png, the pictures of the app
     boxes   where the parts a scene zooms to are in each picture
     holds   {scene id: seconds} – extra time at the end of a scene (voice-over)
     calm    true: the background stands still (smaller files for the animated picture) */
"use strict";

const P = Object.assign({ lang: "en", cut: "full", assets: "assets", boxes: {}, holds: {} }, window.PROMO || {});
const DE = P.lang === "de";

// scene, seconds it is written for, speed (below 1: faster), variant
const CUTS = {
  full: [["hook", 5, 1], ["logo", 4, 1], ["light", 9.2, 1], ["hood", 8, 1], ["readonly", 5.6, 1], ["contacts", 5.6, 1],
         ["ai", 7, 1], ["crypto", 5.2, 1], ["themes", 4.6, 1], ["tour", 4.8, 1], ["end", 7.6, 1]],
  short: [["hook", 5, 0.72], ["light", 9.2, 0.78], ["hood", 8, 0.66], ["themes", 4.6, 0.85], ["end", 4.6, 1, "short"]],
};

// the app's themes the "themes" scene switches through – the same list as THEMES in promo_video.py
const THEMES = [["Rainbow", "Regenbogen", "linear-gradient(90deg,#ff3b30,#ffd60a,#34c759,#0a84ff,#bf5af2)"],
                ["Standard", "Standard", "#0a64d8"], ["Graphite", "Graphit", "#8e8e98"], ["Blue", "Blau", "#0a84ff"],
                ["Green", "Grün", "#34c759"], ["Violet", "Violett", "#bf5af2"]];

const TEXT = {
  "hook.h": ["Real – or <em class=hl>fraud?</em>", "Echt – oder <em class=hl>Betrug?</em>"],
  "hook.q1": ["Who really sent it?", "Wer hat sie wirklich geschickt?"],
  "hook.q2": ["Is it genuine?", "Ist sie echt?"],
  "hook.q3": ["Where does the link lead?", "Wohin führt der Link?"],
  "logo.claim": ["Understand your e-mail instead of guessing.", "E-Mails verstehen statt raten."],
  "light.k": ["The traffic light", "Die Ampel"],
  "light.h1": ["Spot fraud at a glance", "Betrug auf einen Blick erkennen"],
  "light.p1": ["Red, yellow or green – with the reasons in plain language.", "Rot, Gelb oder Grün – mit den Gründen in klarer Sprache."],
  "light.h2": ["Who really sent it", "Wer wirklich geschrieben hat"],
  "light.p2": ["The address behind the display name – not just the name it claims.", "Die Adresse hinter dem Anzeigenamen – nicht nur der Name, den sie vorgibt."],
  "light.h3": ["Where links really lead", "Wohin Links wirklich führen"],
  "light.p3": ["Read from the message alone – no link is ever opened.", "Allein aus der Mail gelesen – kein Link wird je geöffnet."],
  "light.note.k": ["The link shows … but opens", "Der Link zeigt … öffnet aber"],
  "hood.k": ["Under the hood", "Unter der Haube"],
  "hood.h": ["Checked again – independently", "Noch einmal geprüft – unabhängig"],
  "hood.p": ["Your provider's result next to the app's own verification.", "Das Ergebnis deines Providers neben der eigenen Prüfung der App."],
  "hood.dkim": ["signature verified", "Signatur geprüft"],
  "hood.spf": ["sending server allowed", "Absender-Server erlaubt"],
  "hood.dmarc": ["matches the sender", "passt zum Absender"],
  "hood.arc": ["no chain in this mail", "keine Kette in dieser Mail"],
  "ro.k": ["Read-only", "Nur lesend"],
  "ro.h": ["Your mailbox stays untouched", "Dein Postfach bleibt unberührt"],
  "ro.p": ["Syncing never changes a flag – not even “read”.", "Der Abgleich ändert keine Markierung – nicht einmal „gelesen“."],
  "ro.n1": ["Your mailbox", "Dein Postfach"],
  "ro.n1p": ["IMAP · any provider", "IMAP · jeder Anbieter"],
  "ro.n2": ["Archive", "Archiv"],
  "ro.n2p": ["Every message, byte for byte.", "Jede Mail, Byte für Byte."],
  "ro.stamp": ["read-only", "nur lesend"],
  "ct.k": ["Address book", "Adressbuch"],
  "ct.h": ["A forged contact turns red", "Ein gefälschter Kontakt wird rot"],
  "ct.p": ["The app remembers how each contact's mail is normally authenticated.",
           "Die App merkt sich, wie die Mails jedes Kontakts sonst bestätigt sind."],
  "ct.t1": ["As usual", "Wie gewohnt"],
  "ct.t2": ["Today – same name, same address", "Heute – gleicher Name, gleiche Adresse"],
  "ct.ok": ["Authenticated as usual", "Bestätigt wie gewohnt"],
  "ct.oks": ["DMARC passed · signed by mailbox.example", "DMARC bestanden · signiert von mailbox.example"],
  "ct.wait": ["Checking …", "Wird geprüft …"],
  "ct.waits": ["Compared with how this contact's mail normally arrives", "Verglichen damit, wie Mails dieses Kontakts sonst ankommen"],
  "ct.bad": ["Claims to be your contact Anna Berg, but is authenticated differently than usual.",
             "Gibt sich als dein Kontakt Anna Berg aus, ist aber anders bestätigt als sonst."],
  "ct.bads": ["This mail: DMARC fail.", "Diese Mail: DMARC fail."],
  "ai.k": ["AI – optional", "KI – nur auf Wunsch"],
  "ai.h": ["Ask your mail", "Frag deine Mails"],
  "ai.p": ["Only when you ask. You choose what the AI may see.", "Nur wenn du fragst. Du bestimmst, was die KI sehen darf."],
  "ai.c1": ["Local models – nothing leaves your computer", "Lokale Modelle – nichts verlässt den Rechner"],
  "ai.c2": ["Second opinion: more cautious, never greener", "Zweitmeinung: vorsichtiger, nie grüner"],
  "ai.c3": ["Writing help for replies", "Schreibhilfe für Antworten"],
  "ai.c4": ["MCP for AI programs – read-only", "MCP für KI-Programme – nur lesend"],
  "cr.k": ["OpenPGP and S/MIME", "OpenPGP und S/MIME"],
  "cr.h": ["Encrypted – automatically", "Verschlüsselt – automatisch"],
  "cr.p": ["Whenever a key is known for every recipient. The subject included.",
           "Sobald für alle Empfänger ein Schlüssel bekannt ist. Samt Betreff."],
  "th.h": ["Your colours – light or dark", "Deine Farben – hell oder dunkel"],
  "tour.h": ["Everything in one place", "Alles an einem Ort"],
  "tour.l1": ["Statistics", "Statistik"],
  "tour.l1s": ["Every bar leads to its messages", "Jeder Balken führt zu seinen Mails"],
  "tour.l2": ["On your phone", "Auf dem Handy"],
  "tour.l2s": ["Add it to the home screen", "Für den Startbildschirm"],
  "tour.l3": ["Several users", "Mehrere Nutzer"],
  "tour.l3s": ["Kept apart – admins included", "Strikt getrennt – auch für Admins"],
  "end.k": ["Self-hosted", "Selbst gehostet"],
  "end.h": ["Running with one command", "Mit einem Befehl gestartet"],
  "end.open": ["# then open", "# dann öffnen:"],
  "end.b1": ["Self-hosted", "Selbst gehostet"],
  "end.b2": ["Open source · MIT", "Open Source · MIT"],
  "end.b3": ["Docker · Intel/AMD and ARM", "Docker · Intel/AMD und ARM"],
};

const HEADERS = `Return-Path: <rechnung@stadtwerke-musterstadt.example>
Received: from mail.stadtwerke-musterstadt.example
        (192.0.2.20) by mx1.mailbox.example with ESMTPS
        (TLS1_3) for <alex@mailbox.example>
Authentication-Results: mx1.mailbox.example;
        dkim=pass header.d=stadtwerke-musterstadt.example;
        spf=pass smtp.mailfrom=stadtwerke-musterstadt.example;
        dmarc=pass header.from=stadtwerke-musterstadt.example
DKIM-Signature: v=1; a=rsa-sha256; c=relaxed/simple;
        d=stadtwerke-musterstadt.example; s=demo;
        h=from:to:subject:date:message-id:from;
        bh=47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=;
        b=dzdVyOfAKCdLXdJOc9G2q8LoXSlEniSbav+yuU4zGeeruD00lszZ
         VoG4ZHRNiYzRzM3bQ1vV1wYdPEg6f5qm7lKcT2oHhJ9x4yXw3aLbN
From: Stadtwerke Musterstadt <rechnung@stadtwerke-musterstadt.example>
To: alex@mailbox.example
Subject: Ihre Jahresabrechnung 2026
Date: Tue, 08 Dec 2026 08:05:00 +0100
Message-ID: <20261208070500.4711@stadtwerke-musterstadt.example>
MIME-Version: 1.0
Content-Type: multipart/alternative; boundary="=_demo_0815"

_dmarc.stadtwerke-musterstadt.example.  IN TXT
        "v=DMARC1; p=quarantine; adkim=r; aspf=r"
demo._domainkey.stadtwerke-musterstadt.example.  IN TXT
        "v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCg…"`;

const OUT = "cubic-bezier(.16,1,.3,1)", INOUT = "cubic-bezier(.65,0,.35,1)", SPRING = "cubic-bezier(.34,1.56,.64,1)";
const anims = [], scenes = [];
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function raw(el, frames, start, dur, opts = {}) {
  const a = el.animate(frames, { delay: start * 1000, duration: Math.max(dur, 0.001) * 1000,
                                 fill: opts.fill || "both", easing: opts.ease || OUT });
  a.pause();
  anims.push(a);
}

// ------------------------------------------------------------------ texts and pictures
function split(el) {
  if (el.dataset.split === "chars") {          // plain text: one element per character
    el.replaceChildren(...[...el.textContent].map(c => {
      const w = document.createElement("span"), i = document.createElement("i");
      w.className = "w";
      i.textContent = c;
      w.append(i);
      return w;
    }));
    return;
  }
  const parts = el.innerHTML.trim().split(/ (?![^<]*>)/);
  el.innerHTML = parts.map(p => `<span class="w"><i>${p}</i></span>`).join(" ");
}

function prepare() {
  document.documentElement.lang = P.lang;
  for (const el of $$("[data-t]")) el.innerHTML = TEXT[el.dataset.t][DE ? 1 : 0];
  for (const el of $$("[data-split]")) split(el);
  for (const win of $$(".win")) {
    const name = win.dataset.shot, box = P.boxes[name] || { w: 1280, h: 800 };
    win.style.width = box.w + "px";
    win.style.height = box.h + "px";
    const names = win.dataset.themes === undefined ? [name] : [name, ...THEMES.slice(1).map((_, i) => "theme" + i)];
    win.insertAdjacentHTML("afterbegin", `<div class="chrome"><i></i><i></i><i></i></div><div class="shots" style="height:${box.h}px">`
      + names.map((n, i) => `<img ${i ? 'class="over"' : ""} src="${P.assets}/${P.lang}/${n}.png">`).join("") + "</div>");
  }
  for (const img of $$("img[data-shot]")) img.src = `${P.assets}/${P.lang}/${img.dataset.shot}.png`;
  $(".coderain").textContent = HEADERS;
  $(".swatches").innerHTML = THEMES.map(t => `<div class="sw"><i style="background:${t[2]}"></i>${t[DE ? 1 : 0]}</div>`).join("");
}

// where a part of a picture is put on the stage: `fit` pixels wide, its centre at cx, cy
function cam(box, fit, cx, cy) {
  const s = fit / box[2];
  return `translate(${(cx - (box[0] + box[2] / 2) * s).toFixed(1)}px, ${(cy - (box[1] + box[3] / 2) * s).toFixed(1)}px) scale(${s.toFixed(4)})`;
}
const grow = (b, x, y = x) => [b[0] - x, b[1] - y, b[2] + 2 * x, b[3] + 2 * y];
const rect = b => ({ left: b[0] + "px", top: b[1] + "px", width: b[2] + "px", height: b[3] + "px" });

// ------------------------------------------------------------------ one scene's tools
function Scene(id, start, k, dur) {
  const el = document.getElementById(id);
  const list = t => typeof t === "string" ? $$(t, el) : Array.isArray(t) ? t : [t];
  const S = {
    el, dur, $: sel => $(sel, el), $$: sel => $$(sel, el),
    a(target, frames, at, d = 0.7, opts = {}) {
      list(target).forEach((node, i) => raw(node, frames, start + (at + i * (opts.stagger || 0)) * k, d * k, opts));
    },
    // one property over the whole scene: [[second, {…}], …]; values hold between equal neighbours
    track(target, points, ease = INOUT) {
      const frames = points.map(([at, props]) => ({ ...props, offset: Math.min(1, at * k / dur), easing: ease }));
      if (frames[0].offset > 0) frames.unshift({ ...frames[0], offset: 0 });
      if (frames[frames.length - 1].offset < 1) frames.push({ ...frames[frames.length - 1], offset: 1 });
      list(target).forEach(node => raw(node, frames, start, dur, { ease: "linear" }));
    },
    up(target, at, opts = {}) {
      S.a(target, [{ opacity: 0, translate: `0 ${opts.dist ?? 44}px` }, { opacity: 1, translate: "0 0" }], at, opts.dur || 0.8, opts);
    },
    pop(target, at, opts = {}) {
      S.a(target, [{ opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1 }], at, opts.dur || 0.55, { ease: SPRING, ...opts });
    },
    show(target, at, d = 0.4, opts = {}) { S.a(target, [{ opacity: 0 }, { opacity: 1 }], at, d, opts); },
    out(target, at, d = 0.35) {
      S.a(target, [{ opacity: 1, translate: "0 0" }, { opacity: 0, translate: "0 -26px" }], at, d, { fill: "forwards", ease: "ease-in" });
    },
    words(target, at, stagger = 0.07) {
      for (const node of list(target))
        S.a($$(".w > i", node), [{ translate: "0 110%" }, { translate: "0 0" }], at, 0.75, { stagger });
    },
    cap(sel, at) {
      S.up(sel + " .kicker", at, { dist: 20 });
      S.words(sel + " h2", at + 0.1);
      S.up(sel + " p", at + 0.4, { dist: 24 });
    },
    type(target, at, cps = 40) {
      const node = list(target)[0];
      node.innerHTML = [...node.textContent].map(c => `<span>${c}</span>`).join("");
      $$("span", node).forEach((c, i) => raw(c, [{ opacity: 0 }, { opacity: 1 }], start + (at + i / cps) * k, 0.001, { ease: "linear" }));
      return at + node.children.length / cps;
    },
  };
  // the scene itself: in, a slow drift, out
  raw(el, [{ opacity: 0 }, { opacity: 1 }], start, 0.35, { ease: "ease-out" });
  if (!P.calm) raw(el, [{ scale: 1 }, { scale: 1.035 }], start, dur, { ease: "linear" });
  raw(el, [{ opacity: 1 }, { opacity: 0 }], start + dur - 0.3, 0.3, { fill: "forwards", ease: "ease-in" });
  return S;
}

// ------------------------------------------------------------------ the scenes
const BUILD = {
  hook(S) {
    S.a(".ghost", [{ opacity: 0 }, {}], 0, 0.8);
    S.a(".mailcard", [{ opacity: 0, translate: "0 190px", scale: 0.9 }, { opacity: 1, translate: "0 0", scale: 1 }], 0.15, 1.0);
    S.words("h1", 1.15, 0.12);
    S.track(".beam", [[2.0, { opacity: 0, translate: "0 -120px" }], [2.15, { opacity: 1, translate: "0 -120px" }],
                      [3.3, { opacity: 1, translate: "0 250px" }], [3.5, { opacity: 0, translate: "0 250px" }]], "linear");
    S.pop(".q1", 2.3); S.pop(".q2", 2.65); S.pop(".q3", 3.0);
  },

  logo(S) {
    S.pop(".logo", 0.1, { dur: 0.7 });
    S.a(".arc", [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], 0.4, 0.8, { stagger: 0.08 });
    S.a(".env", [{ translate: "0 32px" }, { translate: "0 0" }], 0.85, 0.7, { ease: SPRING });
    S.a(".glow", [{ opacity: 0, scale: 0.6 }, { opacity: 0.42, scale: 1 }], 0.5, 1.4);
    S.words(".wordmark", 1.1, 0.035);
    S.words(".claim", 1.8, 0.07);
  },

  light(S) {
    const b = P.boxes.simple, win = S.$(".win");
    const full = [0, 0, b.w, b.h], verdict = b.verdict, link = b.link;
    const sender = [b.sender[0], b.sender[1] - 26, b.sender[2], b.sender[3] + 82];
    const v0 = cam(full, 1400, 960, 478), v1 = cam(verdict, 1400, 960, 360), v2 = cam(sender, 1400, 960, 380),
          v3 = cam(link, 860, 960, 400);
    S.track(".rig", [[0, { transform: "perspective(2400px) translateY(150px) rotateX(16deg) rotateY(-9deg) scale(.9)" }],
                     [1.3, { transform: "perspective(2400px) translateY(0px) rotateX(0deg) rotateY(0deg) scale(1)" }]], OUT);
    S.track(win, [[0, { transform: v0 }], [1.5, { transform: v0 }], [2.5, { transform: v1 }], [4.3, { transform: v1 }],
                  [5.2, { transform: v2 }], [6.6, { transform: v2 }], [7.5, { transform: v3 }]]);
    const s1 = rect(grow(verdict, 5)), s2 = rect(grow(sender, 8, 2)), s3 = rect(grow(link, 8));
    S.track(".spot", [[2.0, { ...s1, opacity: 0 }], [2.6, { ...s1, opacity: 1 }], [4.3, { ...s1, opacity: 1 }],
                      [5.2, { ...s2, opacity: 1 }], [6.6, { ...s2, opacity: 1 }], [7.5, { ...s3, opacity: 1 }]]);
    S.cap(".c1", 0.5); S.out(".c1", 4.2);
    S.cap(".c2", 4.6); S.out(".c2", 6.5);
    S.cap(".c3", 6.9);
    const note = S.$(".n-link");
    Object.assign(note.style, { left: "0", right: "0", margin: "0 auto", width: "fit-content", top: "500px" });
    S.pop(note, 7.7);
  },

  hood(S) {
    const b = P.boxes.auth, win = S.$(".win"), rows = b.rows.slice(1);
    const v0 = cam([0, 0, b.w, b.h], 1240, 1290, 560), v1 = cam(grow(b.table, 16, 40), 1040, 1340, 520);
    S.track(".rig", [[0, { transform: "perspective(2600px) translateX(160px) rotateY(-18deg)" }],
                     [1.3, { transform: "perspective(2600px) translateX(0px) rotateY(-6deg)" }]], OUT);
    S.show(".rig", 0, 0.6);
    S.track(win, [[0, { transform: v0 }], [1.3, { transform: v0 }], [2.3, { transform: v1 }]]);
    S.track(".coderain", [[0, { translate: "0 0" }], [S.dur, { translate: "0 -150px" }]], "linear");
    S.cap(".cap", 0.3);
    const points = [[2.2, { ...rect(grow(rows[0], 4, 0)), opacity: 0 }]];
    rows.forEach((row, i) => {
      points.push([2.6 + i * 0.8, { ...rect(grow(row, 4, 0)), opacity: 1 }], [3.2 + i * 0.8, { ...rect(grow(row, 4, 0)), opacity: 1 }]);
      S.pop(S.$$(".check")[i], 2.7 + i * 0.8);
    });
    points.push([6.4, { ...rect(grow(b.table, 6)), opacity: 1 }]);
    S.track(".spot", points);
  },

  readonly(S) {
    S.cap(".cap", 0.2);
    S.up(".n1", 0.5); S.up(".n2", 0.75);
    S.a(".pipe", [{ opacity: 0, clipPath: "inset(-20px 100% -20px 0)" }, { opacity: 1, clipPath: "inset(-20px -20px -20px 0)" }], 1.0, 0.8);
    S.pop(".c-ex", 1.3); S.pop(".c-pk", 1.6);
    [1.5, 2.4, 3.3].forEach((at, i) => S.track(".pk" + (i + 1), [
      [at, { opacity: 0, translate: "0 0" }], [at + 0.2, { opacity: 1, translate: "60px 0" }],
      [at + 1.1, { opacity: 1, translate: "420px 0" }], [at + 1.3, { opacity: 0, translate: "480px 0" }]], "linear"));
    S.a(".stamp", [{ opacity: 0, scale: 2.4, rotate: "-8deg" }, { opacity: 1, scale: 1, rotate: "-8deg" }], 2.1, 0.45, { ease: "cubic-bezier(.5,0,.3,1.3)" });
    S.type(".hash .typed", 2.8, 30);
  },

  contacts(S) {
    S.cap(".cap", 0.2);
    S.up([S.$(".t1"), S.$(".k1")], 0.5);
    S.show(".k1 .ring", 1.1, 0.6);
    S.up([S.$(".t2"), S.$(".k2")], 1.3);
    S.a(".k2 .state.wait", [{ opacity: 1 }, { opacity: 0 }], 2.9, 0.2);
    S.a(".k2 .state.bad", [{ opacity: 0, scale: 0.96 }, { opacity: 1, scale: 1 }], 2.95, 0.4, { ease: SPRING });
    S.show(".k2 .ring", 2.95, 0.4);
    S.track(".k2", [[2.95, { rotate: "0deg" }], [3.03, { rotate: "-1.4deg" }], [3.11, { rotate: "1.2deg" }],
                    [3.19, { rotate: "-0.8deg" }], [3.27, { rotate: "0.5deg" }], [3.35, { rotate: "0deg" }]], "ease-in-out");
  },

  ai(S) {
    const b = P.boxes.assistant, win = S.$(".win");
    const whole = [b.form[0], b.form[1] - 60, b.form[2], b.answer[1] + b.answer[3] - b.form[1] + 180];
    const v0 = cam(b.form, 1140, 1400, 400), v1 = cam(whole, 1140, 1400, 560);
    S.track(".rig", [[0, { transform: "perspective(2600px) translateX(160px) rotateY(-18deg)" }],
                     [1.3, { transform: "perspective(2600px) translateX(0px) rotateY(-6deg)" }]], OUT);
    S.show(".rig", 0, 0.6);
    S.track(win, [[0, { transform: v0 }], [2.4, { transform: v0 }], [3.3, { transform: v1 }]]);
    const s1 = rect(grow(b.form, 6)), s2 = rect(grow(b.answer, 6));
    S.track(".spot", [[0.9, { ...s1, opacity: 0 }], [1.4, { ...s1, opacity: 1 }], [2.4, { ...s1, opacity: 1 }], [3.3, { ...s2, opacity: 1 }]]);
    S.cap(".cap", 0.3);
    S.pop(".chip", 2.0, { stagger: 0.55 });
  },

  crypto(S) {
    const b = P.boxes.encrypted, win = S.$(".win");
    const pane = [b.notice[0] - 10, 56, b.notice[2] + 20, b.notice[1] + b.notice[3] - 56 + 150];
    const v0 = cam(pane, 1010, 1390, 540);
    S.track(".rig", [[0, { transform: "perspective(2600px) translateX(160px) rotateY(-18deg)" }],
                     [1.3, { transform: "perspective(2600px) translateX(0px) rotateY(-6deg)" }]], OUT);
    S.show(".rig", 0, 0.6);
    win.style.transform = v0;
    const s = rect(grow(b.notice, 5));
    S.track(".spot", [[1.5, { ...s, opacity: 0 }], [2.1, { ...s, opacity: 1 }]]);
    S.cap(".cap", 0.3);
    S.pop(".lock", 1.0);
    S.track(".lock .shackle", [[0, { translate: "0 -16px" }], [1.7, { translate: "0 -16px" }], [1.95, { translate: "0 0" }]], SPRING);
    S.pop(".chip", 2.1, { stagger: 0.3 });
  },

  themes(S) {
    const b = P.boxes.simple, win = S.$(".win");
    win.style.transform = cam([0, 0, b.w, b.h], 1240, 960, 440);
    S.a(".rig", [{ opacity: 0, translate: "0 60px" }, { opacity: 1, translate: "0 0" }], 0, 0.8);
    S.words(".cap h2", 0.3);
    const sw = S.$$(".sw"), step = 0.6, first = 0.75;
    const on = { color: "#f4f4fa", boxShadow: "0 0 0 2.5px #f4f4fa", scale: 1.08 }, off = { color: "#a3a3bd", boxShadow: "0 0 0 1.5px #33335a", scale: 1 };
    S.up(sw, 0.5, { stagger: 0.05, dist: 20 });
    S.$$("img.over").forEach((img, i) => {
      const at = first + i * step, angle = i % 2 ? "0 0 0 100%" : "0 100% 0 0";
      S.a(img, [{ clipPath: `inset(${angle})` }, { clipPath: "inset(0 0 0 0)" }], at, 0.5, { ease: INOUT });
    });
    sw.forEach((node, i) => {
      const at = i ? first + (i - 1) * step : 0.5;
      S.a(node, [off, on], at, 0.25, { fill: i ? "both" : "forwards" });
      if (i < sw.length - 1) S.a(node, [on, off], first + i * step, 0.25, { fill: "forwards" });
    });
  },

  tour(S) {
    const st = P.boxes.stats, us = P.boxes.users;
    S.$(".w-stats").style.transform = cam([0, 0, st.w, st.h], 700, 420, 545);
    S.$(".w-users").style.transform = cam([0, 0, us.w, us.h], 700, 1500, 545);
    Object.assign(S.$(".phone").style, { left: "808px", top: "212px", transform: "scale(.78)" });
    S.words(".cap h2", 0.15);
    S.up(".w-stats", 0.5); S.up(".l1", 0.75, { dist: 20 });
    S.up(".phone", 0.9, { dist: 80 }); S.up(".l2", 1.15, { dist: 20 });
    S.up(".w-users", 1.3); S.up(".l3", 1.55, { dist: 20 });
  },

  end(S, variant) {
    const lockup = at => {
      S.pop(".logo", at, { dur: 0.7 });
      S.a(".glow", [{ opacity: 0, scale: 0.6 }, { opacity: 0.4, scale: 1 }], at, 1.4);
      S.up(".wordmark", at + 0.2); S.up(".claim", at + 0.45, { dist: 24 });
    };
    if (variant === "short") {
      for (const sel of [".term", ".tcap", ".badges"]) S.$(sel).style.display = "none";
      lockup(0.2);
      S.pop(".endcmd", 1.3);
      S.up(".repo", 1.6, { dist: 20 });
      return;
    }
    S.$(".endcmd").style.display = "none";
    S.cap(".tcap", 0.2);
    S.up(".term", 0.4);
    let at = 0.9;
    for (const n of [1, 2, 3]) {
      S.show(".l" + n, at, 0.05);
      at = S.type(".l" + n + " .typed", at + 0.1, 70) + 0.15;
    }
    S.show(".l4", at, 0.2); S.show(".l5", at + 0.3, 0.2);
    const cut = at + 0.9;
    S.out(".term", cut); S.out(".tcap", cut);
    lockup(cut + 0.25);
    S.pop(".badge", cut + 0.95, { stagger: 0.13 });
    S.up(".repo", cut + 1.4, { dist: 20 });
  },
};

// ------------------------------------------------------------------ the whole video
function build() {
  prepare();
  let t = 0;
  for (const [id, base, k, variant] of CUTS[P.cut]) {
    const dur = base * k + (P.holds[id] || 0);
    BUILD[id](Scene(id, t, k, dur), variant);
    scenes.push({ id, start: t, dur });
    t += dur;
  }
  const total = t;
  raw($("#bar"), [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], 0, total, { ease: "linear" });
  if (P.calm) return total;
  raw($(".b1"), [{ translate: "0 0" }, { translate: "260px 140px" }], 0, total, { ease: "linear" });
  raw($(".b2"), [{ translate: "0 0" }, { translate: "-220px -160px" }], 0, total, { ease: "linear" });
  raw($(".b3"), [{ translate: "0 0" }, { translate: "-300px -90px" }], 0, total, { ease: "linear" });
  return total;
}

const total = build();
window.promo = {
  total, scenes,
  seek(t) {
    t = Math.max(0, Math.min(t, total - 0.0005));
    for (const a of anims) a.currentTime = t * 1000;
    for (const s of scenes) document.getElementById(s.id).classList.toggle("on", t >= s.start && t < s.start + s.dur);
  },
  ready: () => Promise.all([document.fonts.ready, ...$$("img").map(img => img.decode().catch(() => {}))]),
};
window.promo.seek(0);
