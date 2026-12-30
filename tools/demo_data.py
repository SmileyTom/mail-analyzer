"""Demo data for screenshots: fictional senders on .example domains.

    python tools/demo_data.py sqlite:///demo/demo.db demo/data

Creates two mailboxes with a few dozen real messages (DKIM-signed with a
throw-away key, analysed against a simulated DNS, so the checks show real
results – including two phishing mails and one OpenPGP-encrypted mail) and
several hundred older, synthetic messages for the statistics. Encryption is
switched on, with throw-away keys for the demo addresses. Nothing here belongs
to a real person or company.
"""

from __future__ import annotations

import base64
import random
import sys
from datetime import datetime, timedelta, timezone
from email.header import Header
from email.utils import format_datetime

import dkim
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mailanalyzer import cryptosend, keystore, pgpcrypt
from mailanalyzer.analysis import AnalysisRunner
from mailanalyzer.analysis.dns import DnsClient
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.db import init_db, make_engine, make_session_factory, session_scope
from mailanalyzer.models import Account, AnalysisResult, DomainTransport, Folder, Location, Message, grant
from mailanalyzer.tenancy import ADMIN_ID
from mailanalyzer.parsing import body_text, summarize
from mailanalyzer.storage import RawStore
from mailanalyzer.threads import key_from_raw
from mailanalyzer.unsubscribe import list_key

