"""Screenshots for the in-app help, made from the fictional demo data.

    pip install playwright pillow && python -m playwright install chromium
    python tools/help_shots.py [name ...]

Uses the demo instance of tools/screenshots.py (fictional senders on .example
domains, personal parts blurred) and saves each picture per language as
src/mailanalyzer/help/shots/<name>.<lang>.webp – cut to the part the help
text talks about, small enough for the package. A page whose picture is
missing simply shows none. Run again after UI changes.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import screenshots as base  # noqa: E402
from mailanalyzer.config import load_config  # noqa: E402
from mailanalyzer.i18n import t as translate  # noqa: E402

OUT = base.ROOT / "src/mailanalyzer/help/shots"
PHISH, NORDLICHT, ANNA, BLITZ, FAKE_PARCEL, STADTWERKE, KINO, BUCHWURM, TSV = range(901, 910)
ENCRYPTED = 911       # Anna's OpenPGP mail (tools/demo_data.py)
SCALE = 1.5          # pixels per CSS pixel in the saved picture
QUALITY = 72

# name: dict(url, ui (settings), view (w, h), crop, dark, prepare (callable(page)))
#   crop: "page" | css selector(s) united | ("section", tag, first heading[, last heading])
SHOTS: dict[str, dict] = {
    "welcome-overview": dict(url=f"/mail?view=inbox&msg={PHISH}", ui=dict(view="simple"), crop="page",
                             view_size=(1200, 720), scale=1.25),
    "traffic-light-verdict": dict(url=f"/mail?view=inbox&msg={TSV}", ui=dict(view="simple"),
                                  crop=[".pane-inner .msg-head h1", ".pane-inner .verdict", ".sender-simple"]),
    "traffic-light-red": dict(url=f"/mail?view=inbox&msg={PHISH}", ui=dict(view="simple"),
                              crop=[".pane-inner .verdict", ".sender-simple"]),
    "views-expert-tabs": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=auth", ui=dict(view="expert"),
                              crop="page", dark=True, view_size=(1200, 720), scale=1.25),
    "mail-list-sidebar": dict(url="/mail?view=inbox", ui=dict(view="expert"), crop=[".sidebar", ".list"],
                              max_h=560),
    "selection-bar": dict(url="/mail?view=inbox", ui=dict(view="expert"), crop=[".list", ".selbar"],
                          view_size=(1280, 640),
                          prepare=lambda page: [page.locator("li.msg input.sel").nth(i).click(force=True)
                                                for i in (1, 2, 3)]),
    "attachment-previews": dict(url=f"/mail?view=inbox&msg={ANNA}", ui=dict(view="simple"),
                                crop=[".attachments", ".att-previews"],
                                prepare=lambda page: page.wait_for_timeout(2500)),
    "upload-dropstart": dict(url="/mail?view=uploads", ui=dict(view="expert"), crop=[".dropstart"]),
    "actions-toolbar": dict(url=f"/mail?view=inbox&msg={NORDLICHT}", ui=dict(view="expert"),
                            crop=[".pane-inner .pane-bar", ".pane-inner .msg-head"]),
    "indicators-tab": dict(url=f"/mail?view=inbox&msg={PHISH}&tab=indicators", ui=dict(view="expert"),
                           crop=("tab",), max_h=620),
    "tab-auth-compare": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=auth", ui=dict(view="expert"),
                             crop=[".auth-head", "table.compare"]),
    "auth-tab": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=auth", ui=dict(view="expert"),
                     crop=("section", "h2", "DMARC"), view_size=(1280, 2400)),
    "auth-spf": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=auth", ui=dict(view="expert"),
                     crop=("section", "h2", "SPF"), view_size=(1280, 2400)),
    "auth-dkim": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=auth", ui=dict(view="expert"),
                      crop=("section", "h2", "DKIM"), view_size=(1280, 2400)),
    "tab-route": dict(url=f"/mail?view=inbox&msg={STADTWERKE}&tab=route", ui=dict(view="expert"),
                      crop=("tab",), max_h=520),
    "headers-tab": dict(url=f"/mail?view=inbox&msg={BUCHWURM}&tab=headers", ui=dict(view="expert"),
                        crop=("section", "h2", "Wichtige Header"), view_size=(1280, 2400), max_h=380),
    "stats-dashboard": dict(url="/stats", ui=dict(view="expert"), crop="page", view_size=(1100, 820), dark=True,
                            scale=1.25),
    "stats-auth": dict(url="/stats", ui=dict(view="expert"), crop=("card", "DMARC, DKIM und SPF im Verlauf",
                                                                  "Schutzniveau der Absender"),
                       view_size=(1280, 1800)),
    "stats-tls": dict(url="/stats", ui=dict(view="expert"), crop=("card", "Verschlüsselung beim Transport"),
                      view_size=(1280, 1800)),
    "search-scope": dict(url="/mail?view=all&q=dmarc%3Anone", ui=dict(view="expert"), crop=[".list"],
                         max_h=440),
    "contacts-book": dict(url="/contacts", ui=dict(view="expert"), crop=["main"], max_h=420, view_size=(820, 800)),
    # Anna is the first contact of the demo data (tools/screenshots.py prepare)
    "contacts-details": dict(url="/contacts/1", ui=dict(view="expert"), crop=["#telefon", "#anschriften"],
                             view_size=(1300, 1500)),
    "contact-card": dict(url="/contacts/1", ui=dict(view="expert"), crop=[".cp-card"], view_size=(1300, 1100)),
    "compare-view": dict(url=f"/compare?a={FAKE_PARCEL}&b={BLITZ}", ui=dict(view="expert"), crop=["main"], max_h=640,
                         view_size=(1000, 900)),
    "mailbox-form": dict(url="/settings/accounts/new", ui=dict(view="expert"), crop=["main"], max_h=760),
    "appearance-themes": dict(url="/settings?tab=display", ui=dict(view="expert"),
                              crop=[".theme-row"], view_size=(1280, 1200)),
    "compose-editor": dict(url="compose", ui=dict(view="expert", compose_format="html", reply_format="html"),
                           crop=["main.compose"], view_size=(1000, 940)),
    # encryption (Review 7): Anna's encrypted mail, the keys of the demo addresses
    "encryption-ready": dict(url="/settings/encryption", ui=dict(view="simple"),
                             crop=["h2.settings-title", "#app-only"], view_size=(1100, 900)),
    "encryption-keys": dict(url="/settings/encryption", ui=dict(view="expert"),
                            crop=["#keys", "#keys + .s-group"], view_size=(1280, 2400)),
    "mail-encrypted": dict(url=f"/mail?view=inbox&msg={ENCRYPTED}", ui=dict(view="simple"), crop=[".pane-inner"],
                           max_h=720, view_size=(1280, 1000)),
    "compose-encrypted": dict(url=f"compose:{ENCRYPTED}", ui=dict(view="expert", reply_format="plain"),
                              crop=[".compose-form .fields"], view_size=(1000, 760),
                              prepare=lambda page: page.wait_for_selector(".crypto-state:not(:empty)")),
    "tab-crypto": dict(url=f"/mail?view=inbox&msg={ENCRYPTED}&tab=crypto", ui=dict(view="expert"),
                       crop=("section", "h2", "Ende-zu-Ende"), view_size=(1280, 2400)),
    "tab-crypto-transport": dict(url=f"/mail?view=inbox&msg={ENCRYPTED}&tab=crypto", ui=dict(view="expert"),
                                 crop=("section", "h2", "Transport", "Absender-Domain"), view_size=(1280, 2400)),
    "security-level": dict(url="/settings/security", ui=dict(view="expert"),
                           crop=['h3.s-section:has(+ form[action="/settings/security/level"])',
                                 'form[action="/settings/security/level"] > .s-group'], view_size=(1100, 2400)),
    "security-ha": dict(url="/settings/security", ui=dict(view="expert"),
                        crop=["#ha", 'form[action="/settings/security/ha"]'], view_size=(1100, 2600)),
    "peer-fingerprint": dict(url="/settings/encryption/peer?address=anna.berg%40mailbox.example",
                             ui=dict(view="expert"), crop=[".settings-body"], max_h=482, view_size=(1000, 900)),
    "login-question": dict(url="/status", ui=dict(view="expert"), crop=[".sec-alert", ".login-question"],
                           view_size=(1100, 900)),
    "login-protection-rules": dict(url="/settings/security", ui=dict(view="expert"),
                                   crop=['form[action="/settings/security/protection"] > div.s-group:nth-of-type(1)'],
                                   view_size=(1100, 5200)),
    "login-protection-ai": dict(url="/settings/security", ui=dict(view="expert"),
                                crop=['form[action="/settings/security/protection"] > div.s-group:nth-of-type(2)'],
                                view_size=(1100, 5200)),
    "backup-status": dict(url="/status", ui=dict(view="expert"),
                          crop=["h2#backup", ".backup-sum", ".backup-cards", ".backup-actions"], view_size=(1100, 1600)),
    "login-stats": dict(url="/stats/logins?days=30", ui=dict(view="expert"), crop=[".kpis", ".dash-grid"],
                        view_size=(1200, 1100), scale=1.25),
}
SHOTS["route-tab"] = SHOTS["tab-route"]


def login_history(url: str, token: str) -> None:
    """Fictional sign-ins for the pictures of the sign-in protection: 30 days of Alex and
    Jonas at home, attacks from data centres, one unusual sign-in of each, warnings."""
    import random
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from mailanalyzer import auth, loginlog, secalerts, tenancy
    from mailanalyzer.db import make_engine, make_session_factory
    from mailanalyzer.models import AppUser, LoginDaily, LoginEvent
    rnd = random.Random(7)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    factory = make_session_factory(make_engine(url))
    with tenancy.system(), factory() as s:
        jonas = s.scalar(select(AppUser.id).where(AppUser.username == "jonas"))
        attackers = [("hosting", "NL", "Example Cloud B.V."), ("hosting", "US", "Demo Hosting Inc."),
                     ("hosting", "CN", "Sample Data Center"), ("isp", "BR", "Exemplo Telecom"),
                     ("tor", "DE", "Tor exit"), ("hosting", "RU", "Muster Hosting"), ("isp", "VN", "Vi Du Net")]
        for d in range(30):
            day = (now - timedelta(days=d)).date()
            s.add(LoginDaily(day=day, owner_id=1, outcome="ok", net="home", country="", count=rnd.randint(1, 3)))
            if d % 2:
                s.add(LoginDaily(day=day, owner_id=jonas, outcome="ok", net="isp", country="DE", count=1))
            for net, country, _org in rnd.sample(attackers, 3):
                s.add(LoginDaily(day=day, owner_id=0, outcome="failed", net=net, country=country,
                                 count=rnd.randint(5, 40) + (160 if d == 9 and net == "hosting" else 0)))
        place = dict(ip_kind="external")
        for i in range(6):
            net, country, org = attackers[i]
            s.add(LoginEvent(owner_id=None, at=now - timedelta(hours=i * 5 + 1), outcome="failed", factor="password",
                             ip=f"198.51.100.{20 + i}", net=net, country=country, asn_org=org, device="curl",
                             **place))
        s.add(LoginEvent(owner_id=jonas, at=now - timedelta(hours=26), outcome="allowed_risky", factor="password",
                         ip="203.0.113.7", net="isp", country="IT", asn_org="Rete Esempio", device="Android/Chrome",
                         risk=1, reasons=["country_foreign"], ask=True, **place))
        s.add(LoginEvent(owner_id=1, at=now - timedelta(hours=20), outcome="allowed_risky", factor="totp",
                         ip="203.0.113.44", net="isp", country="ES", asn_org="Red Ejemplo",
                         device="Windows/Chrome", risk=1, reasons=["country_foreign"], ask=True, **place))
        for uid, when, country in ((jonas, now - timedelta(hours=26), "IT"), (1, now - timedelta(hours=20), "ES")):
            row = s.get(LoginDaily, (when.date(), uid, "allowed_risky", "isp", country))
            if row is None:
                s.add(LoginDaily(day=when.date(), owner_id=uid, outcome="allowed_risky", net="isp", country=country,
                                 count=1))
            else:
                row.count += 1
            s.flush()
        s.add(LoginEvent(owner_id=1, at=now - timedelta(minutes=5), outcome="ok", factor="totp", ip="192.168.1.20",
                         ip_kind="home", net="home", device="Mac/Safari", session=auth._hash_token(token)[:16]))
        secalerts.raise_alert(s, "risky", f"risky:{jonas}:IT:{(now - timedelta(hours=26)).date()}", "warn",
                              user_id=jonas, data={"user": "Jonas", "country": "IT", "country_name": "Italien",
                                                   "device": "Android/Chrome", "level": 1, "uid": jonas,
                                                   "outcome": "allowed_risky", "link": "/stats/logins",
                                                   "text": "Zugelassen; der Benutzer wird später gefragt."},
                              now=now - timedelta(hours=26))
        p = loginlog.load_protection(s)
        p.countries = ["DE", "AT"]
        loginlog.save_protection(s, p)
        s.commit()

def backup_history(url: str, config) -> None:
    """A fictional state of the backups for the picture of the status page: last night's run,
    its check and the full backup with its restore test – nothing is written to a disk."""
    from datetime import datetime, timedelta, timezone

    from mailanalyzer import appconfig, backup, fullbackup, tenancy
    from mailanalyzer.db import make_engine, make_session_factory
    from mailanalyzer.models import BackupState, Setting
    now = datetime.now(timezone.utc).replace(microsecond=0)
    local = now.astimezone()
    night = local.replace(hour=3, minute=0, second=0)
    if night > local:
        night -= timedelta(days=1)
    done = night + timedelta(minutes=4)
    month, last_year = f"{night:%Y-%m}", str(night.year - 1)
    archives = {"privat": [(last_year, 412, 61_300_000), (month, 38, 5_900_000)],
                "verein": [(last_year, 127, 14_200_000), (month, 11, 1_300_000)]}
    full_file = f"{night:%Y-%m-%d_%H%M}.7z"
    with tenancy.system(), make_session_factory(make_engine(url))() as s:
        for account, rows in archives.items():
            for period, count, size in rows:
                s.add(BackupState(account_id=account, period=period, content_hash="0" * 64, archive_name=f"{period}.7z",
                                  message_count=count, archive_size=size, written_at=done))

        def put(key: str, value: dict) -> None:
            row = s.get(Setting, key) or Setting(key=key)
            row.value = value
            s.add(row)

        total = sum(count for rows in archives.values() for _p, count, _s in rows)
        put(backup.STATUS_KEY, {"heartbeat_at": (now + timedelta(hours=6)).isoformat(),     # stays fresh for all pictures
                                "started_at": night.isoformat(), "finished_at": done.isoformat(),
                                "last_success_at": done.isoformat(), "ok": True, "running": False,
                                "next_run_at": (night + timedelta(days=1)).isoformat(),
                                "stats": {"written": 2, "unchanged": 2, "messages": total}})
        checked = (done + timedelta(minutes=1)).isoformat()
        put(backup.VERIFY_KEY, {"at": checked, "ok": True, "checked": 2,
                                "accounts": [{"account": a, "archive": f"{month}.7z", "checked": 5, "ok": True}
                                             for a in archives],
                                "contacts": [{"owner": 1, "folder": "", "archive": f"{night:%Y-%m-%d}.7z", "cards": 3,
                                              "ok": True, "error": None}]})
        put(backup.VERIFIED_KEY, {a: {"at": checked, "archive": f"{month}.7z"} for a in archives})
        put(backup.CONTACTS_STATE + "1", {"hash": "0" * 64})
        put(fullbackup.STATUS_KEY, {"last": {"file": full_file, "size": 48_600_000, "at": done.isoformat()}, "count": 7,
                                    "check": {"at": checked, "ok": True},
                                    "restore_test": {"at": (done + timedelta(minutes=3)).isoformat(), "ok": True,
                                                     "rows": 18_342, "tables": 71}})
        appconfig.save_full_backup_password(s, appconfig.key_for(config), appconfig.new_full_backup_password())
        s.commit()


CROP_JS = """([kind, a, b]) => {
  const vis = (el) => el && el.getClientRects().length;
  const box = (r) => ({x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height});
  if (kind === "tab") {
    const nav = document.querySelector(".pane-inner nav.tabs");
    const pane = document.querySelector(".pane-inner");
    if (!nav || !pane) return null;
    const n = nav.getBoundingClientRect(), p = pane.getBoundingClientRect();
    return {x: p.left + scrollX, y: n.top + scrollY, w: p.width, h: p.bottom - n.top};
  }
  if (kind === "card") {
    const hs = [...document.querySelectorAll("h3")].filter(vis);
    const pick = (t) => hs.find((h) => h.textContent.trim().startsWith(t));
    const cards = [a, b].filter(Boolean).map((t) => pick(t)).filter(Boolean).map((h) => h.closest("section, .card") || h.parentElement);
    if (!cards.length) return null;
    const rs = cards.map((c) => c.getBoundingClientRect());
    const l = Math.min(...rs.map((r) => r.left)), t = Math.min(...rs.map((r) => r.top));
    const r = Math.max(...rs.map((r) => r.right)), bo = Math.max(...rs.map((r) => r.bottom));
    return {x: l + scrollX, y: t + scrollY, w: r - l, h: bo - t};
  }
  // section: from heading a to the heading after b (or after a)
  const tag = a.tag, hs = [...document.querySelectorAll(tag)].filter(vis);
  const i = hs.findIndex((h) => h.textContent.trim().startsWith(a.first));
  if (i < 0) return null;
  let j = a.last ? hs.findIndex((h, k) => k >= i && h.textContent.trim().startsWith(a.last)) : i;
  const start = hs[i].getBoundingClientRect(), par = hs[i].parentElement.getBoundingClientRect();
  const after = hs[j + 1] && hs[j + 1].parentElement === hs[i].parentElement ? hs[j + 1].previousElementSibling : null;
  const next = after ? after.getBoundingClientRect().bottom : par.bottom;
  return {x: par.left + scrollX, y: start.top + scrollY, w: par.width, h: next - start.top};
}"""
UNION_JS = """(sels) => {
  const rs = sels.map((s) => document.querySelector(s)).filter((e) => e && e.getClientRects().length)
                 .map((e) => e.getBoundingClientRect());
  if (!rs.length) return null;
  const l = Math.min(...rs.map((r) => r.left)), t = Math.min(...rs.map((r) => r.top));
  const r = Math.max(...rs.map((r) => r.right)), b = Math.max(...rs.map((r) => r.bottom));
  return {x: l + scrollX, y: t + scrollY, w: r - l, h: b - t};
}"""


def save_webp(png: Path, dest: Path, scale: float = SCALE) -> int:
    from PIL import Image
    with Image.open(png) as im:
        im = im.convert("RGB")
        w, h = im.size
        k = scale / 2                                   # captured at 2x
        im = im.resize((round(w * k), round(h * k)), Image.Resampling.LANCZOS)
        im.save(dest, "WEBP", quality=QUALITY, method=6)
    return dest.stat().st_size


def crop_box(page, spec: dict, lang: str) -> dict | None:
    crop = spec["crop"]
    if crop == "page":
        return None
    if isinstance(crop, list):
        b = page.evaluate(UNION_JS, crop)
    elif crop[0] == "section":
        _, tag, first, *last = crop
        b = page.evaluate(CROP_JS, ["section", {"tag": tag, "first": translate(first, lang),
                                                "last": translate(last[0], lang) if last else None}, None])
    elif crop[0] == "card":
        b = page.evaluate(CROP_JS, ["card", translate(crop[1], lang), translate(crop[2], lang) if len(crop) > 2 else None])
    else:
        b = page.evaluate(CROP_JS, ["tab", None, None])
    if not b:
        raise RuntimeError(f"nothing to cut out: {crop}")
    pad = 8
    x, y = max(0, b["x"] - pad), max(0, b["y"] - pad)
    h = b["h"] + 2 * pad
    if spec.get("max_h"):
        h = min(h, spec["max_h"])
    return {"x": x, "y": y, "width": b["w"] + 2 * pad, "height": h}


def totp_now(url_db: str) -> str:
    """The current one-time code of the demo admin (tools/screenshots.py sets it up)."""
    import time
    from sqlalchemy import select
    from mailanalyzer import tenancy
    from mailanalyzer.auth import totp_code
    from mailanalyzer.db import make_engine, make_session_factory
    from mailanalyzer.models import AuthCredential
    with tenancy.as_user(tenancy.ADMIN_ID), make_session_factory(make_engine(url_db))() as s:
        secret = s.scalar(select(AuthCredential.data).where(AuthCredential.kind == "totp"))["secret"]
    return totp_code(secret, int(time.time()) // 30)


def take(page, ctx_base: str, url_db: str, config, name: str, spec: dict, lang: str, tmp: Path) -> None:
    base.set_ui(url_db, config, language=lang, theme="dark" if spec.get("dark") else "light",
                palette="standard", **spec.get("ui", {}))
    w, h = spec.get("view_size", (1280, 800))
    page.set_viewport_size({"width": w, "height": h})
    url = spec["url"]
    if url.startswith("compose"):            # "compose" or "compose:<id of the mail to answer>"
        page.goto(ctx_base + "/mail?view=inbox", wait_until="load")
        t = page.get_attribute("a.compose-link", "href").split("t=", 1)[1]
        url = f"/compose?reply={url.partition(':')[2] or ANNA}&t={t}"
    page.goto(ctx_base + url, wait_until="load")
    page.wait_for_timeout(700)
    if "/security/unlock" in page.url:       # the security page asks for the factor: the demo's one-time code
        page.fill("#totp", totp_now(url_db))
        page.click("form[action='/settings/security/unlock/totp'] button[type=submit]")
        page.wait_for_load_state("load")
        page.goto(ctx_base + url, wait_until="load")
        page.wait_for_timeout(700)
    if page.url.split("://", 1)[-1].partition("/")[2].startswith("login"):
        raise SystemExit(f"signed out at {url}")
    if spec.get("prepare"):
        spec["prepare"](page)
        page.wait_for_timeout(300)
    page.add_style_tag(content=base.BLUR_CSS + " .toast { display: none !important; }")
    page.evaluate(base.MARK_JS, base.PRIVATE_TEXT)
    page.wait_for_timeout(200)
    png = tmp / f"{name}.{lang}.png"
    page.screenshot(path=str(png), clip=crop_box(page, spec, lang))
    size = save_webp(png, OUT / f"{name}.{lang}.webp", spec.get("scale", SCALE))
    print(f"   {name}.{lang}.webp  {size // 1024} KB", flush=True)


def main(only: list[str]) -> None:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="ma-helpshots-"))
    data, url = tmp / "data", f"sqlite:///{tmp}/demo.db"
    subprocess.run([sys.executable, str(HERE / "demo_data.py"), url, str(data)], check=True, cwd=base.ROOT)
    ai_port, app_port = base.free_port(), base.free_port()
    server = ThreadingHTTPServer(("127.0.0.1", ai_port), base.FakeAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp / "config.yaml").write_text(base.CONFIG.format(data=data) + "backup:\n  enabled: true\n  full: true\n")
    env = {**os.environ, "DATABASE_URL": url, "MA_CONFIG": str(tmp / "config.yaml"), "MA_DATA_DIR": str(data),
           "DEMO_PASSWORD": "x", "MA_SETUP": "off", "MA_LOG_LEVEL": "warning", "MA_ALLOW_PRIVATE_HOSTS": "1",
           "MA_BACKUP_DIR": "/srv/backup/mail-analyzer"}
    os.environ.update({k: env[k] for k in ("DATABASE_URL", "MA_DATA_DIR")})
    config = load_config(tmp / "config.yaml")
    token = base.prepare(url, ai_port)
    login_history(url, token)
    backup_history(url, config)
    app = subprocess.Popen([sys.executable, str(HERE / "demo_brands.py"), "serve", "--role", "web", "--host",
                            "127.0.0.1", "--port", str(app_port)], env=env, cwd=base.ROOT,
                           stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    failed = []
    try:
        root = f"http://127.0.0.1:{app_port}"
        base.wait_for(root)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2,
                                      bypass_csp=True, timezone_id="Europe/Berlin")
            ctx.add_cookies([{"name": base.auth.COOKIE, "value": token, "url": root}])
            ctx.set_default_timeout(15_000)
            page = ctx.new_page()
            for name, spec in SHOTS.items():
                if only and name not in only:
                    continue
                for lang in ("de", "en"):
                    try:
                        take(page, root, url, config, name, spec, lang, tmp)
                    except Exception as exc:          # one picture must not stop the others
                        failed.append(f"{name}.{lang}: {exc}")
            browser.close()
    finally:
        app.terminate()
        app.wait(timeout=10)
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    for f in failed:
        print("  failed:", f)
    print(f"pictures in {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
