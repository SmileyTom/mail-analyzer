"""Photos of contacts: what comes in is drawn anew, small.

A photo arrives from a file somebody else made (an import, a phone). The app
never keeps or hands on those bytes: it reads the picture with fixed limits and
writes its own JPEG – at most 512 × 512 for the contact page and for devices, and
96 × 96 for lists. That also drops everything a picture can carry besides the
picture (where it was taken, by which device).
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import warnings

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from .models import Contact, ContactPhoto

log = logging.getLogger(__name__)

MAX_BYTES = 5_000_000          # of the file that comes in
MAX_PIXELS = 50_000_000        # of a JPEG (a phone photo has 12 to 48 million); it is read small right away
MAX_PIXELS_OTHER = 12_000_000  # of the other formats, which are unpacked in full before they shrink
SIZE = 512
LARGE = 1024                   # for the card of a contact, where what came in is larger than SIZE
THUMB = 96
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")


class PhotoError(ValueError):
    pass


def plausible(raw: bytes) -> bool:
    """Cheap look at the head of the file: is this a picture `render` would take? (It may
    still fail on a file that breaks further down.)"""
    from PIL import Image
    if not raw or len(raw) > MAX_BYTES:
        return False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=FORMATS) as img:
                return img.width * img.height <= (MAX_PIXELS if img.format == "JPEG" else MAX_PIXELS_OTHER)
    except Exception:
        return False


def render(raw: bytes) -> tuple[bytes, bytes, bytes | None]:
    """(JPEG of at most 512 × 512, JPEG of 96 × 96, JPEG of at most 1024 × 1024 or None where
    the picture is no larger than 512). Raises PhotoError for what is no picture the app reads,
    or too large."""
    from PIL import Image, ImageOps
    if not raw or len(raw) > MAX_BYTES:
        raise PhotoError("Das Bild ist zu groß (höchstens 5 MB)")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw), formats=FORMATS)
            if img.width * img.height > (MAX_PIXELS if img.format == "JPEG" else MAX_PIXELS_OTHER):
                raise PhotoError("Das Bild hat zu viele Bildpunkte")
            img.draft("RGB", (LARGE * 2, LARGE * 2))        # JPEG: decoded small right away
            img = ImageOps.exif_transpose(img)
            if img.mode.startswith("I"):                  # 16 bits per point: scaled down, else all of it is white
                img = img.point(lambda v: v / 256).convert("L")
            if img.mode in ("RGBA", "LA", "P"):           # transparency on white, not on black
                img = img.convert("RGBA")
                back = Image.new("RGB", img.size, (255, 255, 255))
                back.paste(img, mask=img.split()[-1])
                img = back
            else:
                img = img.convert("RGB")
            large = None
            if max(img.size) > SIZE:
                large = img.copy()
                large.thumbnail((LARGE, LARGE), Image.Resampling.LANCZOS)
            full = img.copy()
            full.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
            small = ImageOps.fit(img, (THUMB, THUMB), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    except PhotoError:
        raise
    except Exception as exc:       # whatever the reader makes of a broken file: it is not a picture for us
        raise PhotoError("Das ist kein Bild, das die App lesen kann (JPEG, PNG, WebP oder GIF)") from exc

    def jpeg(picture, quality: int) -> bytes:
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue()
    return jpeg(full, 85), jpeg(small, 80), jpeg(large, 82) if large is not None else None


def put(s: Session, c: Contact, raw: bytes) -> ContactPhoto:
    """Gives the contact this photo (instead of the one it had). The very picture the contact
    has – a device sends back what it got – changes nothing: it is not drawn once more, and the
    larger picture stays."""
    row = s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == c.id))
    if row is not None and c.photo_sha == row.sha256 == hashlib.sha256(raw).hexdigest():
        return row
    data, thumb, large = render(raw)
    if row is None:
        row = ContactPhoto(contact_id=c.id, owner_id=c.owner_id)
        s.add(row)
    row.data, row.thumb, row.large, row.sha256 = data, thumb, large, hashlib.sha256(data).hexdigest()
    c.photo_sha = row.sha256
    return row


MAX_LOGO = 64_000        # characters of a logo that is drawn (the logos of mail are far smaller)


def put_logo(s: Session, c: Contact, svg: str | bytes) -> ContactPhoto | None:
    """The logo of a sender as the photo of a contact – drawn once, a picture like any other
    from then on. ``svg`` is a logo the app cleaned already (bimilogo.clean_svg): nothing else
    is given to the renderer, which reads no file and no address. Returns None, and leaves the
    contact without photo, where the logo cannot be drawn as the mail shows it: with lettering
    (no fonts are drawn here – the picture would lack it), too large, or next to empty.
    Whatever goes wrong stays here: the contact matters, the picture is an extra."""
    try:
        import resvg_py
        from PIL import Image
        text = svg.decode("utf-8") if isinstance(svg, bytes) else svg
        if len(text) > MAX_LOGO or re.search(r"<(?:\w+:)?text[\s>]", text):
            return None
        png = bytes(resvg_py.svg_to_bytes(svg_string=text, width=LARGE, height=LARGE, background="#ffffff",
                                          skip_system_fonts=True))
        with Image.open(io.BytesIO(png)) as picture:
            spans = [high - low for low, high in picture.convert("RGB").getextrema()]
        if max(spans) < 16:              # one colour all over: nothing to see
            return None
        with s.begin_nested():           # a photo the database refuses takes only itself back
            row = put(s, c, png)
            s.flush()
        return row
    except Exception:                    # noqa: BLE001
        log.info("logo of contact %s could not be drawn", c.id, exc_info=True)
        return None


def remove(s: Session, c: Contact) -> None:
    row = s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == c.id))
    if row is not None:
        s.delete(row)
    c.photo_sha = None


def get(s: Session, c: Contact) -> ContactPhoto | None:
    """The photo of the contact, with the larger picture: who hands the row on (to the copy of a
    shared contact, which is written as another user) must not have it fetched later – there the
    row cannot be seen any more."""
    if not c.photo_sha:
        return None
    return s.scalar(select(ContactPhoto).options(undefer(ContactPhoto.large)).where(ContactPhoto.contact_id == c.id))


def put_made(s: Session, c: Contact, made: ContactPhoto | None) -> None:
    """Gives the contact a photo the app drew before (of another contact), as it is."""
    if made is None:
        return
    data, thumb, large, sha = made.data, made.thumb, made.large, made.sha256      # read before anything is written
    remove(s, c)
    s.flush()
    s.add(ContactPhoto(contact_id=c.id, owner_id=c.owner_id, data=data, thumb=thumb, large=large, sha256=sha))
    c.photo_sha = sha


def dump(contact_id: int, p: ContactPhoto) -> dict:
    """For "undo": a photo as text."""
    import base64
    out = {"contact_id": contact_id, "sha256": p.sha256, "data": base64.b64encode(p.data).decode("ascii"),
           "thumb": base64.b64encode(p.thumb).decode("ascii")}
    if p.large:
        out["large"] = base64.b64encode(p.large).decode("ascii")
    return out


def restore(s: Session, c: Contact, dumped: dict) -> None:
    import base64
    data = base64.b64decode(dumped["data"])
    if hashlib.sha256(data).hexdigest() != dumped["sha256"]:
        return                      # not what the app wrote down: no photo rather than a foreign one
    large = base64.b64decode(dumped["large"]) if dumped.get("large") else None
    s.add(ContactPhoto(contact_id=c.id, owner_id=c.owner_id, data=data, thumb=base64.b64decode(dumped["thumb"]),
                       large=large, sha256=dumped["sha256"]))
    c.photo_sha = dumped["sha256"]


# ------------------------------------------------------- the picture next to a mail
class Face:
    """The picture of a contact as it stands next to a mail. ``to``: the mail is the user's
    own and the picture is the one of whom it went to."""

    __slots__ = ("contact_id", "sha", "name", "to")

    def __init__(self, contact_id: int, sha: str, name: str, to: bool = False):
        self.contact_id, self.sha, self.name, self.to = contact_id, sha, name, to


def _one_recipient(m) -> str | None:
    """The address a mail of one's own went to, if it went to exactly one."""
    from email.utils import getaddresses

    from .contacts import norm_address
    found = [a for _, a in getaddresses([m.to_addrs or ""]) if a]
    return norm_address(found[0]) if len(found) == 1 else None


