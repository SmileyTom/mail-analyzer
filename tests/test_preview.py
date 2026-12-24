"""Previews of attachments: what is shown, to whom, and how the frame for PDF files is locked in."""

from __future__ import annotations

import base64
import hashlib
import re
import struct
from email.message import EmailMessage
from pathlib import Path

import pytest

from mailanalyzer import contacts as cs, preview
from mailanalyzer.models import AnalysisResult
from mailanalyzer.web import previewweb
from mailanalyzer.web.assets import STATIC
from test_contacts import client, mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")
PDF = b"%PDF-1.4\nx"


def png(w=3, h=2):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x02\0\0\0"


def jpeg(w=3, h=2, before=b""):
    return b"\xff\xd8\xff\xe0\x00\x04ab" + before + b"\xff\xc2\x00\x0b\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00"


def gif(w=3, h=2):
    return b"GIF89a" + struct.pack("<HH", w, h) + b"\0\0\0"


def webp(kind, body):
    return b"RIFF\x64\0\0\0WEBP" + kind + b"\x20\0\0\0" + body.ljust(20, b"\0")


@pytest.mark.parametrize("data, kind", [
    (png(), "image/png"), (gif(), "image/gif"), (jpeg(), "image/jpeg"), (jpeg(before=b"\xff\xff\xe1\x00\x02"), "image/jpeg"),
    (webp(b"VP8X", b"\0" * 4 + b"\x02\0\0\x01\0\0"), "image/webp"),
    (webp(b"VP8 ", b"\0\0\0\x9d\x01\x2a\x03\0\x02\0"), "image/webp"),
    (webp(b"VP8L", b"\x2f\x02\x40\0\0"), "image/webp"), (PDF, preview.PDF),
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", None), (b"<html>", None), (b"", None), (b"MZ" + PDF, None),
    (png(0, 5), None), (png(10_000, 10_000), None), (jpeg(65_000, 65_000), None), (gif(60_000, 60_000), None),
    (webp(b"VP8X", b"\0" * 4 + b"\xff" * 6), None), (webp(b"XXXX", b""), None),
    (b"\x89PNG\r\n\x1a\n", None), (b"\xff\xd8\xff", None), (b"\xff\xd8\xff\xe0\x00\x00" * 9, None), (b"GIF89a", None),
    (b"RIFF\0\0\0\0WAVE", None)])
def test_first_bytes_decide(data, kind):
    assert preview.kind_of(data) == kind


def test_large_files_are_downloads(monkeypatch):
    monkeypatch.setattr(preview, "MAX_IMAGE", 10)
    monkeypatch.setattr(preview, "MAX_PDF", 5)
    assert preview.kind_of(png()) is None and preview.kind_of(PDF) is None


# ------------------------------------------------------------------ in the app
def setup(client, files, dmarc="pass", contact=True, findings=None, risky=None):    # noqa: F811
    m = EmailMessage()
    m["From"], m["Subject"] = "Anna Berg <anna@example.org>", "Dateien"
    m.set_content("Hallo")
    for name, data, ctype in files:
        m.add_attachment(data, maintype=ctype.split("/")[0], subtype=ctype.split("/")[1], filename=name)
    with client.app.state.factory() as s:
        x = mail(s, dmarc=dmarc)
        x.sha256 = client.app.state.store.put(m.as_bytes())
        s.add(AnalysisResult(message_id=x.id, module="indicators", status="ok", created_at=x.date,
                             result={"findings": findings or [], "attachments": risky or []}))
        if contact:
            cs.add_from_message(s, x)
        s.commit()
        return x.id


FILES = [("a.png", png(), "image/png"), ("b.pdf", PDF, "application/pdf"),
         ("c.png", b"<svg onload=alert(1)>", "image/png"), ("d.zip", b"PK", "application/zip")]


def test_shown_with_fixed_type_and_locked(client):      # noqa: F811
    mid = setup(client, FILES)
    page = client.get(f"/messages/{mid}/pane").text
    assert re.findall(r'data-kind="(\w+)" data-src="([^"]+)"', page) == [
        ("image", f"/messages/{mid}/preview/2"), ("pdf", f"/messages/{mid}/preview/3")]
    assert page.count("data-auto") == 2 and f"/messages/{mid}/parts/2" in page
    r = client.get(f"/messages/{mid}/preview/2")
    assert r.content == png() and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"
    r = client.get(f"/messages/{mid}/preview/3")        # opened directly: a download, never the browser's viewer
    assert r.content == PDF and r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment")
    assert client.get(f"/messages/{mid}/preview/4").status_code == 415
    assert client.get(f"/messages/{mid}/preview/1").status_code == 415
    for path in ("99", "e2", "x"):
        assert client.get(f"/messages/{mid}/preview/{path}").status_code == 404
    assert client.get("/messages/99999/preview/2").status_code == 404
    assert client.get(f"/messages/{mid}/parts/2").headers["content-type"] == "application/octet-stream"


