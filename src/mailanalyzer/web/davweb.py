"""CardDAV: the address book for phones and tablets.

    /.well-known/carddav                      → /dav/
    /dav/                                     who am I (current-user-principal)
    /dav/principals/<user>/                   where is my address book
    /dav/addressbooks/<user>/                 the home: one address book
    /dav/addressbooks/<user>/kontakte/        the address book
    /dav/addressbooks/<user>/kontakte/<name>  one card

Devices sign in with the user name and a device password (HTTP Basic). The
session of the web pages, its second factor and its cookie play no part here,
and nothing here is reachable with them. The security middleware lets a request
through to this module only while ``reachable`` says so; otherwise these
addresses are like any other the app does not have.
"""

from __future__ import annotations

import asyncio
import base64
import time
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .. import dav, devices, geoip, tenancy
from ..db import session_scope

router = APIRouter()

D, C, CS = "DAV:", "urn:ietf:params:xml:ns:carddav", "http://calendarserver.org/ns/"
for prefix, uri in (("d", D), ("card", C), ("cs", CS)):
    ET.register_namespace(prefix, uri)
MAX_XML = 256_000
METHODS = ["OPTIONS", "PROPFIND", "REPORT", "GET", "HEAD", "PUT", "DELETE", "PROPPATCH", "MKCOL", "MOVE", "COPY",
           "LOCK", "UNLOCK", "POST"]
ALLOW = "OPTIONS, PROPFIND, REPORT, GET, HEAD, PUT, DELETE"
DAV_HEADER = "1, 3, addressbook"
MAX_HREFS = 5_000
MAX_PROPS = 50
MAX_ANSWER = 30_000_000         # bytes of cards in one answer; a device fetches in smaller parts
WRITES = 3_000                  # cards one device may store or delete in ten minutes
WRITES_WINDOW = 600
BODY_METHODS = ("PROPFIND", "REPORT", "PUT", "PROPPATCH")
_writes: dict[int, list[float]] = {}


def _may_write(token_id: int) -> bool:
    now = time.monotonic()
    recent = [x for x in _writes.get(token_id, ()) if now - x < WRITES_WINDOW]
    if len(recent) >= WRITES:
        _writes[token_id] = recent
        return False
    recent.append(now)
    _writes[token_id] = recent
    return True


def _q(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


# ------------------------------------------------------------ is it there at all
def _parts(path: str) -> list[str]:
    return [unquote(p) for p in path.split("/") if p]


def _named_user(path: str) -> str | None:
    parts = _parts(path)
    if len(parts) >= 3 and parts[0] == "dav" and parts[1] in ("principals", "addressbooks"):
        return parts[2].lower()
    return None


def reachable(request: Request, mode: str) -> bool:
    """Do these addresses exist for this request? Asked by the security middleware before
    anything else looks at it; "no" must look exactly like an address the app does not have.
    The same answer for every path: which user names exist is nobody's business here."""
    config = request.app.state.config
    if devices.why_not(config, mode) is not None or request.url.scheme != "https":
        return False
    with request.app.state.factory() as s:
        return devices.anybody(s, devices.CARDDAV)


def is_dav_path(path: str) -> bool:
    return path == "/.well-known/carddav" or path == "/dav" or path.startswith("/dav/")


# -------------------------------------------------------------------- sign-in
def _credentials(request: Request) -> tuple[str, str] | None:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return None
    try:
        user, sep, secret = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8").partition(":")
    except Exception:       # noqa: BLE001 – whatever is wrong with it, it is no sign-in
        return None
    return (user.strip().lower(), secret) if sep and user and secret else None


def _challenge() -> Response:
    return Response("Authentication required", status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="mail-analyzer address book", charset="UTF-8"',
                             "DAV": DAV_HEADER})


WRONG = object()        # credentials that do not fit: answered after a pause, outside the thread pool
FAIL_DELAY = 0.5
_noted: dict[str, float] = {}


