"""End-to-end encryption and signatures (S/MIME, OpenPGP) – recognise and check.

Read only and without keys of the user: the module tells whether a mail is
encrypted (for how many recipients, with which method) or signed, checks the
signature where it can, and points out weak methods and known traps:

* PGP/MIME (RFC 3156), inline PGP, Autocrypt headers, attached keys;
* S/MIME (RFC 8551): opaque and clear signing, enveloped and authEnveloped data;
* header protection (RFC 9788) and EFAIL patterns (encrypted or signed parts
  mixed with unprotected ones).

A valid signature only says the content is unchanged and comes from the key's
owner. It never replaces DKIM/DMARC and never makes a warning go away; an
invalid one is a warning sign (see indicators.py).

Signatures are checked on the exact bytes of the signed MIME part, so the
structure is split from the raw message here (``walk``) instead of re-encoding
what the email package parsed. Sizes, depth and part counts are bounded.
"""

from __future__ import annotations

import base64
import binascii
import quopri
from dataclasses import dataclass, field
from email.message import Message
from email.parser import BytesHeaderParser
from email.policy import compat32

from .. import pgp, smime
from ..parsing import decode_header_value, parse_from
from .base import AnalysisContext, Module, ModuleResult

MAX_DEPTH = 12
MAX_NODES = 300
MAX_TEXT = 2 * 1024 * 1024        # text parts scanned for inline PGP
HIDDEN_SUBJECTS = {"...", "[...]", "…", "encrypted message", "verschlüsselte nachricht", "encrypted subject"}


# ---------------------------------------------------------------- raw MIME
@dataclass
class Node:
    path: str
    headers: Message
    raw: bytes                          # the whole entity: header and body, as transmitted
    body: bytes
    children: list["Node"] = field(default_factory=list)
    ctype: str = "text/plain"

    def param(self, name: str) -> str:
        v = self.headers.get_param(name, header="content-type")
        if isinstance(v, tuple):
            v = v[2]
        return str(v or "").strip().lower() if name != "boundary" else str(v or "")

    @property
    def filename(self) -> str:
        return str(self.headers.get_filename() or "").lower()

    def decoded(self, limit: int = MAX_TEXT) -> bytes:
        cte = str(self.headers.get("Content-Transfer-Encoding", "")).strip().lower()
        data = self.body[:limit * 2]
        if cte == "base64":
            try:
                return base64.b64decode(b"".join(data.split()), validate=False)[:limit]
            except (binascii.Error, ValueError):
                return b""
        if cte == "quoted-printable":
            return quopri.decodestring(data)[:limit]
        return data[:limit]


_PARSER = BytesHeaderParser(policy=compat32)


def _split(raw: bytes) -> tuple[bytes, bytes]:
    if raw.startswith(b"\r\n"):
        return b"", raw[2:]
    i = raw.find(b"\r\n\r\n")
    if i < 0:
        return raw, b""
    return raw[:i + 2], raw[i + 4:]


def _children(body: bytes, boundary: str) -> list[bytes]:
    """Body parts between the delimiter lines (RFC 2046 5.1.1): the CRLF before
    a delimiter belongs to it, the preamble and epilogue are dropped."""
    delim = b"--" + boundary.encode("latin-1", "replace")
    parts: list[bytes] = []
    pos = 0
    start = None
    while len(parts) < MAX_NODES:
        i = body.find(delim, pos)
        if i < 0:
            break
        if i > 0 and body[i - 2:i] != b"\r\n":
            pos = i + len(delim)
            continue
        after = i + len(delim)
        closing = body[after:after + 2] == b"--"
        if start is not None:
            parts.append(body[start:max(start, i - 2)])
        if closing:
            break
        eol = body.find(b"\r\n", after)
        if eol < 0:
            break
        start, pos = eol + 2, eol + 2
    return parts


