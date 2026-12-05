"""Expert functions of encryption: importing an own OpenPGP key or an S/MIME
certificate (.p12), reading S/MIME enveloped mail with it, signing with
S/MIME, and the Web Key Directory hint. Runs with the two users of
test_multi_user (SQLite and, with MA_TEST_PG_URL, Postgres with row-level
security only)."""

from __future__ import annotations

import base64
import datetime as dt
import re

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy import select

from mailanalyzer import keystore, pgpcrypt, smimecrypt, tenancy
from mailanalyzer.models import AnalysisResult, UserKey
from test_e2e_read import INNER, _store, pgp_mime
from test_e2e_send import _crypto, _draft, _sent, send  # noqa: F401
from test_encryption_web import PAGE, _enable, _post, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access


def _p12(address: str, password: bytes = b"pw", email_eku: bool = True, days: int = 30):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([x509.RFC822Name(address)]), False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION if email_eku
                                                  else ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256()))
    data = pkcs12.serialize_key_and_certificates(b"t", key, cert, None,
                                                 serialization.BestAvailableEncryption(password))
    return data, cert


def _import(c, data: bytes, kind: str = "pgp", password: str = ""):
    return c.post(PAGE + "/import", headers=ORIGIN, data={"kind": kind, "password": password},
                  files={"file": ("key", data)}, follow_redirects=False)


def _keys(c, uid: int, kind: str | None = None) -> list[UserKey]:
    with c.app.state.factory() as s:
        with tenancy.system():
            q = select(UserKey).where(UserKey.owner_id == uid)
            if kind:
                q = q.where(UserKey.kind == kind)
            return list(s.scalars(q))


def _error(r) -> str:
    assert r.status_code == 303
    loc = r.headers["location"]
    assert "error=" in loc, loc
    from urllib.parse import parse_qs, urlsplit
    return parse_qs(urlsplit(loc).query)["error"][0]


