"""Screenshots for the README, made from the fictional demo data.

    pip install playwright pillow && python -m playwright install chromium
    python tools/screenshots.py [docs/screenshots]

Builds a throw-away demo instance (tools/demo_data.py: fictional senders on
.example domains), adds a second user, a login, contacts and an AI provider
that is a local stand-in (no request leaves the computer), starts the app on
a free port and takes each picture with Playwright – light, and dark where it
says so. Before every picture the parts that would be personal in a real
installation (own addresses, user names, links with tokens …) are blurred
with CSS, so the pictures show the layout without inviting anyone to read
them. Run again after UI changes; the pictures never show a stale version.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from mailanalyzer import auth, contacts, halogin, tenancy  # noqa: E402
from mailanalyzer.config import load_config  # noqa: E402
from mailanalyzer.db import make_engine, make_session_factory, session_scope  # noqa: E402
from mailanalyzer.models import (Account, AiOpinion, AiProvider, AppUser, AuthCredential,  # noqa: E402
                                 Message, MessageTag, Tag, grant, utcnow)
from mailanalyzer.colors import ACCOUNT_COLORS  # noqa: E402
from mailanalyzer.settings import effective_ui, save_ui, set_user_value  # noqa: E402
from mailanalyzer import users  # noqa: E402

PHISH, FAKE_PARCEL, ANNA, STADTWERKE = 901, 905, 903, 906
# local tags (colours from the app's palette) on some of the messages in the list
TAGS = [("Bills", "#ff9500"), ("Club", "#34c759"), ("Family", "#bf5af2"), ("Orders", "#0a84ff")]
TAGGED = {ANNA: ["Family"], 904: ["Orders"], STADTWERKE: ["Bills"], 909: ["Club"], 910: ["Club", "Family"]}
REPLY = ("<p>Hi Anna,</p><p>thank you for the <b>wonderful photos</b>! Two of them would be great for the "
         "<i>club website</i>:</p><ul><li>the team photo at the lake</li><li>the one with the trophy</li></ul>"
         "<p>Can you send them in full size? <a href=\"https://tsv-musterstadt.example/gallery\">Here</a> is "
         "the gallery.</p><p>Best wishes</p>")
# blurred in every picture: what would be personal in a real installation
PRIVATE = [".me", "input[type=email]", "input[name=username]", "select[name=identity]", ".rcpts .rcpt"]
# ... and every element whose own text contains one of these (own addresses, user names)
PRIVATE_TEXT = [r"[\w.-]+@mailbox\.example", r"kasse@tsv-musterstadt\.example", r"^\s*(alex|jonas|mia)\s*(\(.*\))?\s*$"]
MARK_JS = """pats => {
  const res = pats.map(p => new RegExp(p, "i"));
  for (const el of document.querySelectorAll("body *")) {
    const own = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("");
    if (own.trim() && res.some(r => r.test(own))) el.style.filter = "blur(5px)";
  }
}"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# ------------------------------------------------------------- AI stand-in
ANSWER = ("Two recent messages pretended to be companies you know:\n\n"
          "#{a} claims to be MusterPay, but comes from musterpay-konto-hilfe.example – the link shows "
          "www.musterpay.example.com and opens somewhere else.\n\n"
          "#{b} imitates your parcel service (blitzpaket-zustellung.example instead of "
          "blitzpaket.example) and asks for a small fee.\n\n"
          "Neither is authenticated (no DKIM signature, no DMARC) and both are marked red. "
          "Don't click the links – delete them or report them as spam.")
OPINION = {"verdict": "suspicious",
           "summary": "Typical parcel scam: urgency, a small fee and a payment link to an unrelated domain.",
           "reasons": ["Asks for a fee to deliver a parcel – real carriers don't do that by mail.",
                       "The sender domain imitates the parcel service you normally get mail from.",
                       "Pressure: “within 24 hours”, otherwise the parcel goes back."]}