def walk(raw: bytes, path: str = "1", depth: int = 0, budget: list[int] | None = None) -> Node:
    budget = budget if budget is not None else [MAX_NODES]
    budget[0] -= 1
    head, body = _split(raw)
    headers = _PARSER.parsebytes(head)
    node = Node(path, headers, raw, body, ctype=headers.get_content_type().lower())
    if node.ctype.startswith("multipart/") and depth < MAX_DEPTH and budget[0] > 0:
        boundary = node.param("boundary")
        if boundary:
            for n, part in enumerate(_children(body, boundary), 1):
                if budget[0] <= 0:
                    break
                node.children.append(walk(part, f"{path}.{n}", depth + 1, budget))
    elif node.ctype == "message/rfc822" and depth < MAX_DEPTH and budget[0] > 0:
        node.children.append(walk(node.decoded(8 * 1024 * 1024), f"{path}.1", depth + 1, budget))
    return node


def iter_nodes(node: Node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


# --------------------------------------------------------------- autocrypt
def parse_autocrypt(value: str) -> dict | None:
    attrs: dict[str, str] = {}
    for item in value.split(";"):
        k, sep, v = item.partition("=")
        if sep:
            attrs[k.strip().lower()] = v.strip()
    if not attrs.get("addr") or not attrs.get("keydata"):
        return None
    if any(k not in ("addr", "keydata", "prefer-encrypt") and not k.startswith("_") for k in attrs):
        return None                                 # unknown critical attribute: ignore (Autocrypt 1)
    try:
        keydata = base64.b64decode("".join(attrs["keydata"].split()), validate=False)
    except (binascii.Error, ValueError):
        return None
    return {"addr": attrs["addr"].lower(), "prefer_encrypt": attrs.get("prefer-encrypt") == "mutual",
            "keydata": keydata}


# ------------------------------------------------------------------ result
@dataclass
class Item:
    kind: str                   # pgp | smime
    what: str                   # encrypted | signed
    form: str                   # pgp-mime | inline | detached | opaque | enveloped | auth-enveloped
    path: str
    data: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "what": self.what, "form": self.form, "path": self.path, **self.data}


class _State:
    def __init__(self, ctx: AnalysisContext, from_addr: str | None):
        self.ctx = ctx
        self.from_addr = from_addr
        self.items: list[Item] = []
        self.hints: list[dict] = []
        self.mail_certs: list[pgp.Cert] = []       # keys found in this mail (not confirmed)
        self.known_certs: list[pgp.Cert] = []      # keys from WKD (peer_key)
        self.signed_paths: list[str] = []
        self.encrypted_paths: list[str] = []
        self.keys_attached = 0
        self.inner_headers: dict | None = None

    def hint(self, level: str, code: str, **params) -> None:
        h = {"level": level, "code": code, "params": params}
        if h not in self.hints and len(self.hints) < 40:
            self.hints.append(h)


MAX_ATTACHED = 5


def attached_keys(root: Node) -> list[tuple[bytes, pgp.Cert]]:
    """Public keys attached to a mail (application/pgp-keys – Proton, Mailvelope,
    Outlook add-ins), at any depth: (data, certificate) of every readable one."""
    out = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.ctype == "message/rfc822":
            continue                         # a forwarded mail's keys are not the sender's
        stack.extend(reversed(node.children))
        if node.ctype != "application/pgp-keys":
            continue
        data = node.decoded(256 * 1024)
        cert = pgp.cert_from_text(data)
        if cert is not None:
            out.append((data, cert))
        if len(out) >= MAX_ATTACHED:
            break
    return out


def attached_key_of(root: Node, address: str) -> tuple[bytes, pgp.Cert] | None:
    """The attached key of ``address`` – only when exactly one attached key names it
    (two different ones: no way to tell which is meant)."""
    hits = [(d, c) for d, c in attached_keys(root) if address in c.emails]
    if len({c.primary.fingerprint for _, c in hits}) != 1:
        return None
    return hits[0]


