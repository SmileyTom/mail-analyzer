"""Profile pictures of the users.

A user shows one of the pictures that come with the app, an own one, or – with nothing
chosen – the initials on a colour of their own.

An own picture arrives as a file somebody made. The app never keeps or hands on those bytes:
it reads the picture with fixed limits, cuts a square from the middle and writes its own WebP
– 256 × 256, a still one of the same size and a small one for lists. A picture that moves
(GIF, WebP, PNG) keeps moving in the first of the three. Everything else a file can carry
(where it was taken, by which device) is gone.
"""

from __future__ import annotations

import hashlib
import io
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AppUser, UserAvatar

MAX_BYTES = 5_000_000          # of the file that comes in
MAX_PIXELS = 50_000_000        # of a JPEG or HEIC photo; it is read small right away
MAX_PIXELS_OTHER = 12_000_000  # of the other formats, which are unpacked in full before they shrink
MAX_PIXELS_FRAME = 4_000_000   # of one picture of a moving one: each of them is unpacked
MAX_FRAMES = 120
MAX_OUT = 1_000_000            # bytes of the moving picture the app writes
SIZE = 256
THUMB = 96
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
STATIC_DIR = Path(__file__).parent / "web" / "static" / "avatars"

# The pictures that come with the app (web/static/avatars/<key>.svg, drawn by tools/make_avatars.py):
# key, name, moves. A moving one has a still twin, <key>.still.svg.
BUILTIN: tuple[tuple[str, str, bool], ...] = (
    ("brief-brille", "Brief mit Brille", False), ("ampel", "Ampel", True), ("eule", "Postmaster-Eule", False),
    ("taube", "Brieftaube", True), ("fisch", "Fisch am Haken", False), ("schloss", "Schloss", False),
    ("schluessel", "Schlüssel", False), ("siegel", "Wachssiegel", False), ("geist", "Mailer-Daemon", True),
    ("briefkasten", "Briefkasten", False), ("dose", "Blechdose", False),
    ("at", "@-Figur", False), ("roboter", "Roboter", True), ("eingabe", "Eingabezeile", True),
    ("server", "Server", True), ("diskette", "Diskette", False), ("kaefer", "Käfer", False),
    ("rakete", "Rakete", True), ("triebwagen", "Triebwagen", False),
    ("maja", "Maja", False), ("maja-muetze", "Maja mit Mütze", False), ("maja-schlaeft", "Maja schläft", True),
    ("maja-spuernase", "Maja schnuppert", False), ("maja-post", "Maja bringt Post", True),
    ("fachwerkhaus", "Fachwerkhaus", False), ("ente", "Gummiente", False), ("katze", "Katze auf der Tastatur", False),
    ("kaffee", "Kaffeetasse", True), ("pinguin", "Pinguin mit Mütze", False),
)
_BUILTIN = {key: (name, moves) for key, name, moves in BUILTIN}

# Behind the initials: one of these per user, always the same. White letters read on each
# of them (contrast at least 4.5 : 1). The pages take them from app.css (.av-t0 …): the
# content security policy allows no colour written into the page itself.
COLORS = ("#b3261e", "#a8480c", "#7a5c00", "#3f6b12", "#0f6e4f", "#0b6b78", "#1a5fb4", "#4a50c8",
          "#7b3fb8", "#a02c8c", "#b02a5b", "#5b5f6b")


# why a file is not taken; the pages show the text (translated), the address carries the key
ERRORS = {
    "unreadable": "Das ist kein Bild, das die App lesen kann.",
    "large": "Das Bild ist zu groß (höchstens 5 MB).",
    "points": "Das Bild hat zu viele Bildpunkte.",
    "frames": "Das bewegte Bild hat zu viele Einzelbilder (höchstens 120).",
    "heavy": "Das bewegte Bild ist zu aufwendig. Nimm bitte ein kürzeres oder ruhigeres.",
    "unknown": "Dieses Bild gibt es nicht.",
}


class AvatarError(ValueError):
    def __init__(self, code: str):
        super().__init__(ERRORS[code])
        self.code = code


@dataclass(frozen=True)
class Rendered:
    data: bytes
    still: bytes
    thumb: bytes
    animated: bool

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


