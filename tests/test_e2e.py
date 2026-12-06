"""S/MIME, OpenPGP and transport security (stage 1): parsers against the
RFC 9580 test vectors, self-made sample mails, the per-domain checks with
mocked network, the traffic light, display and statistics."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from sqlalchemy import select

from mailanalyzer import netchecks, pgp
from mailanalyzer.analysis import MODULE_SINCE, PIPELINE_VERSION, analyze_raw
from mailanalyzer.analysis.base import AnalysisContext, ModuleResult
from mailanalyzer.analysis.dns import RecordingDns
from mailanalyzer.analysis.e2e import GOOD
from mailanalyzer.analysis.transport import TransportModule, rate_hop
from mailanalyzer.config import AppConfig, NetChecksConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import AnalysisResult, DomainTransport, Message, PeerKey
from mailanalyzer.verdict import verdict

import e2e_samples as S
from test_analysis import FakeDns
from test_simple_view import msg

VEC = Path(__file__).parent / "data" / "rfc9580"
MODS = ["received", "e2e", "transport"]


def vec(name: str) -> bytes:
    return (VEC / name).read_bytes()


def run(raw: bytes, **kw):
    res, _ = analyze_raw(raw, FakeDns({}), MODS, [], now=S.NOW, arrived_at=S.NOW, **kw)
    return res["e2e"]


def hint_codes(r: ModuleResult) -> set[str]:
    return {h["code"] for h in r.data["hints"]}


# ------------------------------------------------------------ RFC 9580 vectors
def test_rfc9580_v4_signature_and_tamper():
    key = pgp.parse_key(pgp.packets(pgp.dearmor(vec("a1_v4_key.asc"))[0][1])[0].body)
    assert key.version == 4
    sig = pgp.parse_signature(pgp.packets(pgp.dearmor(vec("a2_v4_sig.asc"))[0][1])[0].body)
    assert pgp.check(key, sig, b"OpenPGP")
    assert not pgp.check(key, sig, b"OpenPGp")


def test_rfc9580_v6_certificate_and_cleartext():
    cert = pgp.cert_from_text(vec("a3_v6_cert.asc"))
    assert cert is not None and cert.primary.version == 6 and len(cert.subkeys) == 1
    assert cert.primary.fingerprint.lower().startswith("cb186c4f0609a697")
    text, sig_data = pgp.cleartext_parts(vec("a6_cleartext.asc"))
    v = pgp.verify(sig_data, text, [cert], None, now=dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc))
    assert v.status == "valid"
    v = pgp.verify(sig_data, text.replace(b"tofu", b"tempeh"), [cert], None)
    assert v.status == "invalid"


def test_rfc9580_encrypted_message():
    info = pgp.describe_message(pgp.dearmor(vec("a8_5_encrypted.asc"))[0][1])
    assert len(info.recipients) == 1 and info.recipients[0].algo == "X25519"
    assert info.protection == "seipd2" and info.cipher == "AES-128" and info.aead == "OCB"


def test_armor_parsing_stays_linear():
    junk = b"-----BEGIN PGP MESSAGE-----\n" * 200_000
    t = time.perf_counter()
    assert pgp.dearmor(junk) == []
    assert pgp.cleartext_parts(b"-----BEGIN PGP SIGNED MESSAGE-----\n" * 100_000) is None
    assert time.perf_counter() - t < 2


# --------------------------------------------------------------- OpenPGP mails
def test_pgp_mime_signed_unconfirmed_then_confirmed():
    key = S.PgpKey()
    raw = S.pgp_mime_signed(key, autocrypt=True)
    r = run(raw)
    assert r.status == "info" and r.data["signed"] and "OpenPGP, Signatur gültig" == r.summary
    assert "key_from_mail" in hint_codes(r) and r.data["autocrypt"]
    assert not any(f["title"] == GOOD for f in r.data["findings"])
    r = run(raw, peer_keys=[key.public()])               # key from the domain's WKD
    assert r.status == "pass" and r.data["signature"]["confirmed"]
    assert any(f["title"] == GOOD for f in r.data["findings"])


def test_pgp_mime_tampered_is_a_warning():
    key = S.PgpKey()
    r = run(S.pgp_mime_signed(key, tamper=True), peer_keys=[key.public()])
    assert r.status == "fail" and r.summary == "OpenPGP, Signatur ungültig"
    assert [f["level"] for f in r.data["findings"]] == ["warn"]


def test_inline_signed():
    r = run(S.inline_signed(S.PgpKey()))
    assert r.data["items"][0]["form"] == "inline" and r.data["signature"]["status"] == "valid"


def test_pgp_encrypted_recipients_and_weak_methods():
    msg_ = S.pgp_message([(bytes.fromhex("1122334455667788"), 1, 1024), (bytes(8), 1, 4096)])
    r = run(S.pgp_mime_encrypted(msg_, subject="..."))
    item = r.data["items"][0]
    assert r.data["encrypted"] and item["recipient_count"] == 2
    assert {"weak_rsa", "hidden_recipient"} <= hint_codes(r)
    assert r.data["header_protection"] == "hidden"
    r = run(S.pgp_mime_encrypted(S.pgp_message([(bytes(8), 1, 2048)], protection="sed")))
    assert "no_mdc" in hint_codes(r) and "subject_visible" in hint_codes(r)


def test_efail_pattern():
    raw = S.pgp_mime_encrypted(S.pgp_message([(bytes(8), 1, 2048)]), html_around=True)
    r = run(raw)
    assert "efail_mixed" in hint_codes(r)
    assert any("EFAIL" in f["title"] for f in r.data["findings"])


def test_signer_not_sender_and_header_protection():
    key = S.PgpKey(uid="Mallory <mallory@example.com>")
    r = run(S.pgp_mime_signed(key), peer_keys=[key.public()])
    assert "signer_not_sender" in hint_codes(r)
    inner = '; hp="clear"\r\nSubject: Echter Betreff\r\nFrom: Eve <eve@example.com>'
    r = run(S.pgp_mime_signed(S.PgpKey(), inner_headers=inner))
    assert {"protected_subject", "from_differs"} <= hint_codes(r)
    assert r.data["header_protection"] == "signed"


def test_attached_key_checks_the_signature():
    """R7-B8: Proton attaches the sender's key inside the signed part and sends no
    Autocrypt header – the signature is checked with it (unconfirmed)."""
    key = S.PgpKey()
    r = run(S.pgp_mime_signed_with_key(key))
    sig = r.data["items"][0]["signature"]
    assert sig["status"] == "valid" and sig["key_source"] == "mail" and r.data["keys_attached"] == 1
    assert r.data["attached_key"]["matches_from"] and r.status == "info"
    other = S.PgpKey(uid="Eve <eve@example.net>")
    r = run(S.pgp_mime_signed_with_key(key, attach=other.public()))
    assert r.data["attached_key"]["matches_from"] is False
    assert r.data["items"][0]["signature"]["status"] == "unknown_key"


def test_plain_mail():
    r = run(S.mail(S.BASE, b"Hallo\r\n"))
    assert r.status == "none" and r.summary == "nicht verschlüsselt, nicht signiert"


# ---------------------------------------------------------------- S/MIME mails
def test_smime_clear_signed_chain(tmp_path):
    ca, ee, ek = S.ca_and_cert()
    raw = S.smime_clear_signed(ee, ek)
    r = run(raw)
    signer = r.data["items"][0]["signers"][0]
    assert signer["status"] == "valid" and signer["from_match"] and r.status == "info"
    assert signer["chain"] in ("untrusted", "unknown")
    roots = tmp_path / "roots.pem"
    roots.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    r = run(raw, smime_roots=str(roots))
    assert r.status == "pass" and r.data["items"][0]["signers"][0]["chain"] == "trusted"
    r = run(S.smime_clear_signed(ee, ek, tamper=True), smime_roots=str(roots))
    assert r.status == "fail" and r.data["items"][0]["signers"][0]["detail"] == "Inhalt verändert"


def test_smime_thunderbird_style_signature(tmp_path):
    """NSS/Outlook add Microsoft's encryptionKeyPreference and write BER; any other
    unknown attribute must not break the check either (SR7 B5)."""
    ca, ee, ek = S.ca_and_cert()
    roots = tmp_path / "roots.pem"
    roots.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    for oid in ("1.3.6.1.4.1.311.16.4", "1.3.6.1.4.1.99999.7"):
        r = run(S.smime_nss_signed(ee, ek, pref_oid=oid), smime_roots=str(roots))
        signer = r.data["items"][0]["signers"][0]
        assert r.status == "pass" and signer["status"] == "valid" and signer["chain"] == "trusted", oid
        r = run(S.smime_nss_signed(ee, ek, pref_oid=oid, tamper=True), smime_roots=str(roots))
        assert r.status == "fail" and r.data["items"][0]["signers"][0]["detail"] == "Inhalt verändert"


def test_smime_wrong_address_and_eku(tmp_path):
    from cryptography.x509.oid import ExtendedKeyUsageOID
    ca, ee, ek = S.ca_and_cert(email="other@example.com", key_type="ec",
                               eku=ExtendedKeyUsageOID.SERVER_AUTH)
    roots = tmp_path / "roots.pem"
    roots.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    r = run(S.smime_clear_signed(ee, ek), smime_roots=str(roots))
    assert {"signer_not_sender", "no_email_eku"} <= hint_codes(r)
    assert r.status != "pass"


def test_smime_opaque_and_enveloped():
    _ca, ee, ek = S.ca_and_cert()
    r = run(S.smime_opaque_signed(ee, ek))
    assert r.data["items"][0]["form"] == "opaque" and r.data["signature"]["status"] == "valid"
    r = run(S.smime_enveloped(ee))
    assert r.data["encrypted"] and "cbc_malleable" in hint_codes(r)
    r = run(S.smime_auth_enveloped(ee))
    item = r.data["items"][0]
    assert item["form"] == "auth-enveloped" and "AES-256-GCM" in item["cipher"]
    assert "cbc_malleable" not in hint_codes(r)


def test_garbage_does_not_break_the_analysis():
    for raw in (S.mail({**S.BASE, "Content-Type": "application/pkcs7-mime; smime-type=signed-data",
                        "Content-Transfer-Encoding": "base64"}, b"AAAA\r\n"),
                S.mail({**S.BASE, "Content-Type": 'multipart/encrypted; protocol="application/pgp-encrypted"; '
                                                  'boundary="e"'},
                       b"--e\r\n\r\nVersion: 1\r\n--e\r\n\r\n-----BEGIN PGP MESSAGE-----\r\n!!\r\n"
                       b"-----END PGP MESSAGE-----\r\n--e--\r\n")):
        r = run(raw)
        assert r.status in ("info", "none")


def test_deep_nesting_is_fast():
    body = b""
    for i in range(400):
        body += f"--b{i}\r\nContent-Type: multipart/mixed; boundary=\"b{i + 1}\"\r\n\r\n".encode()
    raw = S.mail({**S.BASE, "Content-Type": 'multipart/mixed; boundary="b0"'}, body + b"x" * 2_000_000)
    t = time.perf_counter()
    run(raw)
    assert time.perf_counter() - t < 3


# ------------------------------------------------------------------- transport
def ctx_with(hops, message_date=None, arrived=None, headers=()):
    ctx = AnalysisContext(raw=b"", headers=list(headers), dns=RecordingDns(FakeDns({})), now=S.NOW,
                          message_date=message_date, arrived_at=arrived)
    ctx.results["received"] = ModuleResult("info", "", {"hops": hops})
    return ctx


def test_rate_hop():
    assert rate_hop({"from_ip": "198.51.100.1", "public_ip": True, "tls": "TLSv1.3"}) == "good"
    assert rate_hop({"from_ip": "198.51.100.1", "public_ip": True, "tls": "TLSv1"}) == "weak"
    assert rate_hop({"from_ip": "198.51.100.1", "public_ip": True}) == "none"
    assert rate_hop({"from_ip": "10.0.0.1", "public_ip": False}) == "internal"
    assert rate_hop({}) == "unknown"


def test_greylisting_and_timeline():
    t0 = S.NOW - dt.timedelta(minutes=20)
    hops = [{"date": t0.isoformat(), "from_ip": "10.0.0.1"},
            {"date": (t0 + dt.timedelta(seconds=5)).isoformat(), "from_ip": "198.51.100.1", "public_ip": True,
             "tls": "TLSv1.3"},
            {"date": (t0 + dt.timedelta(minutes=11)).isoformat(), "from_ip": "198.51.100.2", "public_ip": True,
             "entry": True},
            {"date": (t0 + dt.timedelta(minutes=11, seconds=3)).isoformat(), "from_ip": "10.1.1.1"}]
    r = TransportModule().run(ctx_with(hops, message_date=t0, arrived=t0 + dt.timedelta(minutes=12),
                                       headers=[("TLS-Required", "No")]))
    d = r.data
    assert [c["code"] for c in d["causes"]] == ["greylisting"]
    assert d["segments"]["handover"] == pytest.approx(655) and d["tls_required"] == "no"
    assert d["plain"] == 1 and r.status == "warn"
    assert r.summary.startswith("Zustellung ") and "1 öffentliche(r) Hop(s) ohne erkennbares TLS" in r.summary
    assert len(d["timeline"]) == 4


def test_queue_without_entry():
    t0 = S.NOW - dt.timedelta(hours=3)
    hops = [{"date": t0.isoformat()}, {"date": (t0 + dt.timedelta(hours=2)).isoformat()}]
    r = TransportModule().run(ctx_with(hops))
    assert r.data["causes"][0]["code"] == "queue"


# ------------------------------------------------------------------- netchecks
def test_wkd_hash_and_urls():
    # example of draft-koch-openpgp-webkey-service: "Joe.Doe" → this hash
    url = netchecks.wkd_urls("Joe.Doe@Example.ORG")
    assert "/hu/iy9q119eutrkn8s1mk4r39qejnbu3n5q?l=Joe.Doe" in url[0]
    assert url[0].startswith("https://openpgpkey.example.org/.well-known/openpgpkey/example.org/")
    assert url[1].startswith("https://example.org/.well-known/openpgpkey/hu/")


def test_policy_and_mx_matching():
    pol = netchecks.parse_policy("version: STSv1\r\nmode: enforce\r\nmx: mail.example.org\r\nmx: *.example.net\r\n"
                                 "max_age: 86400\r\n")
    assert pol["mode"] == "enforce" and pol["mx"] == ["mail.example.org", "*.example.net"]
    assert netchecks.mx_matches("MX1.example.net.", pol["mx"])
    assert not netchecks.mx_matches("a.b.example.net", pol["mx"])
    assert not netchecks.mx_matches("example.net", pol["mx"])


STS_DNS = {("_mta-sts.example.org", "TXT"): ["v=STSv1; id=1"],
           ("example.org", "MX"): ["10 mail.example.org."],
           ("_smtp._tls.example.org", "TXT"): ["v=TLSRPTv1; rua=mailto:tls@example.org"]}


def policy_fetcher(calls):
    def fetch(url, limit):
        calls.append(url)
        if url == "https://mta-sts.example.org/.well-known/mta-sts.txt":
            return b"version: STSv1\nmode: enforce\nmx: mail.example.org\nmax_age: 86400\n"
        raise netchecks.FetchError("HTTP 404")
    return fetch


def test_check_domain_all_and_switches():
    calls = []
    cfg = NetChecksConfig(dane_resolver="192.0.2.53")
    lookups = []

    def lookup(ip, name):
        lookups.append((ip, name))
        return 2, True, None
    res = netchecks.check_domain("example.org", FakeDns(STS_DNS), cfg, policy_fetcher(calls), lookup)
    assert res["mta_sts"] == "enforce" and res["details"]["mta_sts"]["mx_match"]
    assert res["dane"] == "valid" and lookups == [("192.0.2.53", "_25._tcp.mail.example.org")]
    assert res["tls_rpt"] == "yes"
    # without a resolver DANE is "unchecked", switched off means no look-up at all
    res = netchecks.check_domain("example.org", FakeDns(STS_DNS), NetChecksConfig(), policy_fetcher(calls), lookup)
    assert res["dane"] == "unchecked"
    calls.clear()
    off = NetChecksConfig(mta_sts=False, dane=False, tls_rpt=False)
    dns = FakeDns(STS_DNS)
    res = netchecks.check_domain("example.org", dns, off, policy_fetcher(calls), lookup)
    assert calls == [] and dns.queries == [] and res["mta_sts"] is None


def test_dane_states():
    dns = FakeDns({("example.org", "MX"): ["10 a.example.org.", "20 b.example.org."]})
    assert netchecks.check_dane(dns, "example.org", "192.0.2.53", lambda ip, n: (1, False, None))[0] == "insecure"
    assert netchecks.check_dane(dns, "example.org", "192.0.2.53",
                                lambda ip, n: (1, True, None) if n.startswith("_25._tcp.a") else (0, True, None)
                                )[0] == "partial"
    assert netchecks.check_dane(dns, "example.org", "192.0.2.53", lambda ip, n: (0, True, None))[0] == "missing"
    assert netchecks.check_dane(dns, "example.org", "192.0.2.53", lambda ip, n: (0, False, "Timeout"))[0] == "error"


def test_mta_sts_bad_policy():
    dns = FakeDns(STS_DNS)
    status, detail = netchecks.check_mta_sts(dns, "example.org", lambda url, limit: b"version: STSv9\nmode: x\n")
    assert status == "error" and detail["error"] == "Policy ungültig"
    status, _ = netchecks.check_mta_sts(FakeDns({}), "example.org", lambda url, limit: b"")
    assert status == "missing"


def test_https_get_refuses_private_and_plain(monkeypatch):
    with pytest.raises(netchecks.FetchError):
        netchecks.https_get("http://example.org/x", 100)
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(netchecks.FetchError):
        netchecks.https_get("https://example.org/x", 100)


def test_https_get_has_a_total_deadline(monkeypatch, tmp_path):
    """SR7 C4: a server that sends its answer a byte at a time cannot hold the caller
    longer than the total time limit."""
    import socket
    import ssl
    import threading

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "slow.example")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(dt.datetime(2020, 1, 1)).not_valid_after(dt.datetime(2040, 1, 1))
            .sign(key, hashes.SHA256()))
    (tmp_path / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                       serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(tmp_path / "c.pem", tmp_path / "k.pem")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    stop = threading.Event()

    def serve():
        conn, _ = listener.accept()
        with server_ctx.wrap_socket(conn, server_side=True) as tls:
            tls.recv(4096)
            tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            while not stop.wait(0.2):
                try:
                    tls.sendall(b"x")
                except OSError:
                    break

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(netchecks.netguard, "public_ip", lambda host, port: "127.0.0.1")
    client_ctx = ssl.create_default_context()
    client_ctx.check_hostname, client_ctx.verify_mode = False, ssl.CERT_NONE
    monkeypatch.setattr(ssl, "create_default_context", lambda *a, **k: client_ctx)
    started = time.monotonic()
    try:
        with pytest.raises(netchecks.FetchError, match="Zeitlimit"):
            netchecks.https_get(f"https://slow.example:{port}/x", 128 * 1024, timeout=1, total=1.2)
    finally:
        stop.set()
        listener.close()
    assert time.monotonic() - started < 3


def add_mail(s, from_addr, date, e2e_summary=None, version=PIPELINE_VERSION, source="imap"):
    m = Message(sha256=f"{from_addr}{date}".ljust(64, "0")[:64], size=1, source=source,
                from_addr=from_addr, date=date, analysis_version=version, subject="x")
    s.add(m)
    s.flush()
    if e2e_summary:
        s.add(AnalysisResult(message_id=m.id, module="e2e", status="info", summary=e2e_summary, result={}))
    return m.id


def test_refresh_domains_writes_and_rechecks(factory):
    now = S.NOW
    with session_scope(factory) as s:
        add_mail(s, "alice@example.org", now - dt.timedelta(days=1))
        add_mail(s, "old@example.com", now - dt.timedelta(days=60))
    cfg = AppConfig(checks={"dane": False})
    calls = []
    assert netchecks.refresh_domains(factory, cfg, FakeDns(STS_DNS), now, policy_fetcher(calls)) == 1
    with factory() as s:
        row = s.get(DomainTransport, "example.org")
        assert row.mta_sts == "enforce" and row.tls_rpt == "yes" and row.dane is None and row.checks == "mta_sts,tls_rpt"
        assert s.get(DomainTransport, "example.com") is None              # older than 30 days
    assert netchecks.refresh_domains(factory, cfg, FakeDns(STS_DNS), now, policy_fetcher(calls)) == 0
    cfg2 = AppConfig(checks={"dane": False, "tls_rpt": False})          # other switches: checked again
    assert netchecks.refresh_domains(factory, cfg2, FakeDns(STS_DNS), now, policy_fetcher(calls)) == 1
    later = now + dt.timedelta(days=8)
    with session_scope(factory) as s:
        add_mail(s, "bob@example.org", later)
    assert netchecks.refresh_domains(factory, cfg2, FakeDns(STS_DNS), later, policy_fetcher(calls)) == 1
    off = AppConfig(checks={"mta_sts": False, "dane": False, "tls_rpt": False})
    assert netchecks.refresh_domains(factory, off, FakeDns(STS_DNS), later + dt.timedelta(days=30),
                                     policy_fetcher(calls)) == 0


def test_refresh_keys_marks_mail_for_new_analysis(factory):
    key = S.PgpKey()
    now = S.NOW
    with session_scope(factory) as s:
        signed = add_mail(s, S.SENDER, now - dt.timedelta(days=2), "OpenPGP, Signatur gültig")
        other = add_mail(s, "carol@example.net", now - dt.timedelta(days=2), "nicht verschlüsselt, nicht signiert")
    urls = []

    def fetch(url, limit):
        urls.append(url)
        if url.startswith("https://openpgpkey.example.org/"):
            return key.public()
        raise netchecks.FetchError("HTTP 404")
    assert netchecks.refresh_keys(factory, AppConfig(), now, fetch) == 0          # WKD is off by default
    cfg = AppConfig(checks={"wkd": True})
    assert netchecks.refresh_keys(factory, cfg, now, fetch) == 1
    assert len(urls) == 1 and "example.net" not in urls[0]
    with factory() as s:
        pk = s.scalar(select(PeerKey))
        assert pk.address == S.SENDER and pk.status == "ok" and pk.key_data
        assert s.get(Message, signed).analysis_version == MODULE_SINCE["e2e"] - 1
        assert s.get(Message, other).analysis_version == PIPELINE_VERSION
    assert netchecks.refresh_keys(factory, cfg, now, fetch) == 0                  # cached


def test_wkd_key_must_name_the_address():
    key = S.PgpKey(uid="Someone <someone@example.org>")
    res = netchecks.fetch_wkd(S.SENDER, lambda url, limit: key.public())
    assert res.status == "none"
    res = netchecks.fetch_wkd(S.SENDER, lambda url, limit: (_ for _ in ()).throw(netchecks.FetchError("HTTP 404")))
    assert res.status == "none" and res.error == "kein Schlüssel veröffentlicht"


def test_netchecks_config_validation():
    with pytest.raises(ValueError):
        NetChecksConfig(dane_resolver="not-an-ip")
    with pytest.raises(ValueError):
        NetChecksConfig(smime_roots="a\x00b")
    assert NetChecksConfig().wkd is False


# ------------------------------------------------------------- traffic light
def test_signature_never_turns_red_green(factory, as_admin):
    good = {"level": "info", "area": "crypto", "title": GOOD, "detail": ""}
    with factory() as s:
        forged = verdict(s, msg(from_addr="a@example.org", auth_dmarc="fail"), [good], pending=False)
        assert forged.level == "red"
        assert any(r.text.startswith("Digital signiert") and r.level == "green" for r in forged.reasons)
        unsure = verdict(s, msg(from_addr="a@example.org", auth_dmarc="none"), [good], pending=False)
        assert unsure.level == "yellow"
        bad = {"level": "warn", "area": "crypto", "title": "Digitale Signatur ungültig", "detail": ""}
        ok = verdict(s, msg(from_addr="a@example.org", auth_dmarc="pass"), [bad], pending=False)
        assert ok.level == "yellow"


def test_invalid_signature_reaches_the_indicators():
    key = S.PgpKey()
    res, _ = analyze_raw(S.pgp_mime_signed(key, tamper=True), FakeDns({}), ["received", "e2e", "indicators"], [],
                         now=S.NOW, peer_keys=[key.public()])
    titles = [(f["level"], f["title"]) for f in res["indicators"].data["findings"]]
    assert ("warn", "Digitale Signatur ungültig") in titles


# -------------------------------------------------------------------- display
@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        webapp.app.state.runner.dns = FakeDns({})
        yield c


ORIGIN = {"origin": "http://testserver"}


def upload(c, raw: bytes) -> int:
    r = c.post("/upload", headers=ORIGIN, files=[("files", ("x.eml", raw, "message/rfc822"))])
    assert r.status_code == 200
    with c.app.state.factory() as s:
        mid = s.scalar(select(Message.id).order_by(Message.id.desc()))
    c.post(f"/messages/{mid}/analyze", headers=ORIGIN)
    return mid


def test_crypto_tab_marks_and_dashboard(client):
    key = S.PgpKey()
    mid = upload(client, S.pgp_mime_signed(key, autocrypt=True))
    with client.app.state.factory() as s:
        s.add(DomainTransport(domain="example.org", mta_sts="enforce", dane="unchecked", tls_rpt="yes",
                              details={"mta_sts": {"mode": "enforce", "mx_match": True}}, checks="mta_sts",
                              checked_at=S.NOW))
        s.commit()
    pane = client.get(f"/messages/{mid}/pane").text
    assert "e2e-marks" in pane
    # the signature part is no attachment (SR7 D1); without any key: "cannot be checked"
    assert "signature.asc" not in pane and "signiert, nicht bestätigt" in pane
    with client.app.state.factory() as s:
        assert s.get(Message, mid).has_attachments is False
    unknown = upload(client, S.pgp_mime_signed(S.PgpKey(), autocrypt=False, **{"Message-ID": "<nokey@example.org>"}))
    assert "signiert, nicht prüfbar" in client.get(f"/messages/{unknown}/pane").text
    tab = client.get(f"/messages/{mid}/pane?tab=crypto")
    assert tab.status_code == 200
    assert "PGP/MIME" in tab.text and "erzwungen" in tab.text and "Ende-zu-Ende" in tab.text
    assert "Der Schlüssel stammt nur aus dieser Mail" in tab.text
    assert "Signiert am" in tab.text and "+00:00" not in tab.text          # local time, as elsewhere (D1)
    assert client.get(f"/messages/{mid}/pane?tab=route").status_code == 200
    enc = upload(client, S.pgp_mime_encrypted(S.pgp_message([(bytes(8), 1, 2048)]), subject="..."))
    assert client.get(f"/messages/{enc}/pane?tab=crypto").status_code == 200
    stats = client.get("/stats").text
    assert "Ende-zu-Ende verschlüsselt und signiert" in stats


def test_crypto_tab_in_english(client):
    mid = upload(client, S.smime_enveloped(S.ca_and_cert()[1]))
    client.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                data={"group": "display", "language": "en", "theme": "light", "layout": "three_column",
                      "density": "comfortable", "page_size": "50"})
    tab = client.get(f"/messages/{mid}/pane?tab=crypto").text
    assert "Encryption" in tab or "encrypted" in tab


def test_settings_save_checks(client):
    page = client.get("/settings?tab=features").text
    assert "Verschlüsselung prüfen" in page and 'name="check_wkd"' in page
    r = client.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                    data={"group": "features", "checks_form": "1", "check_wkd": "on", "check_mta_sts": "on",
                          "dane_resolver": "192.0.2.53"})
    assert r.json()["ok"]
    c = client.app.state.config.checks
    assert c.wkd and c.mta_sts and not c.dane and not c.tls_rpt and c.dane_resolver == "192.0.2.53"
    r = client.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                    data={"group": "features", "checks_form": "1", "dane_resolver": "kein-ip"})
    assert r.status_code == 422
    # a features save without the group's fields leaves the switches alone
    r = client.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                    data={"group": "features", "upload_enabled": "on"})
    assert r.json()["ok"] and client.app.state.config.checks.wkd