def _pgp_check(st: _State, sig_data: bytes, data: bytes) -> dict:
    """Signature status with the confirmed keys first, then keys from this mail."""
    res = pgp.verify(sig_data, data, st.known_certs, st.from_addr)
    source = "wkd" if res.status in ("valid", "invalid", "unsupported") else None
    if res.status == "unknown_key" and st.mail_certs:
        res = pgp.verify(sig_data, data, st.mail_certs, st.from_addr)
        source = "mail" if res.status in ("valid", "invalid", "unsupported") else None
    out = {"status": res.status, "key_id": res.key_id, "fingerprint": res.fingerprint, "algo": res.algo,
           "hash": res.hash, "created": res.created, "uid_match": res.uid_match, "key_source": source,
           "detail": res.detail}
    if res.hash in ("SHA-1", "MD5", "RIPEMD-160"):
        st.hint("warn", "weak_hash", hash=res.hash)
    if res.status == "valid" and source == "mail":
        st.hint("info", "key_from_mail")
    if res.status == "valid" and res.uid_match is False:
        st.hint("warn", "signer_not_sender", signer=", ".join(sorted(_cert_emails(st, res.fingerprint)))[:200] or "?")
    if res.status == "unsupported":
        st.hint("info", "sig_unsupported", algo=res.detail or res.algo or "?")
    return out


def _cert_emails(st: _State, fingerprint: str | None) -> set[str]:
    for c in st.known_certs + st.mail_certs:
        if fingerprint and any(k.fingerprint == fingerprint for k in c.keys()):
            return c.emails
    return set()


def _pgp_message(st: _State, binary: bytes, form: str, path: str) -> None:
    try:
        info = pgp.describe_message(binary)
    except pgp.PgpError:
        info = None
    if info is None or not (info.recipients or info.passwords or info.protection):
        if info is not None and info.signatures:          # a signed (not encrypted) PGP message
            _pgp_signed_message(st, info, form, path)
            return
        if info is not None and (info.compressed or info.one_pass or info.literal is not None):
            # OpenPGP data without encryption whose signature cannot be read: never "encrypted" (K43)
            st.items.append(Item("pgp", "plain", form, path, {"error": "Inhalt und Signatur nicht prüfbar"}))
            return
        st.items.append(Item("pgp", "encrypted", form, path, {"error": "nicht lesbar"}))
        st.encrypted_paths.append(path)
        return
    data = {"recipients": [{"key_id": r.key_id, "algo": r.algo + (f"-{r.bits}" if r.bits else ""),
                            "version": r.version} for r in info.recipients[:50]],
            "recipient_count": len(info.recipients), "passwords": info.passwords,
            "protection": info.protection, "cipher": info.cipher, "aead": info.aead}
    st.items.append(Item("pgp", "encrypted", form, path, data))
    st.encrypted_paths.append(path)
    if info.protection == "sed":
        st.hint("warn", "no_mdc")
    elif info.protection == "aead-ocb":
        st.hint("info", "librepgp_aead")
    for r in info.recipients:
        if r.bits and r.bits < 2048:
            st.hint("warn", "weak_rsa", bits=r.bits)
        if r.algo in ("ML-KEM-768+X25519", "ML-KEM-1024+X448"):
            st.hint("info", "post_quantum", algo=r.algo)
    if any(not r.key_id for r in info.recipients):
        st.hint("info", "hidden_recipient")


def _pgp_signed_message(st: _State, info: pgp.MessageInfo, form: str, path: str) -> None:
    """A one-pass signed message (inline "BEGIN PGP MESSAGE" that is only signed)."""
    data: dict = {}
    if info.literal is not None and not info.compressed and info.signatures:
        sig = info.signatures[0]
        res = pgp.verify_sig(sig, info.literal, st.known_certs, st.from_addr)
        if res.status == "unknown_key" and st.mail_certs:
            res = pgp.verify_sig(sig, info.literal, st.mail_certs, st.from_addr)
        data["signature"] = {"status": res.status, "key_id": res.key_id, "fingerprint": res.fingerprint,
                             "algo": res.algo, "hash": res.hash, "created": res.created,
                             "uid_match": res.uid_match, "detail": res.detail}
    else:
        data["signature"] = {"status": "unknown_key" if not info.compressed else "unsupported",
                             "detail": "komprimiert" if info.compressed else ""}
    st.items.append(Item("pgp", "signed", form, path, data))
    st.signed_paths.append(path)