class FakeAI(BaseHTTPRequestHandler):
    """Answers like an OpenAI-compatible server: first a search, then the answer."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send({"data": [{"id": "demo-model"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        msgs = body.get("messages") or []
        if not any(m.get("role") == "tool" for m in msgs):
            calls = [{"id": f"c{i}", "type": "function",
                      "function": {"name": "get_message", "arguments": json.dumps({"id": i})}} for i in (PHISH, FAKE_PARCEL)]
            msg = {"role": "assistant", "content": "", "tool_calls": calls}
        else:
            msg = {"role": "assistant", "content": ANSWER.format(a=PHISH, b=FAKE_PARCEL)}
        self._send({"choices": [{"message": msg, "finish_reason": "stop"}]})

    def _send(self, data):
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


# ------------------------------------------------------------- demo contacts with pictures
# (name, organization, address, telephone, city, (background, skin, hair, shirt)) – all invented
PEOPLE = [
    ("Mara Sommer", "", "mara@sommer.example", "+49 30 23125 431", "Musterstadt", ("#f2b66d", "#f1c9a5", "#5a3825", "#2f6f8f")),
    ("Tobias Winter", "Winter & Söhne", "tobias@winter.example", "+49 30 23125 442", "Beispielhausen", ("#8fb8de", "#e0b18a", "#2b2b2b", "#3d4a5c")),
    ("Lena Frühling", "", "lena@fruehling.example", "", "Musterstadt", ("#b9dfa4", "#f3d2b3", "#c98a3c", "#a5475a")),
    ("Karl Herbst", "", "karl@herbst.example", "030 23125 455", "", ("#d98f5f", "#e8c3a0", "#d9d9d9", "#4f6b3a")),
    ("Nora Beispiel", "Atelier Nora", "nora@atelier-nora.example", "+49 30 23125 466", "", None),
]
ANNA_LOOK = ("#c9a7e0", "#f0c7a4", "#7a2f2f", "#f2f2f2")


def portrait(background: str, skin: str, hair: str, shirt: str) -> bytes:
    """A drawn head and shoulders, 1200 × 1200 – a picture of nobody."""
    import io

    from PIL import Image, ImageDraw, ImageFilter
    size = 1200
    img = Image.new("RGB", (size, size), background)
    d = ImageDraw.Draw(img)
    for y in range(size):                      # a soft fall of light from the top
        shade = int(70 * y / size)
        d.line([(0, y), (size, y)], fill=tuple(max(0, c - shade) for c in Image.new("RGB", (1, 1), background).getpixel((0, 0))))
    d.ellipse([-200, 640, 520, 1500], fill=tuple(min(255, c + 25) for c in img.getpixel((10, 700))))       # light in the back
    d.ellipse([170, 860, 1030, 1700], fill=shirt)                   # shoulders
    d.rounded_rectangle([520, 700, 680, 930], radius=60, fill=skin)  # neck
    d.ellipse([360, 250, 840, 790], fill=hair)                      # hair
    d.ellipse([400, 300, 800, 780], fill=skin)                      # face
    d.pieslice([360, 230, 840, 700], 180, 360, fill=hair)           # fringe
    d.ellipse([500, 520, 540, 560], fill="#2a2a2a")
    d.ellipse([660, 520, 700, 560], fill="#2a2a2a")
    d.arc([520, 580, 680, 700], 20, 160, fill="#8a4b3c", width=10)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def logo() -> bytes:
    """An invented company sign on white, as a logo drawn from a mail would lie in the address book."""
    import io

    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1024, 1024), "#ffffff")
    d = ImageDraw.Draw(img)
    d.ellipse([262, 262, 762, 762], fill="#0a6e8a")
    d.polygon([(512, 330), (640, 560), (560, 560), (610, 700), (410, 470), (500, 470)], fill="#ffd34d")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def demo_people(s, anna) -> None:
    """More contacts for the address book, most with a picture, one with a logo, one with none."""
    from sqlalchemy import select

    from mailanalyzer import contactedit, contactphoto
    from mailanalyzer.models import Contact, ContactAddress
    if anna is not None:
        contactphoto.put(s, anna, portrait(*ANNA_LOOK))
    works = s.scalar(select(Contact).where(Contact.name.like("Stadtwerke%")))
    if works is not None:
        contactphoto.put(s, works, logo())
    for name, org, address, phone, city, look in PEOPLE:
        c = Contact(name=name, given_name=name.split()[0], family_name=name.split()[-1], organization=org or None,
                    source="manual")
        c.addresses.append(ContactAddress(address=address, expect_mode="learn"))
        s.add(c)
        s.flush()
        if phone:
            contactedit.add_phone(c, phone, "mobile")
        if city:
            contactedit.apply(s, c, {"op": "add_postal", "value": {"street": "Beispielweg 3", "postal_code": "12345",
                                                                   "city": city, "label": "home"}})
        if look:
            contactphoto.put(s, c, portrait(*look))


# ------------------------------------------------------------- demo instance
def prepare(url: str, ai_port: int) -> str:
    """Users, login, contacts, AI – returns a session token for the admin."""
    factory = make_session_factory(make_engine(url))
    with session_scope(factory) as s, tenancy.system():
        admin = s.get(AppUser, tenancy.ADMIN_ID)
        admin.username, admin.display_name, admin.last_login_at = "alex", "Alex", utcnow()
    with tenancy.as_user(tenancy.ADMIN_ID):
        with session_scope(factory) as s:
            auth.set_password(s, "demo-password-only-for-screenshots")
            s.add(AuthCredential(kind="totp", name="Phone", data={"secret": auth.new_totp_secret(),
                                                                  "last_counter": -1}, pending=False))
            auth.save_settings(s, auth.AuthSettings(level="password_totp"))
        with session_scope(factory) as s:
            jonas, _ = users.create_user(s, "jonas", "Jonas", "user")
            users.finish_invite(s, jonas)
            jonas.last_login_at = utcnow() - timedelta(hours=3)
            users.create_user(s, "mia", "Mia", "user")         # invited, not signed in yet
            jid = jonas.id
        with session_scope(factory) as s:
            for mid in (ANNA, STADTWERKE):
                contacts.add_from_message(s, s.get(Message, mid))
            from sqlalchemy import select
            from mailanalyzer import contactedit
            from mailanalyzer.models import Contact
            anna = s.scalar(select(Contact).where(Contact.name.like("Anna%")))
            if anna is not None:       # telephone, postal address and birthday (all invented)
                for data in ({"op": "part", "field": "given_name", "value": "Anna"},
                             {"op": "part", "field": "family_name", "value": anna.name.split()[-1]},
                             {"op": "add_phone", "value": {"number": "+49 30 23125 417", "label": "mobile"}},
                             {"op": "add_phone", "value": {"number": "030 23125 400", "label": "home"}},
                             {"op": "add_postal", "value": {"street": "Musterstraße 12", "postal_code": "12345",
                                                            "city": "Musterstadt", "label": "home"}},
                             {"op": "birthday", "value": "17.05.1984"}):
                    contactedit.apply(s, anna, data)
            practice = Contact(name="Praxis Dr. Beispiel", organization="Praxis Dr. Beispiel", source="manual")
            s.add(practice)
            contactedit.add_phone(practice, "030 23125 120", "work")
            demo_people(s, anna)
            tags = {name: Tag(name=name, color=color) for name, color in TAGS}
            s.add_all(tags.values())
            s.flush()
            for mid, names in TAGGED.items():
                for name in names:
                    s.add(MessageTag(message_id=mid, tag_id=tags[name].id))
            s.add(AiProvider(kind="compatible", name="Local model", base_url=f"http://127.0.0.1:{ai_port}/v1",
                             model="demo-model", level="meta", active=True, shared=True))
            s.add(AiOpinion(message_id=FAKE_PARCEL, provider="Local model · demo-model", verdict=OPINION["verdict"],
                            summary=OPINION["summary"], reasons=OPINION["reasons"], level="text"))
        with session_scope(factory) as s, tenancy.system():   # sign-in through Home Assistant, a throw-away key
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            pub = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,
                                                                         serialization.PublicFormat.Raw)
            halogin.save(s, halogin.HaSettings(enabled=True, public_key=halogin._b64encode(pub),
                                               audience="https://mail.example"))
            halogin.add_link(s, "8f3c1e0a5b7d49e2a6c4f1d0b9e8a7c6", tenancy.ADMIN_ID, "Alex")
        with session_scope(factory) as s:
            token = auth.login_directly(s, "127.0.0.1", "screenshots")
    with tenancy.as_user(jid), session_scope(factory) as s:   # a login and a mailbox of the second user
        auth.set_password(s, "demo-password-only-for-screenshots")
        s.add(Account(id="jonas", name="Jonas", host="imap.mailbox.example", username="jonas@mailbox.example"))
        for mid in range(1, 180):
            grant(s, jid, mid)
    return token


def set_ui(url: str, config, **values) -> None:
    factory = make_session_factory(make_engine(url))
    with tenancy.as_user(tenancy.ADMIN_ID), session_scope(factory) as s:
        save_ui(s, config, {**effective_ui(s, config).model_dump(), **values})


def set_colors(url: str, value: dict) -> None:
    """Mailbox colours set in the app ("" = no colour); {} = back to config.yaml."""
    factory = make_session_factory(make_engine(url))
    with tenancy.as_user(tenancy.ADMIN_ID), session_scope(factory) as s:
        set_user_value(s, ACCOUNT_COLORS, value or None)


def wait_for(url: str, seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            urllib.request.urlopen(url + "/healthz", timeout=1)
            return
        except OSError:
            time.sleep(0.2)
    raise SystemExit("app did not start")


# ------------------------------------------------------------- pictures
BLUR_CSS = ", ".join(PRIVATE) + " { filter: blur(5px) !important; }"


def shoot(page, out: Path, name: str, *, full: bool = False, clip: dict | None = None) -> None:
    page.add_style_tag(content=BLUR_CSS)
    page.evaluate(MARK_JS, PRIVATE_TEXT)
    page.wait_for_timeout(300)
    path = out / f"{name}.png"
    page.screenshot(path=str(path), full_page=full, clip=clip)
    small(path)
    print("  ", name, flush=True)


def small(path: Path) -> None:
    """256 colours are plenty for UI pictures and keep the repository light."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    im.save(path, optimize=True)


