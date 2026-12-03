from __future__ import annotations

import base64
import gzip
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID, ObjectIdentifier

from mailanalyzer import bimilogo as bl
from mailanalyzer.models import BimiLogo

# these functions run inside a web request (for a user) in the app
pytestmark = pytest.mark.usefixtures("as_admin")

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
LOGO = (b'<svg xmlns="http://www.w3.org/2000/svg" version="1.2" baseProfile="tiny-ps" viewBox="0 0 10 10">'
        b'<title>Brand</title><circle cx="5" cy="5" r="4" fill="#f00"/></svg>')


# ------------------------------------------------------------------ SVG
def test_clean_svg_removes_everything_active():
    evil = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="alert(1)">'
            b'<script>alert(1)</script><foreignObject><div/></foreignObject>'
            b'<a xlink:href="https://evil.example"><path d="M0 0"/></a>'
            b'<image href="https://track.example/p.gif"/>'
            b'<rect width="1" height="1" fill="url(https://evil.example/x)" style="fill:url(#g);stroke:url(http://x)"/>'
            b'<use xlink:href="#ok"/><use href="https://evil.example#x"/>'
            b'<path d="M1 1" onclick="x()" fill="#00f"/></svg>')
    out = bl.clean_svg(evil).decode()
    for bad in ("script", "onload", "onclick", "foreignObject", "evil.example", "track.example", "<image", "http://x"):
        assert bad not in out, bad
    assert 'fill="#00f"' in out and 'style="fill:url(#g)"' in out and 'href="#ok"' in out
    with pytest.raises(bl.BimiError):
        bl.clean_svg(b'<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>')
    with pytest.raises(bl.BimiError):
        bl.clean_svg(b"<html><script>x</script></html>")


# ---------------------------------------------------------- certificate
def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, cn)])


def _cert(subject, issuer, key, issuer_key, ca, exts=(), days=365):
    b = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(_name(issuer))
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(NOW - timedelta(days=1)).not_valid_after(NOW + timedelta(days=days))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    for e, crit in exts:
        b = b.add_extension(e, critical=crit)
    return b.sign(issuer_key, hashes.SHA256())


def make_chain(domain="brand.example", svg=LOGO, eku=True):
    rk, ik, lk = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
    root = _cert("Test VMC Root", "Test VMC Root", rk, rk, True)
    inter = _cert("Test VMC CA1", "Test VMC Root", ik, rk, True)
    data_uri = b"data:image/svg+xml;base64," + base64.b64encode(gzip.compress(svg))
    logotype = x509.UnrecognizedExtension(ObjectIdentifier(bl.LOGOTYPE_OID), b"\x30\x82" + data_uri)
    exts = [(x509.SubjectAlternativeName([x509.DNSName(domain)]), False), (logotype, False)]
    if eku:
        exts.append((x509.ExtendedKeyUsage([ObjectIdentifier(bl.VMC_EKU)]), False))
    else:
        exts.append((x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False))
    leaf = _cert("Brand Inc", "Test VMC CA1", lk, ik, False, exts)
    pem = b"".join(c.public_bytes(serialization.Encoding.PEM) for c in (leaf, inter, root))
    return pem, root


def test_verify_vmc_chain_domain_and_logo():
    pem, root = make_chain()
    info = bl.verify_vmc(pem, "mail.brand.example", now=NOW, roots=[root])
    assert info.svg == LOGO and info.issuer == "Test VMC CA1"
    other_root = make_chain()[1]
    with pytest.raises(bl.BimiError, match="anerkannten"):
        bl.verify_vmc(pem, "brand.example", now=NOW, roots=[other_root])   # root in the PEM is not trusted
    with pytest.raises(bl.BimiError, match="nicht für"):
        bl.verify_vmc(pem, "other.example", now=NOW, roots=[root])
    with pytest.raises(bl.BimiError, match="abgelaufen"):
        bl.verify_vmc(pem, "brand.example", now=NOW + timedelta(days=400), roots=[root])
    pem2, root2 = make_chain(eku=False)
    with pytest.raises(bl.BimiError, match="Markenzertifikat"):
        bl.verify_vmc(pem2, "brand.example", now=NOW, roots=[root2])