# ------------------------------------------------------------------ initials
def initials(name: str) -> str:
    """One or two letters for a name: "Anna Berg" → AB, "anna.berg" → AB, "tom" → T."""
    words = [w for w in re.split(r"[\s@._-]+", name or "") if w]
    return ("".join(w[0] for w in words[:2]) or "?").upper()


def tone(user_id: int | None) -> int:
    """Which of COLORS a user's initials stand on."""
    return (user_id or 0) % len(COLORS)


def color(user_id: int | None) -> str:
    return COLORS[tone(user_id)]


# ----------------------------------------------------- drawing an own picture
def reads_heic() -> bool:
    """Whether photos in HEIC are read here (the reader is an optional extra of the installation)."""
    return _heif()


def _heif() -> bool:
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        return True
    except Exception:       # noqa: BLE001 – not installed, or its library does not load: then no HEIC pictures
        return False


def _flat(img):
    """One picture as RGB; what was transparent is white, not black."""
    from PIL import Image
    if img.mode.startswith("I"):                  # 16 bits per point: scaled down, else all of it is white
        img = img.point(lambda v: v / 256).convert("L")
    if img.mode in ("RGBA", "LA", "P", "PA"):
        img = img.convert("RGBA")
        back = Image.new("RGB", img.size, (255, 255, 255))
        back.paste(img, mask=img.split()[-1])
        return back
    return img.convert("RGB")


def _square(img, side: int):
    from PIL import Image, ImageOps
    return ImageOps.fit(img, (side, side), Image.Resampling.LANCZOS, centering=(0.5, 0.4))


def _webp(picture, quality: int = 86) -> bytes:
    out = io.BytesIO()
    picture.save(out, "WEBP", quality=quality, method=4)       # written anew: nothing of the file comes along
    return out.getvalue()


def _moving(frames: list, durations: list[int]) -> bytes:
    """The frames as one moving WebP of at most MAX_OUT bytes."""
    for quality in (80, 60, 40):
        out = io.BytesIO()
        frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=durations, loop=0,
                       quality=quality, method=4, minimize_size=True)
        if out.tell() <= MAX_OUT:
            return out.getvalue()
    raise AvatarError("heavy")


def render(raw: bytes) -> Rendered:
    """The three pictures the app keeps. Raises AvatarError for what is no picture the app
    reads, or too large."""
    from PIL import Image, ImageOps, ImageSequence
    if not raw:
        raise AvatarError("unreadable")
    if len(raw) > MAX_BYTES:
        raise AvatarError("large")
    formats = FORMATS + (("HEIF",) if _heif() else ())
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw), formats=formats)
            count = int(getattr(img, "n_frames", 1) or 1)
            moves = count > 1 and img.format in ("GIF", "WEBP", "PNG")
            pixels = img.width * img.height
            if moves:
                if count > MAX_FRAMES:
                    raise AvatarError("frames")
                if pixels > MAX_PIXELS_FRAME:
                    raise AvatarError("points")
                frames, durations = [], []
                for frame in ImageSequence.Iterator(img):
                    durations.append(min(max(int(frame.info.get("duration") or 100), 20), 10_000))
                    frames.append(_square(_flat(frame.copy()), SIZE))
                first = frames[0]
                data = _moving(frames, durations)
            else:
                if pixels > (MAX_PIXELS if img.format in ("JPEG", "HEIF") else MAX_PIXELS_OTHER):
                    raise AvatarError("points")
                img.draft("RGB", (SIZE * 2, SIZE * 2))        # JPEG: decoded small right away
                first = _square(_flat(ImageOps.exif_transpose(img)), SIZE)
                data = _webp(first)
            still = data if not moves else _webp(first)
            thumb = _webp(first.resize((THUMB, THUMB), Image.Resampling.LANCZOS), 82)
    except AvatarError:
        raise
    except Exception as exc:       # whatever the reader makes of a broken file: it is not a picture for us
        raise AvatarError("unreadable") from exc
    return Rendered(data=data, still=still, thumb=thumb, animated=moves)


# ------------------------------------------------------------- what a user has
def _row(s: Session, user_id: int) -> UserAvatar | None:
    return s.get(UserAvatar, user_id)


def set_builtin(s: Session, user: AppUser, key: str) -> None:
    """One of the pictures that come with the app. An own picture the user had is removed."""
    if key not in _BUILTIN:
        raise AvatarError("unknown")
    _forget(s, user.id)
    user.avatar = "b:" + key