def _smime_blob(st: _State, node: Node, der: bytes, form_hint: str | None = None) -> None:
    kind = smime.parse_any(der)
    if kind in ("enveloped_data", "authenticated_enveloped_data"):
        try:
            env = smime.describe_envelope(der)
        except smime.SmimeError as exc:
            st.items.append(Item("smime", "encrypted", "enveloped", node.path, {"error": str(exc)}))
            st.encrypted_paths.append(node.path)
            return
        data = {"recipients": [{"kind": r.kind, "algo": r.algo + (f"-{r.bits}" if r.bits else ""),
                                "serial": r.serial, "issuer": r.issuer} for r in env.recipients[:50]],
                "recipient_count": len(env.recipients), "cipher": env.cipher,
                "authenticated": env.authenticated}
        form = "auth-enveloped" if env.kind == "auth_enveloped" else "enveloped"
        st.items.append(Item("smime", "encrypted", form, node.path, data))
        st.encrypted_paths.append(node.path)
        if env.weak:
            st.hint("warn", "weak_cipher", cipher=env.cipher)
        if not env.authenticated:
            st.hint("info", "cbc_malleable", cipher=env.cipher)
        for r in env.recipients:
            if r.bits and r.algo.startswith("RSA") and r.bits < 2048:
                st.hint("warn", "weak_rsa", bits=r.bits)
    elif kind == "signed_data":
        _smime_signed(st, node, der, None, "opaque")
    elif kind:
        st.items.append(Item("smime", "encrypted" if "enc" in kind else "signed", form_hint or "opaque",
                             node.path, {"error": f"Inhaltstyp {kind}"}))
    else:
        st.items.append(Item("smime", "signed" if form_hint == "detached" else "encrypted", form_hint or "opaque",
                             node.path, {"error": "nicht lesbar"}))


def _smime_signed(st: _State, node: Node, der: bytes, content: bytes | None, form: str) -> None:
    roots = smime.system_roots() + smime.own_roots(st.ctx.smime_roots)
    at = st.ctx.arrived_at or st.ctx.now
    try:
        info = smime.verify_signed(der, content, st.from_addr, at=at, roots=roots)
    except smime.SmimeError as exc:
        st.items.append(Item("smime", "signed", form, node.path, {"error": str(exc)}))
        st.signed_paths.append(node.path)
        return
    signers = []
    for s in info.signers:
        signers.append({"status": s.status, "chain": s.chain, "chain_error": s.chain_error, "subject": s.subject,
                        "issuer": s.issuer, "serial": s.serial, "emails": s.emails, "from_match": s.from_match,
                        "eku_ok": s.eku_ok, "hash": s.hash, "algo": s.algo, "bits": s.bits,
                        "signing_time": s.signing_time, "not_after": s.not_after, "detail": s.detail})
        if s.hash in ("SHA-1", "MD5"):
            st.hint("warn", "weak_hash", hash=s.hash)
        if s.algo == "RSA" and s.bits and s.bits < 2048:
            st.hint("warn", "weak_rsa", bits=s.bits)
        if s.status == "valid":
            if s.from_match is False:
                st.hint("warn", "signer_not_sender", signer=", ".join(s.emails)[:200] or "?")
            if s.eku_ok is False:
                st.hint("warn", "no_email_eku")
            if s.chain == "untrusted":
                st.hint("info", "chain_untrusted", error=s.chain_error or "")
            elif s.chain == "unknown":
                st.hint("info", "chain_unknown")
    st.items.append(Item("smime", "signed", form, node.path, {"signers": signers}))
    st.signed_paths.append(node.path)
    if form == "opaque" and info.content:
        inner = info.content if b"\r\n" in info.content[:4096] else info.content.replace(b"\n", b"\r\n")
        sub = walk(inner, node.path + ".i")
        _protected_headers(st, sub, signed=True)
        _scan(st, sub, depth=1)