def test_bundled_roots_load():
    names = {r.subject.rfc4514_string() for r in bl.trusted_roots()}
    assert any("DigiCert Verified Mark Root CA" in n for n in names)
    assert any("GlobalSign Verified Mark Root R42" in n for n in names)
    assert sum("SSL.com VMC" in n for n in names) == 2


def test_fetch_refuses_internal_addresses_and_http():
    with pytest.raises(bl.BimiError, match="https"):
        bl.fetch("http://brand.example/logo.svg", 100)
    with pytest.raises(bl.BimiError, match="intern"):
        bl.fetch("https://localhost/logo.svg", 100)
    with pytest.raises(bl.BimiError, match="intern"):
        bl.fetch("https://127.0.0.1/logo.svg", 100)


# ------------------------------------------------------------ per domain
class FakeDns:
    def __init__(self, records):
        self.records = records

    def txt(self, name):
        return self.records.get(name, []), None


def test_load_logo_rules():
    pem, root = make_chain()
    dns = FakeDns({"default._bimi.brand.example": ["v=BIMI1; l=https://brand.example/l.svg; a=https://brand.example/a.pem"],
                   "_dmarc.brand.example": ["v=DMARC1; p=reject"]})
    fetched = []

    def fetcher(url, limit):
        fetched.append(url)
        return pem if url.endswith(".pem") else LOGO

    res = bl.load_logo("brand.example", dns, allow_without_cert=False, now=NOW, fetcher=fetcher, roots=[root])
    assert res.status == "ok" and res.source == "vmc" and b"circle" in res.svg
    assert fetched == ["https://brand.example/a.pem"]          # logo taken from the certificate, l= not loaded
    weak = FakeDns({**dns.records, "_dmarc.brand.example": ["v=DMARC1; p=none"]})
    assert bl.load_logo("brand.example", weak, False, now=NOW, fetcher=fetcher, roots=[root]).status == "none"
    nocert = FakeDns({**dns.records, "default._bimi.brand.example": ["v=BIMI1; l=https://brand.example/l.svg"]})
    assert bl.load_logo("brand.example", nocert, False, now=NOW, fetcher=fetcher, roots=[root]).status == "none"
    own = bl.load_logo("brand.example", nocert, True, now=NOW, fetcher=fetcher, roots=[root])
    assert own.status == "ok" and own.source == "self"
    assert bl.load_logo("none.example", dns, True, now=NOW, fetcher=fetcher).status == "none"


def test_refresh_and_display(factory, store, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from mailanalyzer.config import AppConfig
    from test_contacts import mail
    cfg = AppConfig(data_dir=str(tmp_path))
    with factory() as s:
        good = mail(s, addr="news@brand.example", name="Brand", store=store)
        bad = mail(s, addr="alert@brand.example", dmarc="fail", dkim=(), name="Brand", store=store)
        s.commit()
        gid, bid = good.id, bad.id
    calls = []

    def loader(domain, dns, allow_without_cert, now):
        calls.append((domain, allow_without_cert))
        return bl.LogoResult("ok", "vmc", bl.clean_svg(LOGO), "Test CA", NOW + timedelta(days=300))

    assert bl.refresh(factory, cfg, dns=object(), now=NOW, loader=loader) == 1
    assert calls == [("brand.example", False)]
    assert bl.refresh(factory, cfg, dns=object(), now=NOW + timedelta(days=1), loader=loader) == 0   # cached
    with factory() as s:
        row = s.get(BimiLogo, "brand.example")
        logos = bl.logos_for(s, [s.get(type(good), gid), s.get(type(bad), bid)], "vmc", now=NOW)
        assert set(logos) == {gid}                       # never for the failed / red message
        assert bl.logos_for(s, [s.get(type(good), gid)], "off", now=NOW) == {}
        digest = row.sha256

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    with TestClient(webapp.app) as c:
        r = c.get(f"/bimi/{digest}.svg")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
        assert "sandbox" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
        assert c.get("/bimi/" + "0" * 64 + ".svg").status_code == 404
        pane = c.get(f"/messages/{gid}/pane").text
        assert f'src="/bimi/{digest}.svg"' in pane
        assert f'src="/bimi/{digest}.svg"' not in c.get(f"/messages/{bid}/pane").text