# ------------------------------------------------------------------ OpenPGP import
def test_import_own_openpgp_key(send):
    c = send
    mine = pgpcrypt.generate("box1@example.org")
    r = _import(c, mine.secret)
    assert r.status_code == 303 and "saved=1" in r.headers["location"], r.headers["location"]
    row = next(k for k in _keys(c, 1, "pgp") if k.fingerprint == mine.fingerprint)
    assert row.source == "imported" and row.address == "box1@example.org"
    with c.app.state.factory() as s:                                 # other users can write to it
        assert any(d.fingerprint == mine.fingerprint
                   for d in keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"])
    page = c.get(PAGE).text
    assert "importiert" in page and keystore.fingerprint_groups(mine.fingerprint) in page
    # a mail encrypted for the imported key is read in the app
    ciphertext = pgpcrypt.encrypt(INNER, [mine.public])
    mid = _store(c, pgp_mime(ciphertext, mid="imp1"), 1)
    assert "Geheimer Betreff" in c.get(f"/messages/{mid}/pane").text
    assert "schon" in _error(_import(c, mine.secret))                # the same key twice


def test_import_refuses_foreign_public_and_garbage(send):
    c = send
    assert "keiner deiner" in _error(_import(c, pgpcrypt.generate("fremd@example.net").secret))
    assert "kein privater" in _error(_import(c, pgpcrypt.generate("box1@example.org").public))
    assert "kein privater" in _error(_import(c, b"hallo"))
    assert "auswählen" in _error(_import(c, b""))
    assert "zu groß" in _error(_import(c, b"x" * (pgpcrypt.MAX_KEY_BYTES + 10)))
    _sign_in(c, 2)                                                   # anna cannot import the admin's address
    assert "keiner deiner" in _error(_import(c, pgpcrypt.generate("box1@example.org").secret))


def test_passphrase_is_kept_inside_the_ring():
    k = pgpcrypt.generate("x@example.org")
    packed = pgpcrypt.pack_secret(k.secret, "geheim")
    assert packed.startswith(b"MA-PW1") and pgpcrypt.pack_secret(k.secret, None) == k.secret
    tsk, password = pgpcrypt._tsk(packed)
    assert password == "geheim" and bytes(tsk) == k.secret
    # a key without a passphrase is stored without one, even if a passphrase was typed
    assert pgpcrypt.read_secret_key(k.secret, "unnötig").secret == k.secret


# ------------------------------------------------------------------ S/MIME
def test_import_smime_certificate(send):
    c = send
    data, cert = _p12("Box1@Example.org")
    assert "falsches Passwort" in _error(_import(c, data, "smime", "falsch"))
    assert "keiner deiner" in _error(_import(c, _p12("fremd@example.net")[0], "smime", "pw"))
    assert "nicht für E-Mail" in _error(_import(c, _p12("box1@example.org", email_eku=False)[0], "smime", "pw"))
    r = _import(c, data, "smime", "pw")
    assert "saved=1" in r.headers["location"], r.headers["location"]
    row = _keys(c, 1, "smime")[0]
    assert row.address == "box1@example.org" and row.algorithm == "RSA-2048" and row.expires_at
    with c.app.state.factory() as s:                                 # never in the OpenPGP directory
        assert all(d.fingerprint != row.fingerprint
                   for d in keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"])
    page = c.get(PAGE).text
    assert "S/MIME · RSA-2048" in page and "Zertifikat laden" in page
    pem = c.get(f"{PAGE}/keys/{row.id}.asc")
    assert pem.status_code == 200 and x509.load_pem_x509_certificate(pem.content) == cert
    assert b"PRIVATE" not in pem.content
    # the private key is stored encrypted, never as plain PKCS#8
    assert smimecrypt.load_p12(data, "pw").secret not in row.secret_box


def _enveloped(cert, inner: bytes, mixed: bool = False, ber: bool = False, broken_key: bool = False) -> bytes:
    der = pkcs7.PKCS7EnvelopeBuilder().set_data(inner).add_recipient(cert).encrypt(serialization.Encoding.DER, [])
    if broken_key:          # still addressed to the certificate, but the key does not open
        from asn1crypto import cms
        ci = cms.ContentInfo.load(der)
        ri = ci["content"]["recipient_infos"][0].chosen
        ri["encrypted_key"] = bytes(len(ri["encrypted_key"].native))
        der = ci.dump(force=True)
    if ber:                 # as Thunderbird (NSS) writes it
        from e2e_samples import _ber_outer
        der = _ber_outer(der)
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    head = (b"From: Bob <bob@example.net>\r\nTo: box1@example.org\r\nSubject: S/MIME\r\n"
            b"Message-ID: <sm1@example.net>\r\nMIME-Version: 1.0\r\n")
    if not mixed:
        return (head + b'Content-Type: application/pkcs7-mime; smime-type=enveloped-data; name="smime.p7m"\r\n'
                b"Content-Transfer-Encoding: base64\r\n\r\n" + b64)
    return (head + b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n--m\r\nContent-Type: text/html\r\n\r\n'
            b'<a href="https://evil.example/?\r\n--m\r\n'
            b"Content-Type: application/pkcs7-mime; smime-type=enveloped-data\r\n"
            b"Content-Transfer-Encoding: base64\r\n\r\n" + b64 + b"\r\n--m--\r\n")


def test_read_smime_enveloped_mail(send):
    c = send
    data, cert = _p12("box1@example.org")
    inner = (b'Content-Type: text/plain; charset=utf-8\r\n\r\nGeheimer S/MIME-Text\r\n')
    mid = _store(c, _enveloped(cert, inner), 1)
    assert "S/MIME-Zertifikat" in c.get(f"/messages/{mid}/pane").text   # not imported yet
    _import(c, data, "smime", "pw")
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Entschlüsselt – nur für dich" in pane
    assert "Geheimer S/MIME-Text" in c.get(f"/messages/{mid}/body").text
    # an enveloped part among other parts is not opened (EFAIL)
    mixed = _store(c, _enveloped(cert, inner, mixed=True), 1)
    assert "Geheimer" not in c.get(f"/messages/{mixed}/body").text
    assert "Entschlüsselt" not in c.get(f"/messages/{mixed}/pane").text
    # another user with the mail but without the certificate
    with c.app.state.factory() as s:
        with tenancy.system():
            from mailanalyzer.models import grant
            grant(s, 2, mid)
        s.commit()
    _sign_in(c, 2)
    assert "Geheimer" not in c.get(f"/messages/{mid}/body").text


def test_read_smime_from_thunderbird(send):
    """BER with indefinite lengths (Thunderbird), no "only readable in the app" line
    (Apple Mail reads S/MIME itself), and an honest message when the mail names
    the user's certificate but does not open (SR7 B6)."""
    c = send
    data, cert = _p12("box1@example.org")
    _import(c, data, "smime", "pw")
    inner = b"Content-Type: text/plain; charset=utf-8\r\n\r\nAus Thunderbird\r\n"
    mid = _store(c, _enveloped(cert, inner, ber=True), 1)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Entschlüsselt – nur für dich" in pane and 'data-hint="app_only"' not in pane
    assert "Aus Thunderbird" in c.get(f"/messages/{mid}/body").text
    broken = _store(c, _enveloped(cert, inner, ber=True, broken_key=True), 1)
    pane = c.get(f"/messages/{broken}/pane").text
    assert "an dein Zertifikat verschlüsselt" in pane and "den du hier nicht hast" not in pane
    foreign = _store(c, _enveloped(_p12("box1@example.org")[1], inner), 1)
    assert "den du hier nicht hast" in c.get(f"/messages/{foreign}/pane").text


def test_sign_with_smime(send):
    c = send
    draft_id, fields = _draft(c, to="fremd@example.net")
    j = _crypto(c, draft_id, {**fields, "crypto": "smime"})
    assert j["action"] == "smime" and not j["possible"] and "S/MIME-Zertifikat" in j["reason"]
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "smime"})
    assert r.status_code == 400 and "S/MIME-Zertifikat" in r.json()["error"]
    data, cert = _p12("box1@example.org")
    _import(c, data, "smime", "pw")
    assert "Mit S/MIME signieren" in c.get(f"/compose/{draft_id}").text
    assert _crypto(c, draft_id, {**fields, "crypto": "smime"})["possible"]
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "smime"})
    assert r.status_code == 200, r.text
    raw = _sent(c, r.json()["outgoing_id"])
    assert b'protocol="application/pkcs7-signature"' in raw and b"Geheimer Text" in raw
    # the analysis (as at the recipient) finds a valid signature of the sender
    mid = _store(c, b"Received: by mx.example.net\r\n" + raw, 1)
    with c.app.state.factory() as s:
        with tenancy.system():
            res = s.scalar(select(AnalysisResult.result).where(AnalysisResult.message_id == mid,
                                                               AnalysisResult.module == "e2e"))
    signed = [i for i in res["items"] if i["kind"] == "smime" and i["what"] == "signed"]
    assert signed and signed[0]["signers"][0]["status"] == "valid", signed
    assert signed[0]["signers"][0]["from_match"] is True