def test_by_itself_only_for_confirmed_contacts(client):     # noqa: F811
    from mailanalyzer.settings import save_ui
    mid = setup(client, FILES, contact=False)
    page = client.get(f"/messages/{mid}/pane").text
    assert "att-show" in page and "data-auto" not in page
    mid = setup(client, FILES)
    with client.app.state.factory() as s:
        save_ui(s, client.app.state.config, {"contact_preview": False})
        s.commit()
    page = client.get(f"/messages/{mid}/pane").text
    assert "att-show" in page and "data-auto" not in page


def test_an_unseen_address_of_a_domain_is_not_confirmed(client):    # noqa: F811
    from mailanalyzer.models import ContactAddress
    mid = setup(client, FILES)
    with client.app.state.factory() as s:
        s.query(ContactAddress).update({"auto_added": True, "reviewed_at": None})
        s.commit()
    assert "data-auto" not in client.get(f"/messages/{mid}/pane").text


def test_nothing_of_red_mail(client):       # noqa: F811
    bad = [{"level": "high", "area": "link", "title": "x", "detail": "", "code": "x"}]
    mid = setup(client, FILES, dmarc="fail", findings=bad)
    assert "att-show" not in client.get(f"/messages/{mid}/pane").text
    assert client.get(f"/messages/{mid}/preview/2").status_code == 403


def test_nothing_of_a_suspicious_attachment(client):        # noqa: F811
    mid = setup(client, FILES, risky=[{"path": "2", "name": "a.png", "findings": ["x"], "level": "warn"}])
    page = client.get(f"/messages/{mid}/pane").text
    assert page.count('class="att-show"') == 1 and "/preview/2" not in page
    assert client.get(f"/messages/{mid}/preview/2").status_code == 403
    assert client.get(f"/messages/{mid}/preview/3").status_code == 200


def test_checked_at_once_while_the_analysis_is_to_come(client):     # noqa: F811
    from mailanalyzer.models import Message
    mid = setup(client, [("a.jpg", png(), "image/png"), ("b.png", png(), "image/png")])     # one name does not fit
    with client.app.state.factory() as s:
        s.get(Message, mid).analysis_version = 0
        s.commit()
    page = client.get(f"/messages/{mid}/pane").text
    assert "/preview/2" not in page and "/preview/3" in page and "data-auto" not in page
    assert client.get(f"/messages/{mid}/preview/2").status_code == 403


def test_the_frame_is_locked_in(client):       # noqa: F811
    r = client.get("/preview/frame")
    csp = dict(p.strip().partition(" ")[::2] for p in r.headers["content-security-policy"].split(";"))
    assert csp["default-src"] == csp["connect-src"] == csp["form-action"] == csp["base-uri"] == "'none'"
    assert csp["sandbox"] == "allow-scripts" and csp["frame-ancestors"] == "'self'"
    assert "'unsafe-eval'" not in csp["script-src"] and "'unsafe-inline'" not in csp["script-src"]
    script = r.text.partition("<script>")[2].rpartition("</script>")[0]
    assert f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'" in csp["script-src"]
    assert "</script" not in (STATIC / "preview-frame.js").read_text()
    app = (STATIC / "app.js").read_text()
    assert 'frame.setAttribute("sandbox", "allow-scripts");' in app and "allow-same-origin allow-scripts" not in app


def test_library_is_the_released_one():
    root = Path(previewweb.STATIC) / "pdfjs"
    sums = {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in SUMS}
    assert sums == SUMS
    assert (root / "LICENSE").is_file()


SUMS = {
    "pdf.min.mjs": "522ad2c83bc8a0010e7f0cc60d0892b77c8d2bf2c9702dc12288311d94270f42",
    "pdf.worker.min.mjs": "b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31",
    "wasm/openjpeg.wasm": "7ea4b2b04613370ad4e9c1162da750cc88b4b176eac0d0c164b3caff23fc0a46",
    "wasm/jbig2.wasm": "466f45c2a61a698152fb5400c27e56ff2ceb73dcb71fde3fc366a502308eaab0",
}