random.seed(7)
NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)
ME = "alex@mailbox.example"

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIV = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                         serialization.NoEncryption())
PUB = base64.b64encode(KEY.public_key().public_bytes(serialization.Encoding.DER,
                                                     serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

# domain: (display name, local part, DMARC policy or None, sign?, ip, newsletter?)
SENDERS = {
    "nordlicht-reisen.example": ("Nordlicht Reisen", "angebote", "reject", True, "192.0.2.10", True),
    "stadtwerke-musterstadt.example": ("Stadtwerke Musterstadt", "rechnung", "quarantine", True, "192.0.2.20", False),
    "blitzpaket.example": ("Blitzpaket", "sendung", "reject", True, "192.0.2.30", False),
    "tsv-musterstadt.example": ("TSV Musterstadt", "vorstand", None, False, "192.0.2.40", True),
    "mailbox.example": ("Anna Berg", "anna.berg", "reject", True, "192.0.2.50", False),
    "buchwurm-shop.example": ("Buchwurm", "service", "none", True, "192.0.2.60", True),
    "kino-am-markt.example": ("Kino am Markt", "programm", "quarantine", True, "192.0.2.70", True),
}
PHISH_IP = "203.0.113.66"


class DemoDns(DnsClient):
    """Simulated DNS: SPF, DKIM, DMARC and reverse DNS for the demo senders."""

    def __init__(self):
        super().__init__(timeout=1)
        self.records = {}
        for dom, (_n, _l, policy, _sign, ip, _nl) in SENDERS.items():
            self.records[(dom, "TXT")] = [f"v=spf1 ip4:{ip} -all"]
            self.records[(f"demo._domainkey.{dom}", "TXT")] = [f"v=DKIM1; k=rsa; p={PUB}"]
            if policy:
                self.records[(f"_dmarc.{dom}", "TXT")] = [f"v=DMARC1; p={policy}; rua=mailto:dmarc@{dom}"]
            rev = ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
            self.records[(rev, "PTR")] = [f"mail.{dom}"]
            self.records[(f"mail.{dom}", "A")] = [ip]

    def query(self, name, rtype):
        key = (name.lower().rstrip("."), rtype)
        return (list(self.records[key]), None) if key in self.records else ([], "NXDOMAIN")


def html_mail(title: str, text: str, button: tuple[str, str] | None = None, color: str = "#0a64d8") -> str:
    btn = (f'<p style="margin:24px 0"><a href="{button[1]}" style="background:{color};color:#fff;padding:12px 22px;'
           f'border-radius:6px;text-decoration:none;font-weight:600">{button[0]}</a></p>') if button else ""
    paras = "".join(f"<p>{p}</p>" for p in text.split("\n\n"))
    return (f'<div style="font-family:Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#222">'
            f'<h1 style="font-size:24px">{title}</h1>{paras}{btn}'
            f'<p style="color:#888;font-size:12px">Diese Mail ist ein Beispiel aus den Demo-Daten.</p></div>')


def demo_picture(sky: tuple, hill: tuple, sun: tuple, size=(960, 640)) -> bytes:
    """A drawn landscape as JPEG – the demo mails carry no photos of anybody."""
    import io

    from PIL import Image, ImageDraw
    w, h = size
    img = Image.new("RGB", size, sky)
    d = ImageDraw.Draw(img)
    for y in range(h):                           # the sky gets lighter towards the horizon
        k = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(c + (255 - c) * k * 0.6) for c in sky))
    d.ellipse([sun[0] - 60, sun[1] - 60, sun[0] + 60, sun[1] + 60], fill=(255, 236, 170))
    for i, shade in enumerate((0.75, 0.9, 1.0)):
        top = h * (0.5 + 0.12 * i)
        pts = [(0, h)] + [(x, top + 50 * ((x // 160 + i) % 2) + (x % 160) * (0.3 if (x // 160 + i) % 2 else -0.3))
                          for x in range(0, w + 1, 40)] + [(w, h)]
        d.polygon(pts, fill=tuple(int(c * shade) for c in hill))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82)
    return out.getvalue()


def demo_pdf(title: str, lines: list[str]) -> bytes:
    """One page of text."""
    def esc(t: str) -> bytes:
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace")
    text = b"BT /F1 22 Tf 72 760 Td (" + esc(title) + b") Tj ET\n"
    for i, line in enumerate(lines):
        text += b"BT /F1 12 Tf 72 %d Td (" % (720 - 20 * i) + esc(line) + b") Tj ET\n"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(text) + text + b"endstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def build_raw(dom: str, subject: str, html: str, when: datetime, *, name=None, local=None,
              to=ME, reply_to=None, ip=None, sign=None, newsletter=None, attachments=()) -> bytes:
    n, l, _p, s, i, nl = SENDERS.get(dom, (name, local, None, False, ip, False))
    name, local, ip = name or n, local or l, ip or i
    sign = s if sign is None else sign
    newsletter = nl if newsletter is None else newsletter
    frm = f"{local}@{dom}"
    known = dom in SENDERS
    policy = SENDERS[dom][2] if known else None
    # the demo provider's own verdict (documentation IPs are not "public", so
    # SPF takes the connecting IP from here, as with real providers)
    auth = (f"Authentication-Results: mx1.mailbox.example; "
            f"dkim={'pass' if sign else 'none'} header.d={dom}; "
            f"spf={'pass' if known else 'none'} smtp.mailfrom={dom}; "
            f"dmarc={('pass' if sign or known else 'none') if policy else 'none'} header.from={dom}; "
            f"iprev=pass policy.iprev={ip}")
    hdr = [auth,
        f"Return-Path: <bounce@{dom}>",
        f"Received: from mail.{dom} (mail.{dom} [{ip}]) by mx1.mailbox.example with ESMTPS "
        f"(TLS1_3:ECDHE_X25519__RSA_PSS_RSAE_SHA256__AES_256_GCM:256) id {random.randint(10**8, 10**9)}; "
        f"{format_datetime(when + timedelta(seconds=random.choice([1, 2, 3, 8, 40])))}",
        f"From: {name} <{frm}>",
        f"To: {to}",
        f"Subject: {subject}",
        f"Date: {format_datetime(when)}",
        f"Message-ID: <{random.randint(10**9, 10**10)}@{dom}>",
        "MIME-Version: 1.0",
        "Content-Type: text/html; charset=utf-8",
        "Content-Transfer-Encoding: 8bit",
    ]
    if reply_to:
        hdr.insert(4, f"Reply-To: {reply_to}")
    if newsletter:
        hdr.insert(4, f"List-Unsubscribe: <https://{dom}/abmelden>")
    raw = ("\r\n".join(hdr) + "\r\n\r\n" + html.replace("\n", "\r\n") + "\r\n").encode()
    if attachments:        # (file name, type, content): the text first, then the files
        mark = "demo-%d" % random.randint(10**9, 10**10)
        head = [h for h in hdr if not h.startswith(("Content-Type:", "Content-Transfer-Encoding:"))]
        head.append(f'Content-Type: multipart/mixed; boundary="{mark}"')
        parts = [f"--{mark}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\n"
                 + html.replace("\n", "\r\n") + "\r\n"]
        for filename, ctype, content in attachments:
            b64 = base64.encodebytes(content).decode().replace("\n", "\r\n")
            parts.append(f'--{mark}\r\nContent-Type: {ctype}; name="{filename}"\r\n'
                         f'Content-Disposition: attachment; filename="{filename}"\r\n'
                         f"Content-Transfer-Encoding: base64\r\n\r\n{b64}")
        raw = ("\r\n".join(head) + "\r\n\r\n" + "".join(parts) + f"--{mark}--\r\n").encode()
    if sign:
        sig = dkim.sign(raw, b"demo", dom.encode(), PRIV, include_headers=[b"from", b"to", b"subject", b"date",
                                                                            b"message-id"])
        raw = sig + raw
    return raw


ANNA = "anna.berg@mailbox.example"


def build_encrypted(recipient_public: bytes, when: datetime) -> bytes:
    """Anna's mail, PGP/MIME signed and encrypted (subject protected), her key in
    the Autocrypt header – as Thunderbird or this app would send it."""
    name, local, _p, _s, ip, _nl = SENDERS["mailbox.example"]
    anna = pgpcrypt.generate(ANNA)
    text = ("Hallo Alex,\r\n\r\nanbei wie besprochen die Kontonummer für die Nebenkosten – "
            "lieber verschlüsselt als im Klartext.\r\n\r\nLiebe Grüße\r\nAnna\r\n")
    plain = "\r\n".join([
        f"From: {name} <{ANNA}>", f"To: {ME}",
        "Subject: " + Header("Kontodaten für die Nebenkosten", "utf-8").encode(),
        f"Date: {format_datetime(when)}", f"Message-ID: <{random.randint(10**9, 10**10)}@mailbox.example>",
        "MIME-Version: 1.0", "Content-Type: text/plain; charset=utf-8", "Content-Transfer-Encoding: 8bit",
    ]).encode() + b"\r\n\r\n" + text.encode()
    enc = cryptosend.encrypt_mail(plain, [recipient_public], anna.public, anna.secret, protect_subject=True)
    enc = cryptosend.add_header(enc, cryptosend.autocrypt_header(ANNA, anna.public, True))
    hdr = [f"Authentication-Results: mx1.mailbox.example; dkim=pass header.d=mailbox.example; "
           f"spf=pass smtp.mailfrom=mailbox.example; dmarc=pass header.from=mailbox.example; "
           f"iprev=pass policy.iprev={ip}",
           "Return-Path: <bounce@mailbox.example>",
           f"Received: from mail.mailbox.example (mail.mailbox.example [{ip}]) by mx1.mailbox.example with ESMTPS "
           f"(TLS1_3:ECDHE_X25519__RSA_PSS_RSAE_SHA256__AES_256_GCM:256) id {random.randint(10**8, 10**9)}; "
           f"{format_datetime(when + timedelta(seconds=2))}"]
    raw = "\r\n".join(hdr).encode() + b"\r\n" + enc
    sig = dkim.sign(raw, b"demo", b"mailbox.example", PRIV,
                    include_headers=[b"from", b"to", b"subject", b"date", b"message-id", b"autocrypt"])
    return sig + raw


def encryption(factory, data_dir: str) -> bytes:
    """Encryption on, a key for each demo address; returns Alex's public key."""
    with session_scope(factory) as s:
        keystore.save_policy(s, keystore.EncryptionPolicy(enabled=True))
        _ring, ring_key = keystore.create_ring(s, ADMIN_ID, data_dir)
        public = keystore.create_key(s, ADMIN_ID, ring_key, ME).public_data
        keystore.create_key(s, ADMIN_ID, ring_key, "kasse@tsv-musterstadt.example")
        # transport security of the demo provider (looked up in the background in real life)
        s.add(DomainTransport(domain="mailbox.example", mta_sts="enforce", dane="valid", tls_rpt="yes",
                              details={"mta_sts": {"mode": "enforce", "mx_match": True}}, checks="mta_sts,dane,tls_rpt"))
        s.add(DomainTransport(domain="tsv-musterstadt.example", mta_sts="missing", dane="missing",
                              tls_rpt="missing", details={}, checks="mta_sts,dane,tls_rpt"))
    return public


def real_messages(alex_public: bytes) -> list[tuple[str, bytes, str]]:
    """(folder, raw, account) – the messages shown in the list."""
    t = lambda h, m=0, d=0: (NOW - timedelta(days=d)).replace(hour=h, minute=m)  # noqa: E731
    out = [
        ("INBOX", build_raw(
            "musterpay-konto-hilfe.example", "Ihr Konto wurde vorübergehend eingeschränkt",
            html_mail("Handeln Sie jetzt", "Sehr geehrter Kunde,\n\nwir haben ungewöhnliche Aktivitäten in "
                      "Ihrem Konto festgestellt. Bitte bestätigen Sie Ihre Daten innerhalb von 24 Stunden, "
                      "sonst wird Ihr Konto dauerhaft gesperrt.",
                      ("Konto bestätigen", "https://musterpay-konto-hilfe.example/login"), "#1f4e8c")
            .replace(">Konto bestätigen<", ">www.musterpay.example.com/bestaetigen<"),
            t(9, 41), name="MusterPay Service", local="service", ip=PHISH_IP, sign=False,
            reply_to="musterpay.hilfe@freemail.example"), "privat"),
        ("INBOX", build_raw("nordlicht-reisen.example", "Polarlichter live erleben – 15 % Frühbucherrabatt",
                            html_mail("Ab in den Norden", "Eine Woche Lappland mit Hundeschlitten und "
                                      "Polarlicht-Garantie.\n\nNur bis Sonntag: 15 % Frühbucherrabatt.",
                                      ("Reise ansehen", "https://nordlicht-reisen.example/lappland")),
                            t(9, 12)), "privat"),
        ("INBOX", build_raw("mailbox.example", "Fotos vom Wochenende",
                            html_mail("Hallo Alex,", "hier sind die Fotos vom Ausflug – war ein schöner Tag!\n\n"
                                      "Liebe Grüße\nAnna"), t(8, 55), attachments=[
                                ("see-am-morgen.jpg", "image/jpeg", demo_picture((70, 130, 200), (60, 120, 80), (760, 150))),
                                ("gipfel.jpg", "image/jpeg", demo_picture((240, 150, 90), (90, 80, 110), (220, 210))),
                                ("rast-am-bach.jpg", "image/jpeg", demo_picture((120, 170, 210), (110, 140, 60), (480, 120))),
                                ("wanderroute.pdf", "application/pdf",
                                 demo_pdf("Wanderroute", ["Start: Parkplatz am See, 9:30 Uhr", "Gipfel: gegen 12 Uhr",
                                                          "Rast am Bach, dann zurück - etwa 14 km"])),
                            ]), "privat"),
        ("INBOX", build_raw("blitzpaket.example", "Ihre Sendung kommt heute zwischen 14 und 16 Uhr",
                            html_mail("Ihre Sendung ist unterwegs", "Sendungsnummer BP 4711 0815.\n\n"
                                      "Zustellung heute zwischen 14:00 und 16:00 Uhr.",
                                      ("Sendung verfolgen", "https://blitzpaket.example/s/47110815")),
                            t(8, 20)), "privat"),
        ("INBOX", build_raw(
            "blitzpaket-zustellung.example", "Zustellung fehlgeschlagen – Gebühr offen",
            html_mail("Zustellung nicht möglich", "Ihr Paket konnte nicht zugestellt werden. Bitte zahlen Sie "
                      "die Nachsendegebühr von 1,99 €.",
                      ("Gebühr bezahlen", "https://kurz.example/x7Gq"), "#f28c28"),
            t(7, 48), name="Blitzpaket Zustellung", local="zustellung", ip="198.51.100.23", sign=False), "privat"),
        ("INBOX", build_raw("stadtwerke-musterstadt.example", "Ihre Jahresabrechnung 2026",
                            html_mail("Ihre Jahresabrechnung", "Die Abrechnung steht im Kundenportal für Sie "
                                      "bereit.\n\nGuthaben: 42,17 €.",
                                      ("Zum Kundenportal", "https://stadtwerke-musterstadt.example/portal")),
                            t(7, 5)), "privat"),
        ("INBOX", build_raw("kino-am-markt.example", "Das Kinoprogramm dieser Woche",
                            html_mail("Neu im Kino", "Donnerstag Premiere, Sonntag Familienkino.",
                                      ("Programm ansehen", "https://kino-am-markt.example/programm")),
                            t(18, 30, 1)), "privat"),
        ("INBOX", build_raw("buchwurm-shop.example", "Neue Krimis für lange Abende",
                            html_mail("Lesetipps", "Fünf neue Krimis, die wir lieben.",
                                      ("Zu den Büchern", "https://buchwurm-shop.example/krimi")),
                            t(16, 2, 1)), "privat"),
        ("INBOX", build_raw("tsv-musterstadt.example", "Einladung zur Jahreshauptversammlung",
                            html_mail("Liebe Mitglieder,", "die Jahreshauptversammlung findet am Freitag "
                                      "um 19 Uhr im Vereinsheim statt."),
                            t(20, 15, 1), to="kasse@tsv-musterstadt.example"), "verein"),
        ("INBOX", build_raw("mailbox.example", "Re: Termin Trainingslager",
                            html_mail("Hi,", "passt bei mir – ich bringe die Bälle mit."),
                            t(19, 40, 2), to="kasse@tsv-musterstadt.example"), "verein"),
        ("INBOX", build_encrypted(alex_public, t(9, 2)), "privat"),       # last: the ids above stay
    ]
    return out


SYN_DOMAINS = [("nordlicht-reisen.example", 30), ("stadtwerke-musterstadt.example", 8), ("blitzpaket.example", 22),
               ("tsv-musterstadt.example", 12), ("buchwurm-shop.example", 18), ("kino-am-markt.example", 14),
               ("mailbox.example", 10), ("bank-musterstadt.example", 9), ("cloudspeicher.example", 7),
               ("musterpay-konto-hilfe.example", 3), ("musterkauf-gewinnspiel.example", 2), ("altkunden.example", 6)]
SYN_PHISH = {"musterpay-konto-hilfe.example": "MusterPay", "musterkauf-gewinnspiel.example": "MusterKauf"}
SYN_POLICY = {"nordlicht-reisen.example": "reject", "stadtwerke-musterstadt.example": "quarantine",
              "blitzpaket.example": "reject", "buchwurm-shop.example": "none", "kino-am-markt.example": "quarantine",
              "mailbox.example": "reject", "bank-musterstadt.example": "reject", "cloudspeicher.example": "reject",
              "altkunden.example": "none"}
TRICKS = ["URL-Kürzer verschleiert das Ziel", "Anzeigename nennt eine fremde Domain",
          "Passwortgeschütztes Archiv (Virenscanner sehen nichts)", "Internationalisierte Domain (Punycode)"]


def demo_config(data_dir: str) -> AppConfig:
    """The two demo mailboxes; the trust boundary marks the demo provider's MX."""
    acc = dict(host="imap.mailbox.example", password_env="DEMO_PASSWORD", trust_boundary=["*.mailbox.example"])
    return AppConfig(data_dir=data_dir, accounts=[
        AccountConfig(id="privat", name="Privat", username=ME, mode="read_write", **acc),
        AccountConfig(id="verein", name="Verein", username="kasse@tsv-musterstadt.example", **acc)])


def main(url: str, data_dir: str) -> None:
    from demo_brands import register
    register()                      # fictional brands only (tools/demo_brands.py)
    engine = make_engine(url)
    init_db(engine)
    factory = make_session_factory(engine)
    store = RawStore(f"{data_dir}/raw")
    with session_scope(factory) as s:
        s.add(Account(id="privat", name="Privat", host="imap.mailbox.example", username=ME))
        s.add(Account(id="verein", name="Verein", host="imap.mailbox.example", username="kasse@tsv-musterstadt.example"))
        folders = {}
        for i, (acc, name) in enumerate([("privat", "INBOX"), ("privat", "Archiv"), ("privat", "Newsletter"),
                                         ("privat", "Rechnungen"), ("privat", "Spam"), ("verein", "INBOX"),
                                         ("verein", "Archiv")], 1):
            special = {"Spam": "\\Junk", "INBOX": "INBOX", "Archiv": "\\Archive"}.get(name)
            s.add(Folder(id=i, account_id=acc, name=name, special_use=special))
            folders[(acc, name)] = i
    mid = 0
    uid = 1000
    # older synthetic messages for the statistics (no raw files)
    with session_scope(factory) as s:
        for _ in range(900):
            mid += 1
            uid += 1
            dom = random.choices([d for d, _ in SYN_DOMAINS], weights=[w for _, w in SYN_DOMAINS])[0]
            brand = SYN_PHISH.get(dom)
            pol = SYN_POLICY.get(dom)
            dm = "fail" if brand else ("pass" if pol else "none")
            risk = "high" if brand else random.choices(["ok", "warn"], weights=[88, 12])[0]
            day = random.randint(2, 180)
            hour = min(23, max(6, int(random.gauss(13, 4))))
            date = (NOW - timedelta(days=day)).replace(hour=hour, minute=random.randint(0, 59))
            size = random.randint(4_000, 90_000) + (random.random() < 0.15) * random.randint(100_000, 3_000_000)
            name = brand or SENDERS.get(dom, (dom.split(".")[0].title(),))[0]
            acc = "verein" if dom == "tsv-musterstadt.example" else "privat"
            folder = ("Spam" if brand else random.choice(["Archiv", "Newsletter", "Rechnungen"])) if acc == "privat" \
                else "Archiv"
            s.add(Message(id=mid, sha256=f"{mid:064x}", size=size, source="imap", from_addr=f"info@{dom}",
                          from_name=name, subject="Archivierte Mail", auth_dmarc=dm,
                          auth_dkim="fail" if brand else "pass", auth_spf="softfail" if brand else "pass",
                          content_risk=risk, analysis_version=99, analyzed_at=date + timedelta(minutes=1),
                          is_list=dom in ("nordlicht-reisen.example", "buchwurm-shop.example",
                                          "kino-am-markt.example", "tsv-musterstadt.example"),
                          has_attachments=size > 100_000, date=date, first_seen_at=date))
            s.flush()
            grant(s, ADMIN_ID, mid)
            s.add(Location(message_id=mid, folder_id=folders[(acc, folder)], uidvalidity=1, uid=uid, flags="\\Seen"))
            s.add(AnalysisResult(message_id=mid, module="dmarc", status="none" if not pol and not brand else dm,
                                 result={"from_domain": dom, "org_domain": dom, "effective_policy": pol or "none"}))
            bits = 1024 if dom == "altkunden.example" else 2048
            s.add(AnalysisResult(message_id=mid, module="dkim", status="pass", result={
                "signatures": [] if brand else [{"d": dom, "s": "demo", "key": {"k": "rsa", "bits": bits}}]}))
            tls = None if brand or random.random() < 0.04 else random.choice(["TLS1_3", "TLS1_3", "TLS1_2"])
            s.add(AnalysisResult(message_id=mid, module="received", status="ok", result={
                "hops": [{"from_ip": "192.0.2.1", "public_ip": True, "tls": tls}],
                "total_seconds": random.choice([1, 1, 2, 3, 4, 6, 9, 15, 40, 120, 700])}))
            findings = ([{"level": "high", "title": "Angezeigter Link ≠ echtes Ziel"},
                         {"level": "high", "title": "Reply-To führt zu anderer Domain (Freemail)"}] if brand else
                        [{"level": "warn", "title": random.choice(TRICKS)}] if risk == "warn" else [])
            s.add(AnalysisResult(message_id=mid, module="indicators", status=risk, result={"findings": findings}))
    # the messages shown in the list: real, signed and analysed
    alex_public = encryption(factory, data_dir)
    ids = []
    with session_scope(factory) as s:
        for folder, raw, acc in real_messages(alex_public):
            mid += 1
            uid += 1
            sha = store.put(raw)
            sm = summarize(raw)
            s.add(Message(id=mid, sha256=sha, size=len(raw), source="imap", message_id=sm.message_id,
                          subject=sm.subject, from_name=sm.from_name, from_addr=sm.from_addr, to_addrs=sm.to_addrs,
                          date=sm.date, has_attachments=sm.has_attachments, snippet=sm.snippet,
                          body_text=body_text(raw), thread_key=key_from_raw(raw), first_seen_at=sm.date or NOW,
                          is_list=b"List-Unsubscribe" in raw,
                          list_key=list_key("", sm.from_addr) if b"List-Unsubscribe" in raw else None))
            s.flush()
            grant(s, ADMIN_ID, mid)
            s.add(Location(message_id=mid, folder_id=folders[(acc, folder)], uidvalidity=1, uid=uid,
                           internaldate=sm.date))
            ids.append(mid)
    # SPF is evaluated by pyspf with real DNS – for the fictional domains use the demo records
    from mailanalyzer.analysis import spfcheck

    def demo_spf(ip, sender, helo, timeout):
        sender_domain = sender.rpartition("@")[2].lower()
        if sender_domain not in SENDERS:
            return "none", "kein SPF-Record (Demo)", False
        ok = SENDERS[sender_domain][4] == ip
        return ("pass", "sender SPF authorized", False) if ok else ("fail", "not authorized (Demo)", False)

    spfcheck.check_spf = demo_spf
    runner = AnalysisRunner(demo_config(data_dir), factory, store, dns_client=DemoDns())
    for i in ids:
        runner.analyze_message(i)
    print(f"demo data: {mid} messages ({len(ids)} with content)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