def test_expired_smime_certificate_is_not_used(send):
    c = send
    data, _cert = _p12("box1@example.org")
    _import(c, data, "smime", "pw")
    with c.app.state.factory() as s:
        with tenancy.system():
            row = s.scalars(select(UserKey).where(UserKey.kind == "smime")).first()
            row.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
        s.commit()
    draft_id, fields = _draft(c)
    assert not _crypto(c, draft_id, {**fields, "crypto": "smime"})["possible"]


# ------------------------------------------------------------------ expert view
def test_wkd_hint_and_file(send):
    c = send
    page = c.get(PAGE).text
    assert "Im Web Key Directory veröffentlichen" in page
    assert "https://example.org/.well-known/openpgpkey/hu/" in page
    key = _keys(c, 1, "pgp")[0]
    r = c.get(f"{PAGE}/keys/{key.id}/wkd")
    assert r.status_code == 200 and r.content == key.public_data
    from mailanalyzer.netchecks import wkd_urls
    assert wkd_urls("box1@example.org")[1].split("?")[0].endswith(
        r.headers["content-disposition"].split('filename="')[1].rstrip('"'))
    other = next(k for k in _keys(c, 2, "pgp"))
    assert c.get(f"{PAGE}/keys/{other.id}/wkd").status_code == 404            # not one's own key


def test_simple_view_hides_expert_functions(send):
    c = send
    c.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                              "page_size": "50", "view": "simple"})
    page = c.get(PAGE).text
    assert "Vorhandenen Schlüssel importieren" not in page and "Web Key Directory" not in page
    draft_id, _fields = _draft(c)
    assert 'name="crypto"' in c.get(f"/compose/{draft_id}").text
    assert "Mit S/MIME signieren" not in c.get(f"/compose/{draft_id}").text


def test_no_wkd_hint_for_large_providers(send):
    c = send
    with c.app.state.factory() as s:
        with tenancy.system():
            key = s.scalars(select(UserKey).where(UserKey.owner_id == 1)).first()
            key.address = "jemand@gmx.net"
        s.commit()
    from mailanalyzer.web import keysweb
    assert keysweb._wkd("jemand@gmx.net") is None and keysweb._wkd("box1@example.org")
    assert c.get(f"{PAGE}/keys/{key.id}/wkd").status_code == 404
    page = c.get(PAGE).text                       # (box1 gets a new key here: auto keys)
    assert page.count("Im Web Key Directory veröffentlichen") == 1        # only for example.org
    assert "Passwort · App-Schlüssel" in page and not re.search(r"<span>\s*·", page)   # no stray separator
