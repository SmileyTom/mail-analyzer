"""What kind of file lies in Shuttle, and small pictures of the ones that are pictures.

The kind is read from the first bytes of a file, never from its name. Only kinds on the
list below are ever shown in the app; everything else is a download. Pictures are read with
limits on their size and written anew as JPEG, so what the app shows is its own output –
nothing of the file's inner life (scripts in an SVG, odd metadata) comes along.
"""

from __future__ import annotations

import io
import logging
import threading
import warnings

log = logging.getLogger("mailanalyzer.drop")

OTHER = "application/octet-stream"
HEIC = "image/heic"
PDF = "application/pdf"
NATIVE = ("image/jpeg", "image/png", "image/gif", "image/webp")       # the browser shows them itself
VIDEO = ("video/mp4", "video/quicktime", "video/webm")
_HEIF_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1")
_MP4_BRANDS = (b"isom", b"iso2", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash", b"mmp4", b"3gp4",
               b"3gp5", b"MSNV")

MAX_PICTURE = 80 * 1024 * 1024     # a picture larger than this gets no small one (it is read whole)
MAX_PDF = 50 * 1024 * 1024         # a PDF is handed to the viewer whole
MAX_PIXELS = 60_000_000            # JPEG and HEIC of a phone: up to 48 million
MAX_PIXELS_OTHER = 30_000_000
THUMB = 320                        # longest side of the small picture
VIEW = 2048                        # … of the picture shown instead of one the browser cannot read


def sniff(head: bytes) -> str:
    """The media type of a file by its first bytes."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return PDF
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in _HEIF_BRANDS:
            return HEIC
        if brand == b"qt  ":
            return "video/quicktime"
        if brand in _MP4_BRANDS or brand[:3] in (b"mp4", b"iso"):
            return "video/mp4"
        return OTHER
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head[:64]:
        return "video/webm"
    if head.startswith(b"PK\x03\x04"):
        return "application/zip"
    return OTHER


def view_kind(mime: str, size: int, has_view: bool = False) -> str:
    """How the app shows a file: "image", "video", "pdf", or "" (only as a download)."""
    if mime in NATIVE:
        return "image" if size <= MAX_PICTURE else ""
    if mime == HEIC:
        return "image" if has_view else ""
    if mime in VIDEO:
        return "video"
    if mime == PDF:
        return "pdf" if size <= MAX_PDF else ""
    return ""


def wants_picture(mime: str, size: int) -> bool:
    return (mime in NATIVE or mime == HEIC) and 0 < size <= MAX_PICTURE


def _heif() -> bool:
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        return True
    except Exception:       # noqa: BLE001 – not installed, or its library does not load: then no HEIC pictures
        return False


_drawing = threading.BoundedSemaphore(2)    # a picture unpacks to hundreds of MB: two at a time (SR8b G8-04)


def render(raw: bytes, mime: str) -> tuple[bytes | None, bytes | None]:
    """(small JPEG, JPEG to show instead of the file). The second only for a kind the browser
    cannot read. (None, None) for what is no picture the app reads, or too large."""
    with _drawing:
        return _render(raw, mime)


def _render(raw: bytes, mime: str) -> tuple[bytes | None, bytes | None]:
    from PIL import Image, ImageOps
    formats = {"image/jpeg": ("JPEG",), "image/png": ("PNG",), "image/gif": ("GIF",), "image/webp": ("WEBP",),
               HEIC: ("HEIF",)}.get(mime)
    if formats is None or (mime == HEIC and not _heif()):
        return None, None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw), formats=formats)
            if img.width * img.height > (MAX_PIXELS if mime in ("image/jpeg", HEIC) else MAX_PIXELS_OTHER):
                return None, None
            side = VIEW if mime == HEIC else THUMB * 2
            img.draft("RGB", (side, side))                # JPEG: decoded small right away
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
            view = None
            if mime == HEIC:
                img.thumbnail((VIEW, VIEW), Image.Resampling.LANCZOS)
                view = _jpeg(img, 84)
            img.thumbnail((THUMB, THUMB), Image.Resampling.LANCZOS)
            return _jpeg(img, 78), view
    except Exception as exc:       # noqa: BLE001 – whatever the reader makes of a broken file: no picture for us
        log.info("shuttle: no small picture (%s: %s)", type(exc).__name__, str(exc)[:120])
        return None, None


_one_at_a_time = threading.Lock()       # a large photo unpacks to a lot of memory


def to_jpeg(raw: bytes) -> bytes | None:
    """A HEIC photo as a JPEG in its full size, for those whose devices do not read HEIC.
    What the camera wrote down about the photo (date, place) stays, as in the file itself.
    None for what the app cannot read."""
    from PIL import Image, ImageOps
    if not _heif():
        return None
    try:
        with _one_at_a_time, warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(raw), formats=("HEIF",))
            if img.width * img.height > MAX_PIXELS:
                return None
            img = ImageOps.exif_transpose(img)          # upright, and no longer marked as turned
            exif = img.getexif()
            img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, "JPEG", quality=90, optimize=True, exif=exif.tobytes() if len(exif) else b"")
            return out.getvalue()
    except Exception as exc:       # noqa: BLE001
        log.info("shuttle: no JPEG of a photo (%s: %s)", type(exc).__name__, str(exc)[:120])
        return None


def jpeg_name(name: str) -> str:
    stem, dot, _ = name.rpartition(".")
    return (stem if dot and stem else name) + ".jpg"


def _jpeg(picture, quality: int) -> bytes:
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=quality, optimize=True)      # written anew: no metadata of the file comes along
    return out.getvalue()
