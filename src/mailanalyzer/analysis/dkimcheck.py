"""Own DKIM and ARC verification (dkimpy)."""

from __future__ import annotations

import base64
import logging
import re

import dkim

from .base import AnalysisContext, Module, ModuleResult
from .dmarccheck import transient

_TAG = re.compile(r"\s*([a-zA-Z0-9_]+)\s*=\s*(.*?)\s*(?:;|$)", re.S)


class _Collect(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.INFO:
            self.messages.append(record.getMessage())


def _logger() -> tuple[logging.Logger, _Collect]:
    log = logging.Logger("dkim-check")  # private, not attached to the root logger
    handler = _Collect()
    log.addHandler(handler)
    return log, handler


def parse_tags(value: str) -> dict[str, str]:
    tags = {}
    for k, v in _TAG.findall(value.replace("\r\n", "")):
        tags[k.lower()] = re.sub(r"\s+", "", v) if k.lower() in ("b", "bh", "p") else v.strip()
    return tags


def _key_info(record: str | None) -> dict:
    if not record:
        return {}
    tags = parse_tags(record)
    info = {"record": record, "k": tags.get("k", "rsa"), "t": tags.get("t"), "h": tags.get("h"),
            "revoked": tags.get("p", "x") == ""}
    p = tags.get("p")
    if p and info["k"] == "rsa":
        try:
            from dkim.crypto import parse_public_key
            pk = parse_public_key(base64.b64decode(p))
            info["bits"] = pk["modulus"].bit_length()
        except Exception:
            info["bits"] = None
    elif p and info["k"] == "ed25519":
        info["bits"] = 256
    return info


def _header_counts(headers: list[tuple[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for n, _ in headers:
        counts[n.lower()] = counts.get(n.lower(), 0) + 1
    return counts


NOT_CHECKABLE = "nicht prüfbar – gespeichert sind nur die Kopfzeilen, nicht der Mailtext"


class _HeaderOnlyDKIM(dkim.DKIM):
    """Verifies b= over the headers only. The body hash (bh=) needs the body,
    which is not stored – but a signature that fails over the headers is
    invalid whatever the body was (SR4 B4-07)."""

    def verify_sig_process(self, sig, include_headers, sig_header, dnsfunc):
        sig = {k: v for k, v in sig.items() if k != b"bh"}
        return super().verify_sig_process(sig, include_headers, sig_header, dnsfunc)


class DkimModule(Module):
    name = "dkim"
    title = "DKIM"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        sig_values = ctx.values("DKIM-Signature")
        if not sig_values:
            return ModuleResult("none", "keine DKIM-Signatur", {"signatures": []})
        counts = _header_counts(ctx.headers)
        # trailing empty lines do not count for DKIM (both canonicalisations drop them)
        body_len = (len(ctx.raw.split(b"\r\n\r\n", 1)[-1].rstrip(b"\r\n")) + 2
                    if b"\r\n\r\n" in ctx.raw else None)
        sigs = []
        for idx, value in enumerate(sig_values):
            tags = parse_tags(value)
            h_list = [h.strip().lower() for h in tags.get("h", "").split(":") if h.strip()]
            log, collector = _logger()
            entry: dict = {
                "index": idx, "d": tags.get("d"), "s": tags.get("s"), "a": tags.get("a"),
                "c": tags.get("c", "simple/simple"), "i": tags.get("i"), "l": tags.get("l"),
                "t": tags.get("t"), "x": tags.get("x"), "h": h_list,
                "signs_from": "from" in h_list,
                "oversigned": sorted({h for h in h_list if h_list.count(h) > counts.get(h, 0)}),
                "unsigned_present": sorted({h for h in ("subject", "to", "date", "reply-to", "cc")
                                            if counts.get(h) and h not in h_list}),
            }
            if tags.get("l") and body_len is not None and not ctx.truncated:
                entry["l_warning"] = int(tags["l"]) < body_len if tags["l"].isdigit() else True
            try:
                # headers only: the signature covers the body, which is not stored
                d = (_HeaderOnlyDKIM if ctx.truncated else dkim.DKIM)(ctx.raw, logger=log, minkey=1024)
                ok = d.verify(idx=idx, dnsfunc=ctx.dns.dkim_dnsfunc)
                entry["result"] = ("neutral" if ctx.truncated else "pass") if ok else "fail"
                entry["keysize"] = getattr(d, "keysize", None) or None
            except dkim.DKIMException as exc:
                entry["result"] = "permerror" if "KeyFormat" in type(exc).__name__ else "fail"
                collector.messages.append(f"{type(exc).__name__}: {exc}")
            except Exception as exc:  # malformed input must never crash the pipeline
                entry["result"] = "error"
                collector.messages.append(f"{type(exc).__name__}: {exc}")
            entry["reason"] = "; ".join(collector.messages) or None
            if entry["result"] != "pass" and entry["reason"] and "body hash mismatch" in entry["reason"]:
                entry["body_hash_mismatch"] = True
            if entry.get("d") and entry.get("s"):
                name = f"{entry['s']}._domainkey.{entry['d']}"
                rec = next((x for x in reversed(ctx.dns.log) if x["name"].lower() == name.lower()), None)
                entry["key"] = _key_info(rec["records"][0] if rec and rec["records"] else None)
                entry["key_lookup"] = {"name": name, "error": rec["error"] if rec else None,
                                       "at": rec["at"] if rec else None}
                if entry["result"] in ("fail", "permerror") and transient(entry["key_lookup"]["error"]):
                    # the key could not be fetched (timeout, SERVFAIL): no verdict on this signature
                    entry["result"] = "temperror"
            sigs.append(entry)

        passed = [s for s in sigs if s["result"] == "pass"]
        status = "pass" if passed else ("temperror" if any(s["result"] == "temperror" for s in sigs) else "fail")
        summary = ", ".join(f"{s['d']}: {s['result']}" for s in sigs)
        data = {"signatures": sigs, "domains": sorted({s["d"].lower() for s in sigs if s.get("d")}),
                "pass_domains": sorted({s["d"].lower() for s in passed if s.get("d")})}
        if ctx.truncated:
            header_ok = sorted({s["d"].lower() for s in sigs if s["result"] == "neutral" and s.get("d")})
            data.update({"truncated": True, "header_ok_domains": header_ok})
            if header_ok:
                status, summary = "neutral", NOT_CHECKABLE
            elif status == "fail":
                summary = "Signatur schon über die Kopfzeilen ungültig – " + summary
        # age from the delivery, not from Date: – the sender could make a fresh failure look
        # like an old key rotation (SR5 B5-09)
        if ctx.arrived_at and (ctx.now - ctx.arrived_at).days > 30:
            data["late_verification_days"] = (ctx.now - ctx.arrived_at).days
        return ModuleResult(status, summary, data)


class ArcModule(Module):
    name = "arc"
    title = "ARC"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        if not ctx.values("ARC-Seal"):
            return ModuleResult("none", "keine ARC-Kette", {})
        if ctx.truncated:
            return ModuleResult("neutral", NOT_CHECKABLE, {"truncated": True})
        log, collector = _logger()
        try:
            cv, results, reason = dkim.arc_verify(ctx.raw, logger=log, dnsfunc=ctx.dns.dkim_dnsfunc)
        except Exception as exc:
            return ModuleResult("error", f"{type(exc).__name__}: {exc}", {})
        cv = (cv.decode() if isinstance(cv, bytes) else str(cv)).lower()
        instances = []
        for r in results or []:
            instances.append({k: (v.decode() if isinstance(v, bytes) else v) for k, v in r.items()})
        reason = reason.decode() if isinstance(reason, bytes) else reason
        return ModuleResult(cv, f"cv={cv} ({len(instances)} Instanz(en))",
                            {"cv": cv, "instances": instances, "reason": reason,
                             "log": collector.messages})