def set_upload(s: Session, user: AppUser, raw: bytes) -> Rendered:
    """An own picture from a file (drawn anew, see render)."""
    made = render(raw)
    row = _row(s, user.id)
    if row is None:
        row = UserAvatar(user_id=user.id)
        s.add(row)
    row.data, row.still, row.thumb, row.animated, row.sha256 = made.data, made.still, made.thumb, made.animated, made.sha256
    user.avatar = "u:" + made.sha256
    return made


def clear(s: Session, user: AppUser) -> None:
    """Back to the initials."""
    _forget(s, user.id)
    user.avatar = None


def _forget(s: Session, user_id: int) -> None:
    row = _row(s, user_id)
    if row is not None:
        s.delete(row)
        s.flush()


def forget_user(s: Session, user_id: int) -> None:
    """The user is removed: SQLite may give the id to the next one, who must not inherit the picture."""
    _forget(s, user_id)


def find(s: Session, sha: str) -> UserAvatar | None:
    """An own picture by its address. Every signed-in user may see every user's picture."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        return None
    return s.scalar(select(UserAvatar).where(UserAvatar.sha256 == sha).limit(1))     # not limited to its owner


# ------------------------------------------------- taking it along (transfer.py)
def dump(s: Session, user: AppUser) -> dict | None:
    """The user's picture for the export file: the key of one that comes with the app, or the
    own picture as the app drew it. Nothing for the initials."""
    kind, _, value = (user.avatar or "").partition(":")
    if kind == "b" and value in _BUILTIN:
        return {"builtin": value}
    row = _row(s, user.id) if kind == "u" else None
    if row is not None:
        import base64
        return {"picture": base64.b64encode(row.data).decode("ascii")}
    return None


def take_over(s: Session, user: AppUser, dumped) -> bool:
    """A picture from an export file – only for a user who has chosen none (an import adds, it
    overwrites nothing). An own picture is drawn anew like any file from outside."""
    if user.avatar or not isinstance(dumped, dict):
        return False
    try:
        if isinstance(dumped.get("builtin"), str):
            set_builtin(s, user, dumped["builtin"])
            return True
        text = dumped.get("picture")
        if isinstance(text, str) and 0 < len(text) <= MAX_BYTES * 4 // 3 + 4:
            import base64
            import binascii
            try:
                raw = base64.b64decode(text, validate=True)
            except (binascii.Error, ValueError):
                return False
            set_upload(s, user, raw)
            return True
    except AvatarError:
        pass
    return False


# ------------------------------------------------------------ how it is shown
def view(user_id: int | None, name: str, avatar: str | None, static_url=None) -> dict:
    """What a page needs to show somebody: the picture's addresses, or the initials.

    ``kind``: builtin | upload | initials. ``src`` may move, ``still`` and ``thumb`` never do
    (lists and the menu use those). ``static_url`` is the app's helper that adds a version to the
    address of a static file.
    """
    out = {"kind": "initials", "name": name or "", "initials": initials(name), "color": color(user_id), "tone": tone(user_id),
           "src": "", "still": "", "thumb": "", "animated": False}
    kind, _, value = (avatar or "").partition(":")
    if kind == "b" and value in _BUILTIN:
        moves = _BUILTIN[value][1]
        url = static_url or (lambda path: "/static/" + path)
        src = url(f"avatars/{value}.svg")
        still = url(f"avatars/{value}.still.svg") if moves else src
        out.update(kind="builtin", src=src, still=still, thumb=still, animated=moves, key=value)
    elif kind == "u" and re.fullmatch(r"[0-9a-f]{64}", value):
        base = "/avatar/u/" + value
        out.update(kind="upload", src=base + "?s=full", still=base + "?s=still", thumb=base + "?s=thumb")
    return out


def view_of(user: AppUser, static_url=None) -> dict:
    return view(user.id, user.label, user.avatar, static_url)


def gallery(static_url=None) -> list[dict]:
    """The pictures that come with the app, for the page where one is chosen."""
    url = static_url or (lambda path: "/static/" + path)
    return [{"key": key, "name": name, "animated": moves, "src": url(f"avatars/{key}.svg"),
             "still": url(f"avatars/{key}.still.svg") if moves else url(f"avatars/{key}.svg")}
            for key, name, moves in BUILTIN]