def montage(tiles: list[Path], dest: Path) -> None:
    """Four pictures in a 2 × 2 grid at half size, with a thin gap."""
    from PIL import Image
    ims = [Image.open(p).convert("RGB") for p in tiles]
    w, h = ims[0].width // 2, ims[0].height // 2
    gap = 12
    sheet = Image.new("RGB", (2 * w + gap, 2 * h + gap), "white")
    for i, im in enumerate(ims):
        sheet.paste(im.resize((w, h), Image.Resampling.LANCZOS), ((i % 2) * (w + gap), (i // 2) * (h + gap)))
    sheet.save(dest)
    small(dest)
    for p in tiles:
        p.unlink()
    print("  ", dest.stem, flush=True)


def pictures(base: str, token: str, url: str, config, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    def ui(**values):
        set_ui(url, config, **values)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, bypass_csp=True,
                                  locale="en-US", timezone_id="Europe/Berlin")
        ctx.add_cookies([{"name": auth.COOKIE, "value": token, "url": base}])
        ctx.set_default_timeout(20_000)
        page = ctx.new_page()

        def go(path: str, wait: int = 600):
            page.goto(base + path, wait_until="load")
            page.wait_for_timeout(wait)
            if "/login" in page.url:
                raise SystemExit(f"signed out at {path}")

        for theme in ("light", "dark"):
            ui(language="en", theme=theme, view="simple")
            go(f"/mail?view=inbox&msg={PHISH}")
            shoot(page, out, f"mail-simple-{theme}")
        ui(theme="dark", view="expert")
        go(f"/mail?view=inbox&msg={STADTWERKE}&tab=auth")
        shoot(page, out, "mail-expert-dark")
        ui(theme="light")
        go(f"/mail?view=inbox&msg={PHISH}&tab=indicators")
        shoot(page, out, "mail-indicators")
        page.set_viewport_size({"width": 1280, "height": 1390})
        for theme in ("light", "dark"):
            ui(theme=theme)
            go("/stats", 1200)
            shoot(page, out, f"statistics-{theme}")
        page.set_viewport_size({"width": 1280, "height": 800})
        ui(theme="light", view="simple")
        go(f"/mail?view=inbox&msg={FAKE_PARCEL}")
        shoot(page, out, "mail-ai-opinion")
        go("/assistant")
        page.fill("textarea[name=question]", "Which messages last month pretended to be a company I know?")
        with page.expect_navigation():
            page.click("form.ask-form button[type=submit]")
        page.wait_for_timeout(600)
        shoot(page, out, "assistant")
        go(f"/compare?a={FAKE_PARCEL}&b=904")
        shoot(page, out, "compare")
        go("/settings/users")
        shoot(page, out, "users")
        go("/contacts")
        shoot(page, out, "contacts")
        go("/settings?tab=accounts")
        shoot(page, out, "settings-mailboxes", clip={"x": 0, "y": 0, "width": 1280, "height": 420})
        ui(compose_format="html")
        page.set_viewport_size({"width": 1280, "height": 1000})
        go("/settings?tab=display")
        shoot(page, out, "settings")
        page.set_viewport_size({"width": 1280, "height": 800})
        # the same list with and without mailbox colours (colours are optional, off by default)
        list_clip = {"x": 0, "y": 0, "width": 592, "height": 720}
        go("/mail?view=inbox")
        shoot(page, out, "list-colours", clip=list_clip)
        set_colors(url, {"privat": "", "verein": ""})
        go("/mail?view=inbox")
        shoot(page, out, "list-plain", clip=list_clip)
        set_colors(url, {})
        # writing a formatted reply
        ui(compose_format="html", reply_format="html")
        go("/mail?view=inbox")
        t = page.get_attribute("a.compose-link", "href").split("t=", 1)[1]
        go(f"/compose?reply={ANNA}&t={t}", 900)
        page.evaluate("html => { const e = document.querySelector('.html-editor');"
                      " e.innerHTML = html + e.innerHTML; }", REPLY)
        page.click(".html-editor b")
        shoot(page, out, "compose")
        # the built-in help, and an explanation on hover in the simple view
        ui(theme="light", palette="standard", pale=False, view="simple")
        go("/help/dkim")
        shoot(page, out, "help")
        go(f"/mail?view=inbox&msg={PHISH}&tab=auth")
        term = page.locator('table.compare [data-help="dmarc"]')
        term.scroll_into_view_if_needed()
        term.hover()
        page.wait_for_timeout(900)
        b = term.bounding_box()
        shoot(page, out, "explain", clip={"x": max(0, b["x"] - 30), "y": max(0, b["y"] - 150), "width": 560,
                                          "height": 520})
        # colour themes: the same message in four of them, put together into one picture
        tiles = []
        for theme, palette, pale in (("light", "standard", False), ("dark", "rainbow", False),
                                     ("light", "trans", True), ("dark", "violet", False)):
            ui(theme=theme, palette=palette, pale=pale, view="simple")
            go(f"/mail?view=inbox&msg={PHISH}")
            shoot(page, out, f"_theme-{palette}", clip={"x": 0, "y": 0, "width": 1280, "height": 560})
            tiles.append(out / f"_theme-{palette}.png")
        ui(theme="light", palette="standard", pale=False)
        montage(tiles, out / "themes.png")
        # phone
        phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                                    is_mobile=True, has_touch=True, bypass_csp=True, locale="en-US", timezone_id="Europe/Berlin")
        phone.add_cookies([{"name": auth.COOKIE, "value": token, "url": base}])
        page = phone.new_page()
        go("/mail?view=inbox")
        shoot(page, out, "phone-list")
        go(f"/mail?view=inbox&msg={PHISH}")
        shoot(page, out, "phone-message")
        browser.close()


def setup_pictures(out: Path) -> None:
    """The setup wizard of a fresh install: an empty database, nothing configured."""
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp(prefix="ma-setup-"))
    (tmp / "data").mkdir()
    (tmp / "config.yaml").write_text(f"data_dir: {tmp / 'data'}\n")
    port = free_port()
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp}/fresh.db", "MA_CONFIG": str(tmp / "config.yaml"),
           "MA_DATA_DIR": str(tmp / "data"), "MA_LOG_LEVEL": "warning"}
    env.pop("MA_SETUP", None)
    app = subprocess.Popen([sys.executable, str(ROOT / "tools/demo_brands.py"), "serve", "--role", "web", "--host",
                            "127.0.0.1", "--port", str(port)], env=env, cwd=ROOT,
                           stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{port}"
        wait_for(base)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1100, "height": 720}, device_scale_factor=2, bypass_csp=True,
                                    locale="en-US", timezone_id="Europe/Berlin")
            page.goto(base + "/setup")
            page.check("input[name=language][value=en]")
            with page.expect_navigation():
                page.click("form button[type=submit]")
            page.check("input[name=profile][value=client]")
            shoot(page, out, "setup-profile", clip={"x": 0, "y": 0, "width": 1100, "height": 470})
            page.goto(base + "/setup?step=welcome")
            shoot(page, out, "setup-welcome", clip={"x": 0, "y": 0, "width": 1100, "height": 640})
            browser.close()
    finally:
        app.terminate()
        app.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