def _protected_headers(st: _State, node: Node, signed: bool) -> None:
    """RFC 9788: the header section of the cryptographic payload carries the
    protected headers (hp= or the older protected-headers= parameter)."""
    hp = node.param("hp") or ("clear" if node.param("protected-headers") else "")
    if not hp:
        return
    inner = {k: str(node.headers.get(k) or "") for k in ("Subject", "From", "To", "Date") if node.headers.get(k)}
    st.inner_headers = {"hp": hp, "signed": signed, "headers": inner}
    outer_subject = (st.ctx.first("Subject") or "").strip()
    if inner.get("Subject") and outer_subject and inner["Subject"].strip() != outer_subject \
            and outer_subject.lower() not in HIDDEN_SUBJECTS:
        st.hint("warn", "protected_subject", inner=decode_header_value(inner["Subject"]).strip()[:200])
    if inner.get("From"):
        inner_from = parse_from(inner["From"]).addr
        if inner_from and st.from_addr and inner_from.lower() != st.from_addr.lower():
            st.hint("warn", "from_differs", inner=inner_from[:200])


def _is_pkcs7_mime(node: Node) -> bool:
    return node.ctype in ("application/pkcs7-mime", "application/x-pkcs7-mime") or (
        node.ctype == "application/octet-stream" and node.filename.endswith(".p7m"))


