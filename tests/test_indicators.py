from __future__ import annotations

import io
import zipfile
from email.message import EmailMessage

from sqlalchemy import select

from mailanalyzer.analysis import PIPELINE_VERSION, AnalysisRunner, analyze_raw
from mailanalyzer.config import AppConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import AnalysisResult, Message

from test_analysis import TRUST, FakeDns, dns_for_sender, fake_spf, signed_mail  # noqa: F401

DELIVERY = (
    "Received: from mx1.provider.example (mx1.provider.example [10.0.0.5]) by store.provider.example "
    "with LMTP; Mon, 03 Mar 2025 10:00:05 +0000\r\n"
    "Received: from {helo} ({rdns}[{ip}]) by mx1.provider.example with ESMTPS "
    "(version=TLS1_3 cipher=TLS_AES_256_GCM_SHA384); Mon, 03 Mar 2025 10:00:02 +0000\r\n"
)


def mail(html: str | None = None, text: str = "Hallo", from_="Alice <alice@sender.example>",
         reply_to: str | None = None, attachments=(), date="Mon, 03 Mar 2025 10:00:00 +0000",
         helo="mail.sender.example", rdns="mail.sender.example ", ip="80.1.2.10") -> bytes:
    m = EmailMessage()
    m["From"] = from_
    m["To"] = "bob@provider.example"
    m["Subject"] = "Test"
    m["Date"] = date
    if reply_to:
        m["Reply-To"] = reply_to
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    for name, ctype, data in attachments:
        main, sub = ctype.split("/")
        m.add_attachment(data, maintype=main, subtype=sub, filename=name)
    head = DELIVERY.format(helo=helo, rdns=rdns, ip=ip).encode()
    return head + m.as_bytes().replace(b"\n", b"\r\n")


def analyze(raw, dns=None, modules=("received", "indicators")):
    from mailanalyzer.parsing import summarize
    res, _ = analyze_raw(raw, dns or FakeDns({}), list(modules), TRUST, summarize(raw).date)
    return res


def titles(res, level=None):
    return [f["title"] for f in res["indicators"].data["findings"] if level in (None, f["level"])]