def by_address(s: Session, addresses) -> dict[str, str]:
    """{address: the sha of the picture} for those of the addresses that are a contact's who
    has one (where two contacts share an address: the older one's)."""
    from .models import ContactAddress
    wanted = {a for a in addresses if a}
    out: dict[str, str] = {}
    if wanted:
        for a, sha in s.execute(select(ContactAddress.address, Contact.photo_sha)
                                .join(Contact, Contact.id == ContactAddress.contact_id)
                                .where(ContactAddress.address.in_(wanted), Contact.photo_sha.is_not(None))
                                .order_by(Contact.id)):
            out.setdefault(a, sha)
    return out


def _old_and_not_red(m, strict: bool, lookalike: bool, known) -> bool:
    """Mail the app could check only days after it came (what was there before the app): who
    sent it can no longer be confirmed, and the light says so. The picture stands there too
    unless the mail is red. A forged mail that comes in now gains nothing: it is checked at
    once, and when it came is what the provider wrote down, never its Date: line."""
    from .verdict import checked_late, level_for_list
    return (m.source != "upload" and checked_late(m) and m.contact_check in (None, "ok")
            and level_for_list(m, strict, lookalike, known) != "red")


def faces_for(s: Session, messages, strict: bool = True, red: set[int] | None = None, known=None,
              sent: bool = True) -> dict[int, Face]:
    """{message id: Face} for the mails that may show the picture of a contact.

    A sender's address is easy to write into a mail, and a face one knows next to it says
    "this is from them". So the picture stands only where a brand logo would (bimilogo.eligible):
    the sender is confirmed, the check ran in time, the mail is green and the contact's
    mail came as it usually does – and on older mail that was checked late and is not red
    (_old_and_not_red). Only the very address of a contact counts, never its domain.
    ``sent``: also for a mail of one's own to exactly one address – the user wrote it, nothing
    is to be checked. ``red``, ``known``: as for bimilogo.logos_for.
    """
    from .bimilogo import eligible
    from .contacts import norm_address
    from .models import ContactAddress
    messages = [m for m in messages if m is not None]
    addr = {}
    for m in messages:
        own = getattr(m, "own_sent", False)
        a = (_one_recipient(m) if sent else None) if own else norm_address(m.from_addr)
        if a:
            addr[m.id] = (a, own)
    if not addr:
        return {}
    rows = {}
    for a, cid, sha, name in s.execute(
            select(ContactAddress.address, Contact.id, Contact.photo_sha, Contact.name)
            .join(Contact, Contact.id == ContactAddress.contact_id)
            .where(ContactAddress.address.in_({a for a, _ in addr.values()}), Contact.photo_sha.is_not(None))
            .order_by(Contact.id)):
        rows.setdefault(a, (cid, sha, name))
    received = [m for m in messages if m.id in addr and not addr[m.id][1] and addr[m.id][0] in rows]
    if received and (red is None or known is None):
        from .verdict import known_orgs, lookalike_ids
        red = lookalike_ids(s, received) if red is None else red
        known = known_orgs(s) if known is None else known
    out = {}
    for m in messages:
        a, own = addr.get(m.id, (None, False))
        if a not in rows or not (own or eligible(m, strict, m.id in red, known)
                                 or _old_and_not_red(m, strict, m.id in red, known)):
            continue
        out[m.id] = Face(*rows[a], to=own)
    return out