def main(out_dir: str = "docs/screenshots") -> None:
    out = (ROOT / out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="ma-shots-"))
    data, url = tmp / "data", f"sqlite:///{tmp}/demo.db"
    subprocess.run([sys.executable, str(ROOT / "tools/demo_data.py"), url, str(data)], check=True, cwd=ROOT)
    ai_port, app_port = free_port(), free_port()
    server = ThreadingHTTPServer(("127.0.0.1", ai_port), FakeAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp / "config.yaml").write_text(CONFIG.format(data=data))
    env = {**os.environ, "DATABASE_URL": url, "MA_CONFIG": str(tmp / "config.yaml"), "MA_DATA_DIR": str(data),
           "DEMO_PASSWORD": "x", "MA_SETUP": "off", "MA_LOG_LEVEL": "info", "MA_ALLOW_PRIVATE_HOSTS": "1"}
    os.environ.update({k: env[k] for k in ("DATABASE_URL", "MA_DATA_DIR")})
    config = load_config(tmp / "config.yaml")
    token = prepare(url, ai_port)
    app = subprocess.Popen([sys.executable, str(ROOT / "tools/demo_brands.py"), "serve", "--role", "web", "--host",
                            "127.0.0.1", "--port", str(app_port)], env=env, cwd=ROOT,
                           stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{app_port}"
        wait_for(base)
        pictures(base, token, url, config, out)
    finally:
        app.terminate()
        app.wait(timeout=10)
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    setup_pictures(out)
    print(f"pictures in {out}")


CONFIG = """\
data_dir: {data}
compose:
  enabled: true
accounts:
  - id: privat
    name: Privat
    host: imap.mailbox.example
    username: alex@mailbox.example
    password_env: DEMO_PASSWORD
    color: "#0a84ff"
    mode: read_write
    trust_boundary: ["*.mailbox.example"]
    send:
      enabled: true
      smtp: {{host: smtp.mailbox.example, port: 465, security: tls}}
  - id: verein
    name: Verein
    host: imap.mailbox.example
    username: kasse@tsv-musterstadt.example
    password_env: DEMO_PASSWORD
    color: "#34c759"
    trust_boundary: ["*.mailbox.example"]
"""

if __name__ == "__main__":
    main(*sys.argv[1:])
