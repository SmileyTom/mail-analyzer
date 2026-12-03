"""SMTP submission with a clear error classification.

``submit()`` runs the SMTP dialogue step by step so that a failure can be
classified precisely:

* ``temporary`` – nothing was delivered, retrying later may work (4xx,
  connection problems before DATA)
* ``permanent`` – nothing was delivered, retrying will not help (5xx, login)
* ``uncertain`` – the connection broke while the message was being
  transferred: the server may or may not have accepted it. Never retried
  automatically (no duplicate mails).
"""

from __future__ import annotations

import logging
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from typing import Callable, Literal

from . import netguard
from .config import AccountConfig

log = logging.getLogger("mailanalyzer.smtp")


class SendError(Exception):
    def __init__(self, message: str, kind: Literal["temporary", "permanent", "uncertain"],
                 code: int | None = None):
        super().__init__(message)
        self.kind, self.code = kind, code


@dataclass
class SendResult:
    response: str
    refused: dict[str, str] = field(default_factory=dict)  # recipients the server rejected


def _text(resp) -> str:
    if isinstance(resp, bytes):
        return resp.decode("utf-8", "replace")
    return str(resp)


def _kind(code: int | None) -> Literal["temporary", "permanent"]:
    return "temporary" if code is not None and 400 <= code < 500 else "permanent"


# EHLO name: not the machine's (container's) host name – the server learns nothing about the setup
EHLO_NAME = "[127.0.0.1]"


class _PinnedSMTP(smtplib.SMTP):
    """Connects to ``address`` (the checked IP, or the name itself) and greets ``host``."""

    def __init__(self, address: str, host: str, port: int, **kw):
        self._address = address
        super().__init__(host, port, local_hostname=EHLO_NAME, **kw)

    def _get_socket(self, host, port, timeout):
        return super()._get_socket(self._address, port, timeout)


class _PinnedSMTP_SSL(smtplib.SMTP_SSL):
    def __init__(self, address: str, host: str, port: int, **kw):
        self._address = address
        super().__init__(host, port, local_hostname=EHLO_NAME, **kw)

    def _get_socket(self, host, port, timeout):
        sock = socket.create_connection((self._address, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._host)   # certificate for the name


def connect(cfg: AccountConfig) -> smtplib.SMTP:
    """Connected, encrypted and logged-in SMTP session."""
    smtp = cfg.send.smtp
    assert smtp is not None
    context = ssl.create_default_context()
    if not smtp.tls_verify:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    address = netguard.mail_address(smtp.host, smtp.port, cfg._public_only)
    if smtp.security == "tls":
        conn = _PinnedSMTP_SSL(address, smtp.host, smtp.port, timeout=smtp.timeout, context=context)
    else:
        conn = _PinnedSMTP(address, smtp.host, smtp.port, timeout=smtp.timeout)
        conn.ehlo()
        if not conn.has_extn("starttls"):
            conn.close()
            raise SendError(f"{smtp.host} bietet kein STARTTLS an – unverschlüsselt wird nicht gesendet",
                            "permanent")
        conn.starttls(context=context)
    conn.ehlo()
    conn.login(cfg.send.username or cfg.username, cfg.smtp_password())
    return conn


def submit(cfg: AccountConfig, envelope_from: str, rcpts: list[str], data: bytes,
           connector: Callable[[AccountConfig], smtplib.SMTP] | None = None) -> SendResult:
    if not rcpts:
        raise SendError("Keine Empfänger", "permanent")
    try:
        conn = (connector or connect)(cfg)
    except SendError:
        raise
    except netguard.PrivateTarget as exc:     # nothing was sent: a clear failure, not "uncertain"
        raise SendError(f"SMTP-Server nicht erlaubt: {exc}", "permanent") from exc
    except smtplib.SMTPAuthenticationError as exc:
        raise SendError(f"Anmeldung am SMTP-Server abgelehnt: {exc.smtp_code} {_text(exc.smtp_error)}",
                        "permanent", exc.smtp_code) from exc
    except smtplib.SMTPResponseException as exc:
        raise SendError(f"SMTP-Server: {exc.smtp_code} {_text(exc.smtp_error)}", _kind(exc.smtp_code),
                        exc.smtp_code) from exc
    except (OSError, smtplib.SMTPException, ssl.SSLError) as exc:
        raise SendError(f"Keine Verbindung zum SMTP-Server: {exc}", "temporary") from exc

    try:
        options = []
        try:
            if hasattr(conn, "ehlo_or_helo_if_needed"):
                conn.ehlo_or_helo_if_needed()
        except (OSError, smtplib.SMTPException) as exc:
            raise SendError(f"SMTP-Server antwortet nicht: {exc}", "temporary") from exc
        if any(b > 127 for b in data) and conn.has_extn("8bitmime"):
            options.append("BODY=8BITMIME")
        try:
            code, resp = conn.mail(envelope_from, options)
            if code != 250:
                raise SendError(f"Absender abgelehnt: {code} {_text(resp)}", _kind(code), code)
            refused: dict[str, str] = {}
            codes: list[int] = []
            for r in rcpts:
                code, resp = conn.rcpt(r)
                if code not in (250, 251):
                    refused[r] = f"{code} {_text(resp)}"
                    codes.append(code)
            if len(refused) == len(rcpts):
                kind = "temporary" if any(400 <= c < 500 for c in codes) else "permanent"
                first = next(iter(refused.items()))
                raise SendError(f"Alle Empfänger abgelehnt, z. B. {first[0]}: {first[1]}", kind, codes[0])
        except SendError:
            raise
        except smtplib.SMTPResponseException as exc:
            raise SendError(f"SMTP-Server: {exc.smtp_code} {_text(exc.smtp_error)}", _kind(exc.smtp_code),
                            exc.smtp_code) from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise SendError(f"Verbindung abgebrochen (vor dem Senden): {exc}", "temporary") from exc

        # From here on the server may already hold the message.
        try:
            code, resp = conn.data(data)
        except smtplib.SMTPDataError as exc:  # DATA refused before any content was sent
            raise SendError(f"SMTP-Server: {exc.smtp_code} {_text(exc.smtp_error)}", _kind(exc.smtp_code),
                            exc.smtp_code) from exc
        except (OSError, smtplib.SMTPException, socket.timeout) as exc:
            raise SendError(f"Verbindung während der Übertragung abgebrochen: {exc} – "
                            "unklar, ob die Mail angekommen ist", "uncertain") from exc
        if code != 250:
            raise SendError(f"Mail abgelehnt: {code} {_text(resp)}", _kind(code), code)
        return SendResult(response=f"{code} {_text(resp)}", refused=refused)
    finally:
        try:
            conn.quit()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
