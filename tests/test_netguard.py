"""NEU-04: targets of users without admin rights are checked right before every
connection, and the connection goes to the checked address (no second DNS answer)."""
from __future__ import annotations

import socket

import pytest

from mailanalyzer import assistant, netguard, smtp, worker
from mailanalyzer.config import AccountConfig

PUBLIC = "93.184.215.14"


class Stop(Exception):
    pass


class Answers(dict):
    """host → IP, plus the recorded connection attempts."""
    def __init__(self):
        super().__init__()
        self.connects: list[tuple] = []


@pytest.fixture
def dns(monkeypatch):
    """Name → address; connections are recorded and stopped."""
    answers = Answers()
    connects = answers.connects

    def getaddrinfo(host, port, *a, **k):
        ip = answers.get(host, host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    def create_connection(address, *a, **k):
        connects.append(address)
        raise Stop(address)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    monkeypatch.delenv(netguard.ALLOW_ENV, raising=False)
    return answers


def account(**kw) -> AccountConfig:
    cfg = AccountConfig.model_validate({"id": "x", "host": "imap.rebind.example", "port": 993,
                                        "username": "u@example.org", "password_env": "X", **kw})
    cfg._public_only = True
    return cfg


def test_imap_checks_the_name_again_and_uses_the_checked_address(dns):
    dns["imap.rebind.example"] = "127.0.0.1"          # pointed inside after it was saved
    with pytest.raises(netguard.PrivateTarget):
        worker.connect(account())
    assert dns.connects == []
    dns["imap.rebind.example"] = PUBLIC
    with pytest.raises(Stop):
        worker.connect(account())
    assert dns.connects == [(PUBLIC, 993)]
    dns.connects.clear()
    with pytest.raises(Stop):                         # STARTTLS / plain path as well
        worker.connect(account(port=143, tls="starttls"))
    assert dns.connects == [(PUBLIC, 143)]


def test_admin_mailboxes_connect_by_name(dns):
    cfg = account()
    cfg._public_only = False
    dns["imap.rebind.example"] = "10.0.0.5"           # a mail server at home is fine for admins
    with pytest.raises(Stop):
        worker.connect(cfg)
    assert dns.connects == [("imap.rebind.example", 993)]


def test_smtp_uses_the_checked_address(dns):
    cfg = account(mode="read_write",
                  send={"enabled": True, "smtp": {"host": "smtp.rebind.example", "port": 465, "security": "tls"}})
    dns["smtp.rebind.example"] = "192.168.1.1"
    with pytest.raises(netguard.PrivateTarget):
        smtp.connect(cfg)
    dns["smtp.rebind.example"] = PUBLIC
    with pytest.raises(Stop):
        smtp.connect(cfg)
    assert dns.connects == [(PUBLIC, 465)]


def test_ai_requests_go_to_the_checked_address(dns):
    dns["ai.rebind.example"] = PUBLIC
    cfg = {"kind": "compatible", "base_url": "https://ai.rebind.example/v1", "public_only": True}
    assistant.guard(cfg)
    dns["ai.rebind.example"] = "127.0.0.1"            # a second answer (TTL 0) is not asked for
    with pytest.raises(Stop):
        assistant._http("GET", "https://ai.rebind.example/v1/models", {})
    assert dns.connects[0][:2] == (PUBLIC, 443)