def zip_bytes(files: dict[str, bytes], encrypt: set[str] = frozenset()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    raw = bytearray(buf.getvalue())
    # mark entries as encrypted (flag bit 0) in local and central headers
    for sig in (b"PK\x03\x04", b"PK\x01\x02"):
        start = 0
        while (i := raw.find(sig, start)) != -1:
            off = 6 if sig == b"PK\x03\x04" else 8
            name_off = 30 if sig == b"PK\x03\x04" else 46
            n = int.from_bytes(raw[i + (26 if sig == b"PK\x03\x04" else 28):][:2], "little")
            if raw[i + name_off:i + name_off + n].decode() in encrypt:
                raw[i + off] |= 1
            start = i + 4
    return bytes(raw)


def test_clean_mail_is_ok():
    res = analyze(mail(html='<p>Hi <a href="https://www.sender.example/x">www.sender.example</a></p>'))
    assert res["indicators"].status == "ok" and titles(res) == []
    assert res["indicators"].data["link_domains"] == [["www.sender.example", 1]] or \
        res["indicators"].data["link_domains"] == [("www.sender.example", 1)]


def test_classic_phishing_is_high():
    html = ('<a href="http://203.0.113.7/login">https://www.paypal.com/signin</a>'
            '<a href="https://evil.example/x">www.sparkasse.de</a>'
            '<form action="http://evil.example/post"><input type="password" name="pw"></form>')
    res = analyze(mail(html=html, from_='"service@paypal.com" <x@evil.example>',
                       reply_to="helpdesk@gmail.com",
                       attachments=[("Rechnung.pdf.exe", "application/octet-stream", b"MZ\x90\x00"),
                                    ("Scan‮fdp.exe", "application/octet-stream", b"MZ")]))
    assert res["indicators"].status == "high"
    high = titles(res, "high")
    for expected in ("Link auf eine IP-Adresse statt Domain", "Angezeigter Link ≠ echtes Ziel",
                     "Formular in der Mail mit Passwortfeld", "Formular sendet unverschlüsselt (http)",
                     "Anzeigename enthält eine andere E-Mail-Adresse", "Reply-To führt zu anderer Domain (Freemail)",
                     "Ausführbarer Dateityp .exe", "Doppelte Endung",
                     "Unsichtbare Richtungszeichen im Dateinamen"):
        assert expected in high, expected


def test_tracking_link_of_sender_is_only_a_hint():
    html = '<a href="https://click.sender.example/r/123">www.example.org/angebot</a>'
    res = analyze(mail(html=html))
    assert res["indicators"].status == "warn"
    assert titles(res, "warn") == ["Angezeigter Link ≠ echtes Ziel"]


def test_zip_with_password_and_executable():
    data = zip_bytes({"rechnung.js": b"x", "info.txt": b"y"}, encrypt={"rechnung.js"})
    res = analyze(mail(attachments=[("rechnung.zip", "application/zip", data)]))
    assert "Archiv enthält ausführbare Dateien" in titles(res, "high")
    assert "Passwortgeschütztes Archiv (Virenscanner sehen nichts)" in titles(res, "warn")


def test_disguised_exe_and_type_mismatch():
    res = analyze(mail(attachments=[("bild.jpg", "image/jpeg", b"MZ\x90\x00"),
                                    ("doc.txt", "application/pdf", b"%PDF")]))
    assert "Windows-Programm mit harmloser Endung" in titles(res, "high")
    assert "Dateiendung passt nicht zum Content-Type" in titles(res, "warn")


def test_received_anomalies():
    res = analyze(mail(date="Mon, 03 Mar 2025 12:00:00 +0000", helo="mx9.provider.example",
                       rdns="dsl-1.evil.example ", ip="80.1.2.10"))
    texts = [a["text"] for a in res["received"].data["anomalies"]]
    assert any("nach dem ersten Received" in t for t in texts)
    assert any("gibt sich als Provider-Server aus" in t for t in texts)
    assert res["received"].status == "warn"
    assert res["received"].data["entry_index"] is not None
    res = analyze(mail(helo="laptop", rdns="", ip="80.1.2.10"))
    texts = [a["text"] for a in res["received"].data["anomalies"]]
    assert any("kein Reverse-DNS" in t for t in texts)
    assert any("kein vollständiger Hostname" in t for t in texts)


def test_received_clean_route_has_no_warnings():
    res = analyze(mail())
    assert [a for a in res["received"].data["anomalies"] if a["level"] == "warn"] == []


def bimi_dns(dmarc: str, bimi: str | None):
    records = dict(dns_for_sender(dmarc).records)
    if bimi:
        records[("default._bimi.sender.example", "TXT")] = [bimi]
    return FakeDns(records)


def test_bimi(fake_spf):  # noqa: F811
    logo = "v=BIMI1; l=https://sender.example/logo.svg; a=https://sender.example/vmc.pem"
    res, _ = analyze_raw(signed_mail(), bimi_dns("v=DMARC1; p=reject", logo),
                         ["received", "auth_results", "dkim", "spf", "dmarc", "bimi"], TRUST)
    assert res["bimi"].status == "pass" and res["bimi"].data["vmc"]
    res, _ = analyze_raw(signed_mail(), bimi_dns("v=DMARC1; p=none", logo),
                         ["received", "auth_results", "dkim", "spf", "dmarc", "bimi"], TRUST)
    assert res["bimi"].status == "fail" and "quarantine/reject" in res["bimi"].summary
    res, _ = analyze_raw(signed_mail(), bimi_dns("v=DMARC1; p=reject", None), ["bimi"], TRUST)
    assert res["bimi"].status == "none"


def test_upgrade_runs_only_new_modules(factory, store, fake_spf):  # noqa: F811
    raw = (b"DKIM-Signature: v=1; a=rsa-sha256; d=old.example; s=sel; h=from; bh=AAAA; b=AAAA\r\n"
           + mail(html='<a href="http://198.51.100.9/">Login</a>'))
    sha = store.put(raw)
    with session_scope(factory) as s:
        msg = Message(sha256=sha, size=len(raw), source="upload", analysis_version=1,
                      auth_dkim="pass", subject="x")
        s.add(msg)
        s.flush()
        s.add(AnalysisResult(message_id=msg.id, module="dkim", status="pass", summary="old",
                             result={"signatures": [{"d": "old.example", "s": "sel", "a": "rsa-sha256",
                                                     "result": "pass"}]}))
        mid = msg.id
    dns = FakeDns({})
    runner = AnalysisRunner(AppConfig(accounts=[]), factory, store, dns_client=dns)
    runner.analyze_message(mid)
    with factory() as s:
        msg = s.get(Message, mid)
        mods = sorted(s.scalars(select(AnalysisResult.module).where(AnalysisResult.message_id == mid)))
        dkim = s.scalar(select(AnalysisResult).where(AnalysisResult.message_id == mid, AnalysisResult.module == "dkim"))
        assert msg.content_risk == "high" and msg.auth_dkim == "pass" and msg.analysis_version == PIPELINE_VERSION
        # the kept verification replaced the stored row instead of being added next to it
        assert dkim.result.get("kept") and dkim.result["signatures"][0]["d"] == "old.example"
    assert mods == ["arc", "auth_results", "bimi", "dkim", "dmarc", "dns", "e2e", "indicators", "received",
                    "spf", "transport"]
    assert not any("_domainkey" in q[0] for q in dns.queries)  # DKIM not re-verified, its old result kept
    with session_scope(factory) as s:                           # a second run: still one row per module
        s.get(Message, mid).analysis_version = 1
    runner.analyze_message(mid)
    runner.analyze_message(mid, full=True)
    with factory() as s:
        again = sorted(s.scalars(select(AnalysisResult.module).where(AnalysisResult.message_id == mid)))
    assert again == mods


def test_sentence_is_not_a_domain_and_esp_tracking_is_a_hint():
    html = ('<a href="https://w.linkhd.co/x">Nebenwirkungen. Das</a>'
            '<a href="https://5o2x1.r.ag.d.sendibm3.com/y">jameshype.com</a>')
    res = analyze(mail(html=html, from_="J <news@jameshype.com>"))
    assert titles(res, "high") == []
    assert titles(res, "warn") == ["Angezeigter Link ≠ echtes Ziel"]


def test_freemail_reply_to_is_only_a_hint_when_dmarc_passes(fake_spf):  # noqa: F811
    raw = signed_mail().replace(b"From: Alice", b"Reply-To: x@gmail.com\r\nFrom: Alice")
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "auth_results", "dkim", "spf", "dmarc",
                                                 "indicators"], TRUST)
    assert res["dmarc"].status == "pass"
    assert titles(res, "warn") == ["Reply-To führt zu anderer Domain (Freemail)"]
