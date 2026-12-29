"""Display of S/MIME, OpenPGP and transport security (tab "Verschlüsselung").

The analysis results come from analysis/e2e.py and analysis/transport.py;
the per-domain checks from netchecks.py. Texts are German with placeholders
and translated in the template like the other analysis texts.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AnalysisResult, Message

log = logging.getLogger("mailanalyzer.keys")

# hint codes of analysis/e2e.py → (level class, text, help anchor)
HINTS: dict[str, str] = {
    "weak_hash": "Veraltetes Hash-Verfahren {hash} in der Signatur.",
    "weak_rsa": "Schwacher RSA-Schlüssel mit {bits} Bit (unter 2048).",
    "weak_cipher": "Veraltete Verschlüsselung {cipher}.",
    "no_mdc": "OpenPGP ohne Integritätsschutz (altes SED-Paket ohne MDC) – Inhalt kann unbemerkt verändert werden.",
    "librepgp_aead": "Verschlüsselt im LibrePGP-Format (OCB). Zum Lesen braucht ein Programm dieses Format.",
    "cbc_malleable": "S/MIME mit {cipher} ohne Manipulationsschutz – unsigniert anfällig für EFAIL-artige Angriffe.",
    "post_quantum": "Post-Quanten-Verfahren {algo} (RFC 9980).",
    "hidden_recipient": "Mindestens ein Empfänger ist verborgen (anonyme Schlüssel-ID).",
    "key_from_mail": "Der Schlüssel stammt nur aus dieser Mail (Autocrypt oder Anhang) – er belegt nicht, wem er gehört.",
    "signer_not_sender": "Die Signatur stammt von {signer}, nicht von der Absenderadresse.",
    "sig_unsupported": "Signatur-Verfahren {algo} kann hier nicht geprüft werden.",
    "no_email_eku": "Das Zertifikat ist nicht für E-Mail-Schutz ausgestellt (Extended Key Usage).",
    "chain_untrusted": "Zertifikatskette nicht bestätigt: {error}",
    "chain_unknown": "Zertifikatskette nicht prüfbar (keine Wurzelzertifikate).",
    # results before 1.9 (without the subject); since then protected_subject (K46)
    "subject_differs": "Der geschützte Betreff weicht vom sichtbaren ab – maßgeblich ist der geschützte, wenn die "
                       "Signatur gültig ist.",
    "protected_subject": "Der geschützte Betreff „{inner}“ weicht vom sichtbaren ab – maßgeblich ist der geschützte, "
                         "wenn die Signatur gültig ist.",
    "from_differs": "Der geschützte Absender ({inner}) weicht vom sichtbaren ab.",
    "subject_visible": "Der Betreff ist nicht verschlüsselt und für jeden Server unterwegs lesbar.",
    "inline_html": "Inline-PGP in einem HTML-Teil – unsicher (EFAIL) und oft fehlerhaft dargestellt.",
    "efail_mixed": "Verschlüsselter Teil zwischen unverschlüsselten HTML-Teilen – typisches EFAIL-Muster.",
    "partly_protected": "Nur ein Teil der Mail ist geschützt – {parts} weitere(r) Textteil(e) ohne Schutz (z. B. Fußzeile einer Mailingliste).",
}
WARN_HINTS = {"weak_hash", "weak_rsa", "weak_cipher", "no_mdc", "signer_not_sender", "no_email_eku",
              "subject_differs", "protected_subject", "from_differs", "inline_html", "efail_mixed"}
NOTES = {"strict_but_plain": "Die Absender-Domain verlangt TLS für Mail, die sie empfängt (MTA-STS oder DANE). "
                             "Diese Mail lief über eine Station ohne erkennbares TLS – für ihren eigenen Versand "
                             "ist das keine Pflicht, aber ungewöhnlich."}


def e2e_of(s: Session, message_id: int, confirmed_fpr: str | None = None) -> dict | None:
    """The newest e2e result of a mail (for the symbol next to the subject).
    ``confirmed_fpr``: the fingerprint the user compared with the sender – a valid
    signature with that key counts as confirmed in the display (K45; the shared
    analysis and the traffic light stay the same for everybody)."""
    row = s.scalar(select(AnalysisResult).where(AnalysisResult.message_id == message_id,
                                                AnalysisResult.module == "e2e")
                   .order_by(AnalysisResult.id.desc()).limit(1))
    if row is None or not isinstance(row.result, dict):
        return None
    data = row.result
    if not data.get("encrypted") and not data.get("signed"):
        return None
    sig = data.get("signature") if isinstance(data.get("signature"), dict) else None
    if (sig and confirmed_fpr and sig.get("status") == "valid" and not sig.get("confirmed")
            and (sig.get("fingerprint") or "").lower() == confirmed_fpr.lower()):
        sig = {**sig, "confirmed": True, "from_match": True, "by_user": True}
    # a signed subject (RFC 9788) is the subject only with a valid signature (K46)
    inner = data.get("inner_headers") if isinstance(data.get("inner_headers"), dict) else {}
    subject = None
    if inner.get("signed") and sig and sig.get("status") == "valid" and isinstance(inner.get("headers"), dict):
        from ..parsing import decode_header_value
        subject = decode_header_value(str(inner["headers"].get("Subject") or "")).strip()[:998] or None
    return {"status": row.status, "summary": row.summary, "encrypted": bool(data.get("encrypted")),
            "signed": bool(data.get("signed")), "sig": sig, "subject": subject}


def crypto_tab(s: Session, msg: Message, ctx: dict, config, store=None) -> None:
    from ..netchecks import domain_view, own_domains
    from ..models import DomainTransport
    ctx["peer"] = _peer(s, msg, store)
    results = ctx.get("results") or {}
    tr = results.get("transport")
    transport = tr.result if tr is not None and isinstance(tr.result, dict) else None
    domain = (msg.from_addr or "").rpartition("@")[2].strip(">").lower()
    ctx["domain_view"] = domain_view(s, domain, transport)
    ctx["checks"] = config.checks
    own = own_domains(config)[:10]
    ctx["own_domains"] = [(d, s.get(DomainTransport, d)) for d in own]
    ctx["hint_texts"] = HINTS
    ctx["warn_hints"] = WARN_HINTS
    ctx["note_texts"] = NOTES


def _peer(s: Session, msg: Message, store) -> dict | None:
    """The sender's key as the writer would use it (trust level, link to compare it)."""
    from .. import cryptosend, keystore, tenancy
    uid = tenancy.user_id()
    addr = keystore.norm_address(msg.from_addr or "").strip("<>")
    if store is None or not uid or "@" not in addr or not keystore.load_policy(s).enabled:
        return None
    try:
        key = cryptosend.find_keys(s, store, [addr], keystore.user_prefs(s, uid)["confirmed"])[addr]
    except Exception:              # noqa: BLE001 – the tab must open anyway
        log.exception("sender key of message %s", msg.id)
        return None
    if key is None:
        return None
    return {"address": addr, "trust": key.trust, "source": key.source,
            "groups": keystore.fingerprint_groups(key.fingerprint)}


def checks_values(form) -> dict:
    """Section ``checks`` from the features form (only when its fields were sent)."""
    if form.get("checks_form") is None:
        return {}
    return {"checks": {
        "wkd": form.get("check_wkd") == "on", "mta_sts": form.get("check_mta_sts") == "on",
        "dane": form.get("check_dane") == "on", "tls_rpt": form.get("check_tls_rpt") == "on",
        "dane_resolver": str(form.get("dane_resolver") or "").strip()[:64],
        "smime_roots": str(form.get("smime_roots") or "").strip()[:500]}}