def _sign_in(request: Request):
    """(token id, user id, user name), a response that ends the request, or WRONG.

    A device password has about 100 bits, so nothing is locked here: a lock would only keep a
    phone with an old password from asking for the new one, and could be used to lock devices
    out. Wrong tries are slowed down and written to the log (once a minute per address)."""
    from . import app as webapp
    cred = _credentials(request)
    if cred is None:
        return _challenge()
    name, secret = cred
    ip, now = webapp.client_ip(request), time.monotonic()
    with session_scope(request.app.state.factory) as s:
        found = devices.find(s, secret, devices.CARDDAV, name,
                             place=lambda: geoip.lookup(request.app.state.config.data_dir, ip))
        if found is None:
            if now - _noted.get(ip, -1e9) > 60:
                if len(_noted) > 10_000:
                    _noted.clear()
                _noted[ip] = now
                webapp.auth_log.warning("address book for devices: failed sign-in from %s (user %r)", ip, name[:40])
            return WRONG
        row, user, first = found
        if first:          # a device used its password for the first time: the user hears of it
            from .. import notify
            notify.account_event(s, user.id, "token")
            webapp.auth_log.info("address book for devices: first use of %r by user %r from %s", row.name, user.username, ip)
        return row.id, user.id, user.username


# ------------------------------------------------------------------------ XML
def _xml(body: bytes) -> ET.Element | None:
    """The request as XML – without anything a document may bring along from elsewhere.
    UTF-8 only: in another encoding a document type could pass the look at the bytes."""
    if not body.strip():
        return None
    head = body[:200].lower()
    other = body[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in body or (
        b"encoding=" in head and b"utf-8" not in head and b"utf8" not in head)
    if len(body) > MAX_XML or other or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise dav.DavError(400, "XML not accepted")
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        raise dav.DavError(400, "XML not readable") from exc


def _multistatus(responses: list[ET.Element], token: str | None = None) -> Response:
    root = ET.Element(_q(D, "multistatus"))
    root.extend(responses)
    if token is not None:
        ET.SubElement(root, _q(D, "sync-token")).text = token
    data = b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8")
    return Response(data, status_code=207, media_type="application/xml; charset=utf-8", headers={"DAV": DAV_HEADER})


def _response(href: str, found: dict[str, ET.Element | str | None], missing: list[str] = ()) -> ET.Element:
    """One <response>: the properties that exist (200) and the ones asked for that do not (404)."""
    r = ET.Element(_q(D, "response"))
    ET.SubElement(r, _q(D, "href")).text = href
    if found:
        stat = ET.SubElement(r, _q(D, "propstat"))
        prop = ET.SubElement(stat, _q(D, "prop"))
        for tag, value in found.items():
            el = ET.SubElement(prop, tag)
            if isinstance(value, ET.Element):
                el.append(value)
            elif isinstance(value, list):
                el.extend(value)
            elif value is not None:
                el.text = value
        ET.SubElement(stat, _q(D, "status")).text = "HTTP/1.1 200 OK"
    if missing:
        stat = ET.SubElement(r, _q(D, "propstat"))
        prop = ET.SubElement(stat, _q(D, "prop"))
        for tag in missing:
            ET.SubElement(prop, tag)
        ET.SubElement(stat, _q(D, "status")).text = "HTTP/1.1 404 Not Found"
    return r


def _status(href: str, code: str) -> ET.Element:
    r = ET.Element(_q(D, "response"))
    ET.SubElement(r, _q(D, "href")).text = href
    ET.SubElement(r, _q(D, "status")).text = f"HTTP/1.1 {code}"
    return r


def _href(text: str) -> ET.Element:
    el = ET.Element(_q(D, "href"))
    el.text = text
    return el


def _wanted(root: ET.Element | None) -> list[str] | None:
    """The property names a PROPFIND or REPORT asks for; None means "the usual ones"."""
    if root is None:
        return None
    prop = root.find(_q(D, "prop"))
    if prop is None:
        return None
    if len(prop) > MAX_PROPS:        # every name is answered once per card: no long lists
        raise dav.DavError(400, "too many properties")
    if any(len(child.tag) > 200 for child in prop):      # … and no long names (SR8b H8-04)
        raise dav.DavError(400, "property name too long")
    return list(dict.fromkeys(child.tag for child in prop))


def _pick(props: dict, wanted: list[str] | None) -> tuple[dict, list[str]]:
    if wanted is None:
        return props, []
    return {t: props[t] for t in wanted if t in props}, [t for t in wanted if t not in props]


# ---------------------------------------------------------------- the resources
def _paths(user: str, book: str = dav.BOOK) -> dict[str, str]:
    u = quote(user)
    return {"root": "/dav/", "principal": f"/dav/principals/{u}/", "home": f"/dav/addressbooks/{u}/",
            "book": f"/dav/addressbooks/{u}/{book}/"}


def _type(*names: tuple[str, str]) -> list[ET.Element]:
    return [ET.Element(_q(ns, n)) for ns, n in names]


def _privileges(write: bool) -> list[ET.Element]:
    out = []
    for name in ("read", "read-current-user-privilege-set") + (("write", "write-content", "bind", "unbind") if write else ()):
        p = ET.Element(_q(D, "privilege"))
        ET.SubElement(p, _q(D, name))
        out.append(p)
    return out


def _reports() -> list[ET.Element]:
    out = []
    for ns, name in ((C, "addressbook-multiget"), (C, "addressbook-query"), (D, "sync-collection")):
        sup = ET.Element(_q(D, "supported-report"))
        ET.SubElement(ET.SubElement(sup, _q(D, "report")), _q(ns, name))
        out.append(sup)
    return out


def _common(p: dict, user: str) -> dict:
    return {_q(D, "current-user-principal"): _href(p["principal"]), _q(D, "principal-URL"): _href(p["principal"]),
            _q(D, "owner"): _href(p["principal"])}


def _props_root(p: dict, user: str) -> dict:
    return {**_common(p, user), _q(D, "resourcetype"): _type((D, "collection")), _q(D, "displayname"): "mail-analyzer"}


def _props_principal(p: dict, user: str, label: str) -> dict:
    return {**_common(p, user), _q(D, "resourcetype"): _type((D, "principal")), _q(D, "displayname"): label,
            _q(C, "addressbook-home-set"): _href(p["home"]), _q(D, "current-user-privilege-set"): _privileges(False)}


def _props_home(p: dict, user: str) -> dict:
    return {**_common(p, user), _q(D, "resourcetype"): _type((D, "collection")), _q(D, "displayname"): user,
            _q(D, "current-user-privilege-set"): _privileges(False)}


def _props_book(p: dict, user: str, s, label: str, write: bool = True) -> dict:
    token = dav.sync_token(s)
    data = ET.Element(_q(C, "address-data-type"), {"content-type": "text/vcard", "version": "3.0"})
    return {**_common(p, user), _q(D, "resourcetype"): _type((D, "collection"), (C, "addressbook")),
            _q(D, "displayname"): label, _q(CS, "getctag"): token, _q(D, "sync-token"): token,
            _q(D, "supported-report-set"): _reports(), _q(C, "supported-address-data"): data,
            _q(C, "max-resource-size"): str(dav.MAX_CARD), _q(D, "current-user-privilege-set"): _privileges(write)}


def _props_card(tag: str) -> dict:
    return {_q(D, "getetag"): tag, _q(D, "getcontenttype"): "text/vcard; charset=utf-8", _q(D, "resourcetype"): None}


# -------------------------------------------------------------------- methods
def _propfind(s, parts: list[str], user: str, label: str, depth: str, body: bytes, lang: str = "de") -> Response:
    wanted = _wanted(_xml(body))
    book = parts[3] if len(parts) >= 4 and parts[3] in dav.BOOKS else dav.BOOK
    p = _paths(user, book)
    labels = ({dav.BOOK: "Contacts", dav.READ_BOOK: "Contacts (read only)"} if lang == "en"     # SR8b H8-08
              else {dav.BOOK: "Kontakte", dav.READ_BOOK: "Kontakte (nur lesen)"})
    book_label = labels[book]
    out: list[ET.Element] = []

    def add(href: str, props: dict) -> None:
        out.append(_response(href, *_pick(props, wanted)))
    if parts == ["dav"]:
        add(p["root"], _props_root(p, user))
    elif parts[:2] == ["dav", "principals"] and len(parts) == 3:
        add(p["principal"], _props_principal(p, user, label))
    elif parts[:2] == ["dav", "addressbooks"] and len(parts) == 3:
        add(p["home"], _props_home(p, user))
        if depth != "0":
            add(p["book"], _props_book(p, user, s, book_label))
            if dav.has_read_book(s):        # only while somebody shares something for reading
                q = _paths(user, dav.READ_BOOK)
                add(q["book"], _props_book(q, user, s, labels[dav.READ_BOOK], write=False))
    elif parts[:2] == ["dav", "addressbooks"] and len(parts) == 4 and parts[3] in dav.BOOKS:
        if book == dav.READ_BOOK and not dav.has_read_book(s):
            raise dav.DavError(404)
        add(p["book"], _props_book(p, user, s, book_label, write=book == dav.BOOK))
        if depth != "0":
            for name, tag in dav.members(s, book):
                add(p["book"] + quote(name), _props_card(tag))
    elif parts[:2] == ["dav", "addressbooks"] and len(parts) == 5 and parts[3] in dav.BOOKS:
        got = dav.fetch(s, [parts[4]], book)
        if parts[4] not in got:
            raise dav.DavError(404)
        add(p["book"] + quote(parts[4]), _props_card(got[parts[4]][0]))
    else:
        raise dav.DavError(404)
    return _multistatus(out)


def _report(s, parts: list[str], user: str, body: bytes) -> Response:
    if not (parts[:2] == ["dav", "addressbooks"] and len(parts) == 4 and parts[3] in dav.BOOKS):
        raise dav.DavError(404)
    root = _xml(body)
    if root is None:
        raise dav.DavError(400, "a report needs a body")
    book = parts[3]
    p = _paths(user, book)
    wanted = _wanted(root) or [_q(D, "getetag")]
    with_data = _q(C, "address-data") in wanted

    def cards(names: list[str], also_missing: bool) -> list[ET.Element]:
        out = []
        names = list(dict.fromkeys(names))          # each card once, however often it is asked for
        got = dav.fetch(s, [n for n in names if n], book) if with_data else None
        tags = dict(dav.members(s, book)) if got is None else None
        size = 0
        for name in names:
            if not name:
                continue                             # an address outside this book: not ours to answer for
            href = p["book"] + quote(name)
            if got is not None and name in got:
                size += len(got[name][1])
                if size > MAX_ANSWER:
                    raise dav.DavError(507, "too much for one answer")
                props = {**_props_card(got[name][0]), _q(C, "address-data"): got[name][1]}
            elif tags is not None and name in tags:
                props = _props_card(tags[name])
            else:
                if also_missing:
                    out.append(_status(href, "404 Not Found"))
                continue
            out.append(_response(href, *_pick(props, wanted)))
        return out
    if root.tag == _q(C, "addressbook-multiget"):
        names = []
        for el in root.findall(_q(D, "href"))[:MAX_HREFS]:
            path = unquote(urlsplit((el.text or "").strip()).path)
            names.append(path.rsplit("/", 1)[-1] if path.startswith(unquote(p["book"])) and "\x00" not in path else "")
        return _multistatus(cards(names, True))
    if root.tag == _q(C, "addressbook-query"):
        # every card: the devices this is made for filter by themselves, and a list that is
        # too long is harmless where one that is too short would lose contacts
        return _multistatus(cards([n for n, _ in dav.members(s, book)], False))
    if root.tag == _q(D, "sync-collection"):
        token = (root.findtext(_q(D, "sync-token")) or "").strip()
        now = dav.sync_token(s)
        if not token:
            return _multistatus(cards([n for n, _ in dav.members(s, book)], False), now)
        found = dav.changes_since(s, token, book)
        if found is None:
            err = ET.Element(_q(D, "error"))
            ET.SubElement(err, _q(D, "valid-sync-token"))
            return Response(b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(err, encoding="utf-8"),
                            status_code=403, media_type="application/xml; charset=utf-8")
        changed, gone = found
        return _multistatus(cards(changed, False) + [_status(p["book"] + quote(n), "404 Not Found") for n in gone], now)
    raise dav.DavError(403, "report not supported")


def _handle(request: Request, token_id: int, user_id: int, user: str, label: str, body: bytes) -> Response:
    method, parts = request.method, _parts(request.url.path)
    if method in ("PUT", "DELETE") and not _may_write(token_id):
        return Response("Too many changes, try again later", status_code=429, headers={"Retry-After": "600"})
    headers = {"DAV": DAV_HEADER}
    named = _named_user(request.url.path)
    if named is not None and named != user:
        raise dav.DavError(404)                 # another user's address book is not there for this one
    with tenancy.as_user(user_id), session_scope(request.app.state.factory) as s:
        if method == "OPTIONS":
            return Response(status_code=200, headers={**headers, "Allow": ALLOW})
        if method == "PROPFIND":
            from ..settings import effective_ui
            return _propfind(s, parts, user, label, request.headers.get("depth", "0"), body,
                             effective_ui(s, request.app.state.config).language)
        if method == "REPORT":
            return _report(s, parts, user, body)
        book = parts[3] if len(parts) >= 4 else ""
        is_card = parts[:2] == ["dav", "addressbooks"] and len(parts) == 5 and book in dav.BOOKS
        if method in ("GET", "HEAD"):
            if not is_card:
                raise dav.DavError(404 if len(parts) > 5 else 405)
            got = dav.fetch(s, [parts[4]], book)
            if parts[4] not in got:
                raise dav.DavError(404)
            tag, text = got[parts[4]]
            return Response(text.encode("utf-8") if method == "GET" else b"", media_type="text/vcard; charset=utf-8",
                            headers={**headers, "ETag": tag})
        if method in ("PUT", "DELETE") and is_card and book == dav.READ_BOOK:
            raise dav.DavError(403, "read only")        # what somebody shares for reading stays as it is
        if method == "PUT":
            if not is_card:
                raise dav.DavError(403)
            kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if kind not in ("text/vcard", "text/x-vcard", "text/directory", ""):
                raise dav.DavError(415)
            created, tag = dav.put(s, parts[4], body.decode("utf-8", "replace"),
                                   request.headers.get("if-match"), request.headers.get("if-none-match"))
            return Response(status_code=201 if created else 204, headers={**headers, **({"ETag": tag} if tag else {})})
        if method == "DELETE":
            if not is_card:
                raise dav.DavError(403)          # the address book itself is not a device's to delete
            dav.delete(s, parts[4], request.headers.get("if-match"))
            return Response(status_code=204, headers=headers)
        if method == "PROPPATCH":                # name and colour of the address book are the app's
            root = _xml(body)
            tags = [c.tag for el in (root if root is not None else ()) for prop in el.findall(_q(D, "prop")) for c in prop]
            r = ET.Element(_q(D, "response"))
            ET.SubElement(r, _q(D, "href")).text = request.url.path
            stat = ET.SubElement(r, _q(D, "propstat"))
            prop = ET.SubElement(stat, _q(D, "prop"))
            for tag in tags:
                ET.SubElement(prop, tag)
            ET.SubElement(stat, _q(D, "status")).text = "HTTP/1.1 403 Forbidden"
            return _multistatus([r])
    return Response(status_code=405, headers={**headers, "Allow": ALLOW})


async def _serve(request: Request) -> Response:
    if not getattr(request.state, "dav_ok", False):
        # Only the security middleware opens this door (reachable). Whoever comes another way –
        # with a browser session, while it is switched off, without HTTPS – finds no such address.
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if request.url.path == "/.well-known/carddav":
        return Response(status_code=301, headers={"Location": "/dav/"})
    signed = await run_in_threadpool(_sign_in, request)
    if signed is WRONG:
        await asyncio.sleep(FAIL_DELAY)
        return _challenge()
    if isinstance(signed, Response):
        return signed
    token_id, user_id, user = signed
    body = await request.body() if request.method in BODY_METHODS else b""
    if len(body) > dav.MAX_CARD + 1000:
        return Response(status_code=413)
    try:
        return await run_in_threadpool(_handle, request, token_id, user_id, user, user, body)
    except dav.DavError as exc:
        return Response(exc.text, status_code=exc.status, headers={"DAV": DAV_HEADER})
    except IntegrityError:           # two devices stored the same new card at the same moment
        return Response("conflict", status_code=409, headers={"DAV": DAV_HEADER})


@router.api_route("/.well-known/carddav", methods=METHODS, include_in_schema=False)
async def well_known(request: Request):
    return await _serve(request)


@router.api_route("/dav", methods=METHODS, include_in_schema=False)
@router.api_route("/dav/{path:path}", methods=METHODS, include_in_schema=False)
async def dav_any(request: Request, path: str = ""):
    return await _serve(request)