def _scan(st: _State, node: Node, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        return
    ct = node.ctype
    if ct == "multipart/signed" and len(node.children) >= 2:
        proto = node.param("protocol")
        signed_part, sig_part = node.children[0], node.children[1]
        if proto == "application/pgp-signature":
            blocks = pgp.dearmor(sig_part.decoded(256 * 1024))
            sig = blocks[0][1] if blocks else sig_part.decoded(256 * 1024)
            st.items.append(Item("pgp", "signed", "pgp-mime", node.path,
                                 {"signature": _pgp_check(st, sig, signed_part.raw)}))
            st.signed_paths.append(node.path)
        elif proto in ("application/pkcs7-signature", "application/x-pkcs7-signature"):
            _smime_signed(st, node, sig_part.decoded(1024 * 1024), signed_part.raw, "detached")
        _protected_headers(st, signed_part, signed=True)
        _scan(st, signed_part, depth + 1)
        return
    if ct == "multipart/encrypted" and node.param("protocol") == "application/pgp-encrypted":
        if len(node.children) >= 2:
            blocks = pgp.dearmor(node.children[1].decoded(4 * 1024 * 1024))
            _pgp_message(st, blocks[0][1] if blocks else node.children[1].decoded(4 * 1024 * 1024),
                         "pgp-mime", node.path)
        else:
            st.items.append(Item("pgp", "encrypted", "pgp-mime", node.path, {"error": "unvollständig"}))
            st.encrypted_paths.append(node.path)
        _protected_headers(st, node, signed=False)
        return
    if _is_pkcs7_mime(node):
        _smime_blob(st, node, node.decoded(smime.MAX_DER), None)
        _protected_headers(st, node, signed=False)
        return
    if ct in ("application/pgp-keys",):
        st.keys_attached += 1               # read before the scan (attached_keys)
        return
    if ct.startswith("multipart/") or ct == "message/rfc822":
        for c in node.children:
            _scan(st, c, depth + 1)
        return
    if ct in ("text/plain", "text/html") or ct.startswith("application/pgp"):
        data = node.decoded()
        if b"-----BEGIN PGP" not in data:
            return
        if ct == "text/html":
            st.hint("warn", "inline_html")
        if b"-----BEGIN PGP PUBLIC KEY BLOCK-----" in data:
            st.keys_attached += 1
            cert = pgp.cert_from_text(data)
            if cert is not None and len(st.mail_certs) < 5:
                st.mail_certs.append(cert)
        if b"-----BEGIN PGP SIGNED MESSAGE-----" in data:
            parts = pgp.cleartext_parts(data)
            if parts is not None:
                signed, sig = parts
                st.items.append(Item("pgp", "signed", "inline", node.path,
                                     {"signature": _pgp_check(st, sig, signed)}))
            else:
                st.items.append(Item("pgp", "signed", "inline", node.path, {"error": "unvollständig"}))
            st.signed_paths.append(node.path)
        for kind, b in pgp.dearmor(data):
            if kind == "MESSAGE":
                _pgp_message(st, b, "inline", node.path)


def _mixed(st: _State, root: Node) -> None:
    """EFAIL patterns: protected and unprotected parts side by side. An
    encrypted part between unencrypted HTML parts is the classic direct
    exfiltration layout; a signed part with unsigned additions (often a list
    footer) only covers part of what is shown."""
    protected = set(st.signed_paths) | set(st.encrypted_paths)
    if not protected:
        return

    def inside(path: str) -> bool:
        return any(path == p or path.startswith(p + ".") for p in protected)

    others = [n for n in iter_nodes(root) if not n.ctype.startswith("multipart/") and not inside(n.path)
              and n.path != "1" and not n.ctype.startswith(("application/pkcs7-signature",
                                                           "application/pgp-signature"))]
    shown = [n for n in others if n.ctype in ("text/plain", "text/html")
             and "attachment" not in str(n.headers.get("Content-Disposition", "")).lower()]
    if st.encrypted_paths and any(n.ctype == "text/html" for n in shown):
        st.hint("warn", "efail_mixed")
    elif shown and root.ctype.startswith("multipart/") and inside_any_child(root, protected):
        st.hint("info", "partly_protected", parts=len(shown))


def inside_any_child(root: Node, protected: set[str]) -> bool:
    return any(c.path in protected or any(p.startswith(c.path + ".") for p in protected) for c in root.children)


# ------------------------------------------------------------------ module
FINDINGS = {
    "sig_invalid": "Digitale Signatur ungültig",
    "signer_not_sender": "Signatur gehört nicht zur Absenderadresse",
    "efail_mixed": "Verschlüsselter Teil zwischen unverschlüsselten HTML-Teilen (EFAIL-Muster)",
    "from_differs": "Geschützter Absender weicht vom sichtbaren ab",
}
# a confirmed signature of the sender: a positive note, never a change of the traffic light
GOOD = "Digital signiert – Inhalt unverändert, Unterzeichner ist der Absender"


class E2eModule(Module):
    name = "e2e"
    title = "Verschlüsselung"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        sender = parse_from(ctx.first("From"))
        from_addr = sender.addr.lower() if sender.addr and not sender.problem else None
        st = _State(ctx, from_addr)
        st.known_certs = [c for c in (pgp.cert_from_text(k) for k in ctx.peer_keys[:5])
                          if c is not None]
        autocrypt = None
        for value in ctx.values("Autocrypt")[:3]:
            ac = parse_autocrypt(value)
            if ac is None:
                continue
            cert = pgp.parse_cert(ac["keydata"])
            if cert is None:
                continue
            same = bool(from_addr) and ac["addr"] == from_addr
            autocrypt = {"addr": ac["addr"], "prefer_encrypt": ac["prefer_encrypt"],
                         "fingerprint": cert.primary.fingerprint, "algo": cert.primary.algo_name,
                         "matches_from": same}
            if same:
                st.mail_certs.insert(0, cert)
            break
        if ctx.truncated:
            data = {"items": [], "hints": [], "autocrypt": autocrypt, "truncated": True}
            return ModuleResult("none", "nur Kopfzeilen gespeichert", data)
        root = walk(ctx.raw)
        # attached keys are known before the signatures are checked – the key is often
        # inside the signed part itself (R7-B8); the sender's own key first
        attached = None
        found = attached_keys(root)
        own = attached_key_of(root, from_addr) if from_addr else None
        if own is not None:
            attached = {"fingerprint": own[1].primary.fingerprint, "algo": own[1].primary.algo_name,
                        "matches_from": True}
        elif found:
            attached = {"fingerprint": found[0][1].primary.fingerprint, "algo": found[0][1].primary.algo_name,
                        "matches_from": False}
        for _, cert in ([own] if own else []) + [f for f in found if own is None or f[1] is not own[1]]:
            if len(st.mail_certs) < MAX_ATTACHED and cert not in st.mail_certs:
                st.mail_certs.append(cert)
        _scan(st, root)
        _mixed(st, root)
        encrypted = bool(st.encrypted_paths)
        signed = bool(st.signed_paths)
        outer_subject = (ctx.first("Subject") or "").strip()
        if encrypted:
            if outer_subject.lower() in HIDDEN_SUBJECTS:
                header_protection = "hidden"
            else:
                header_protection = None
                if outer_subject:
                    st.hint("info", "subject_visible")
        else:
            header_protection = "signed" if st.inner_headers and st.inner_headers.get("signed") else None
        sigs = _signature_states(st.items)
        findings = []
        if "invalid" in sigs:
            findings.append({"level": "warn", "area": "crypto", "title": FINDINGS["sig_invalid"], "detail": ""})
        for h in st.hints:
            if h["code"] in ("signer_not_sender", "efail_mixed", "from_differs"):
                detail = h["params"].get("signer") or h["params"].get("inner") or ""
                findings.append({"level": "warn", "area": "crypto", "title": FINDINGS[h["code"]], "detail": detail})
        if _confirmed(_best(st.items)) and "invalid" not in sigs:
            findings.append({"level": "info", "area": "crypto", "title": GOOD, "detail": ""})
        methods = sorted({f"{i.kind}:{i.form}" for i in st.items})
        data = {"items": [i.as_dict() for i in st.items[:30]], "encrypted": encrypted, "signed": signed,
                "methods": methods, "hints": st.hints, "autocrypt": autocrypt,
                "keys_attached": st.keys_attached, "attached_key": attached, "header_protection": header_protection,
                "inner_headers": st.inner_headers, "findings": findings,
                "signature": _best(st.items), "from": from_addr}
        if not st.items:
            if autocrypt or st.keys_attached:
                return ModuleResult("info", "nicht verschlüsselt, Schlüssel angeboten", data)
            return ModuleResult("none", "nicht verschlüsselt, nicht signiert", data)
        status = "fail" if "invalid" in sigs else "pass" if _confirmed(data["signature"]) else "info"
        return ModuleResult(status, _summary(st.items, encrypted, signed, data["signature"]), data)


def _signature_states(items: list[Item]) -> set[str]:
    out = set()
    for i in items:
        if i.what != "signed":
            continue
        if "signature" in i.data:
            out.add(i.data["signature"].get("status"))
        for s in i.data.get("signers", []):
            out.add(s.get("status"))
    return out


def _best(items: list[Item]) -> dict | None:
    """The signature shown next to the subject: an invalid one wins, then a
    valid one, then whatever there is."""
    sigs = []
    for i in items:
        if i.what != "signed":
            continue
        if "signature" in i.data:
            s = i.data["signature"]
            sigs.append({"kind": i.kind, "status": s.get("status"), "from_match": s.get("uid_match"),
                         "confirmed": s.get("key_source") == "wkd", "key_id": s.get("key_id"),
                         "fingerprint": s.get("fingerprint")})
        for s in i.data.get("signers", []):
            sigs.append({"kind": i.kind, "status": s.get("status"), "from_match": s.get("from_match"),
                         "confirmed": s.get("chain") == "trusted", "subject": s.get("subject"),
                         "issuer": s.get("issuer")})
    if not sigs:
        return None
    order = {"invalid": 0, "valid": 1}
    return sorted(sigs, key=lambda s: order.get(s["status"], 2))[0]


def _confirmed(sig: dict | None) -> bool:
    return bool(sig and sig["status"] == "valid" and sig.get("from_match") and sig.get("confirmed"))


def _summary(items: list[Item], encrypted: bool, signed: bool, sig: dict | None) -> str:
    kinds = sorted({"S/MIME" if i.kind == "smime" else "OpenPGP" for i in items})
    parts = [" + ".join(kinds)]
    if encrypted:
        n = max((i.data.get("recipient_count", 0) for i in items if i.what == "encrypted"), default=0)
        parts.append(f"verschlüsselt an {n} Empfänger" if n else "verschlüsselt")
    if not encrypted and not signed and any(i.what == "plain" for i in items):
        parts.append("ohne Verschlüsselung")
    if signed:
        state = (sig or {}).get("status")
        parts.append({"valid": "Signatur gültig", "invalid": "Signatur ungültig",
                      "unknown_key": "Signatur nicht prüfbar (Schlüssel unbekannt)",
                      "unsupported": "Signatur nicht prüfbar"}.get(state, "signiert"))
    return ", ".join(parts)
