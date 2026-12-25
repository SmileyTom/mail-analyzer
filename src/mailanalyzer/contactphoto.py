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
import warnings

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Contact, ContactPhoto

MAX_BYTES = 5_000_000          # of the file that comes in
MAX_PIXELS = 50_000_000        # of a JPEG (a phone photo has 12 to 48 million); it is read small right away
MAX_PIXELS_OTHER = 12_000_000  # of the other formats, which are unpacked in full before they shrink
SIZE = 512
THUMB = 96
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")


class PhotoError(ValueError):
    pass


def render(raw: bytes) -> tuple[bytes, bytes]:
    """(JPEG of at most 512 × 512, JPEG of 96 × 96). Raises PhotoError for what is no
    picture the app reads, or too large."""
    from PIL import Image, ImageOps
    if not raw or len(raw) > MAX_BYTES:
        raise PhotoError("Das Bild ist zu groß (höchstens 5 MB)")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw), formats=FORMATS)
            if img.width * img.height > (MAX_PIXELS if img.format == "JPEG" else MAX_PIXELS_OTHER):
                raise PhotoError("Das Bild hat zu viele Bildpunkte")
            img.draft("RGB", (SIZE * 2, SIZE * 2))        # JPEG: decoded small right away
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
    return jpeg(full, 85), jpeg(small, 80)


def put(s: Session, c: Contact, raw: bytes) -> ContactPhoto:
    """Gives the contact this photo (instead of the one it had)."""
    data, thumb = render(raw)
    row = s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == c.id))
    if row is None:
        row = ContactPhoto(contact_id=c.id, owner_id=c.owner_id)
        s.add(row)
    row.data, row.thumb, row.sha256 = data, thumb, hashlib.sha256(data).hexdigest()
    c.photo_sha = row.sha256
    return row


def remove(s: Session, c: Contact) -> None:
    row = s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == c.id))
    if row is not None:
        s.delete(row)
    c.photo_sha = None


def get(s: Session, c: Contact) -> ContactPhoto | None:
    return s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == c.id)) if c.photo_sha else None


def put_made(s: Session, c: Contact, made: ContactPhoto | None) -> None:
    """Gives the contact a photo the app drew before (of another contact), as it is."""
    if made is None:
        return
    remove(s, c)
    s.flush()
    s.add(ContactPhoto(contact_id=c.id, owner_id=c.owner_id, data=made.data, thumb=made.thumb, sha256=made.sha256))
    c.photo_sha = made.sha256


def dump(contact_id: int, p: ContactPhoto) -> dict:
    """For "undo": a photo as text."""
    import base64
    return {"contact_id": contact_id, "sha256": p.sha256, "data": base64.b64encode(p.data).decode("ascii"),
            "thumb": base64.b64encode(p.thumb).decode("ascii")}


def restore(s: Session, c: Contact, dumped: dict) -> None:
    import base64
    data = base64.b64decode(dumped["data"])
    if hashlib.sha256(data).hexdigest() != dumped["sha256"]:
        return                      # not what the app wrote down: no photo rather than a foreign one
    s.add(ContactPhoto(contact_id=c.id, owner_id=c.owner_id, data=data, thumb=base64.b64decode(dumped["thumb"]),
                       sha256=dumped["sha256"]))
    c.photo_sha = dumped["sha256"]
