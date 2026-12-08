"""The motion-graphics video for the README, made from the fictional demo data.

    pip install playwright pillow && python -m playwright install chromium   # and ffmpeg
    python tools/promo_video.py                      # docs/video/promo.webp (short, silent, loops)
    python tools/promo_video.py --full en de         # also build/promo/promo-en.mp4 and promo-de.mp4
    python tools/promo_video.py --full en --audio my-audio/   # ... with voice and music

Works like tools/screenshots.py: builds a throw-away demo instance (fictional
senders on .example domains), takes the pictures the scenes need – in English
and German, own addresses blurred – and then renders tools/promo/promo.html
frame by frame: the page is one long animation that is set to an exact point
in time before every picture, so the result is the same on every run. ffmpeg
turns the frames into an animated WebP (short cut, for the README) and MP4
files (full cut, to be uploaded to GitHub by hand – a README only plays videos
that were uploaded through the web page).

The MP4 files stay below 10 MB (--max-mb), the size GitHub takes from free accounts;
--hq adds promo-<lang>-hq.mp4 without that limit, for video platforms.

Voice and music are not part of the repository. With --audio DIR the full cut
gets them: DIR/<lang>/01.mp3 … 11.mp3 (one clip per scene, the texts are in
tools/promo/voiceover.md) and DIR/music.mp3. Each scene then lasts at least as
long as its clip.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMO = ROOT / "tools" / "promo"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

W, H, FPS = 1920, 1080, 30
PHISH, ANNA, STADTWERKE, ENCRYPTED = 901, 903, 906, 911
# the app's look in the video, and the themes the "themes" scene switches through
BASE_THEME = ("dark", "rainbow")
THEMES = [("light", "standard"), ("dark", "graphite"), ("dark", "blue"), ("light", "green"), ("dark", "violet")]
QUESTION = {"en": "Which messages last month pretended to be a company I know?",
            "de": "Welche Mails haben sich letzten Monat als eine Firma ausgegeben, die ich kenne?"}
ANSWER_DE = ("Zwei Mails haben sich zuletzt als Firmen ausgegeben, die du kennst:\n\n"
             "#{a} nennt sich MusterPay, kommt aber von musterpay-konto-hilfe.example – der Link zeigt "
             "www.musterpay.example.com und öffnet etwas anderes.\n\n"
             "#{b} ahmt deinen Paketdienst nach (blitzpaket-zustellung.example statt "
             "blitzpaket.example) und verlangt eine kleine Gebühr.\n\n"
             "Keine der beiden ist bestätigt (keine DKIM-Signatur, kein DMARC), beide stehen auf Rot. "
             "Klick die Links nicht an – lösche die Mails oder melde sie als Spam.")


# ------------------------------------------------------------- pictures of the app
def capture(base: str, token: str, url: str, config, lang: str, out: Path) -> None:
    """The app's views for one language, plus boxes.json: where the parts a scene
    zooms to are in each picture (in CSS pixels of the picture)."""
    import screenshots as sh
    from mailanalyzer import auth
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    boxes: dict[str, dict] = {}
    sh.ANSWER = sh.ANSWER if lang == "en" else ANSWER_DE          # the AI stand-in answers in the language

    def ui(**values):
        sh.set_ui(url, config, **{"language": lang, "pale": False, **values})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        locale = "en-US" if lang == "en" else "de-DE"
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, bypass_csp=True,
                                  locale=locale, timezone_id="Europe/Berlin")
        ctx.add_cookies([{"name": auth.COOKIE, "value": token, "url": base}])
        ctx.set_default_timeout(20_000)
        page = ctx.new_page()

        def go(path: str, wait: int = 600):
            page.goto(base + path, wait_until="load")
            page.wait_for_timeout(wait)
            if "/login" in page.url:
                raise SystemExit(f"signed out at {path}")

        def shoot(name: str, marks: dict[str, str] | None = None, pg=None):
            pg = pg or page
            pg.add_style_tag(content=sh.BLUR_CSS)
            pg.evaluate(sh.MARK_JS, sh.PRIVATE_TEXT)
            pg.wait_for_timeout(300)
            found = {}
            for key, selector in (marks or {}).items():
                frame, _, sel = selector.rpartition(">>>")           # "iframe.x >>> a" looks inside a frame
                loc = pg.frame_locator(frame.strip()).locator(sel.strip()) if frame else pg.locator(sel)
                rects = [b for b in (loc.nth(i).bounding_box() for i in range(loc.count())) if b]
                rects = [[round(b[k], 1) for k in ("x", "y", "width", "height")] for b in rects]
                if rects:
                    found[key] = rects if key.endswith("s") else rects[0]     # "rows": all of them
            size = pg.viewport_size
            boxes[name] = {"w": size["width"], "h": size["height"], **found}
            pg.screenshot(path=str(out / f"{name}.png"))
            print("  ", lang, name, flush=True)

        theme, palette = BASE_THEME
        ui(theme=theme, palette=palette, view="simple")
        go(f"/mail?view=inbox&msg={PHISH}")
        shoot("simple", {"verdict": "section.verdict", "sender": ".real-sender", "list": "section.list",
                         "link": "iframe.body-frame >>> a"})
        for i, (theme_i, palette_i) in enumerate(THEMES):
            ui(theme=theme_i, palette=palette_i, view="simple")
            go(f"/mail?view=inbox&msg={PHISH}")
            shoot(f"theme{i}")
        ui(theme=theme, palette=palette, view="simple")
        go(f"/mail?view=inbox&msg={ENCRYPTED}")
        shoot("encrypted", {"notice": ".decrypted", "row": "section.list .active, section.list .selected"})
        go("/assistant")
        page.fill("textarea[name=question]", QUESTION[lang])
        with page.expect_navigation():
            page.click("form.ask-form button[type=submit]")
        page.wait_for_timeout(600)
        shoot("assistant", {"answer": "section.answer", "form": "form.ask-form"})
        go("/stats", 1200)
        shoot("stats")
        go("/settings/users")
        shoot("users")
        ui(theme=theme, palette=palette, view="expert")
        page.set_viewport_size({"width": 1280, "height": 900})
        go(f"/mail?view=inbox&msg={STADTWERKE}&tab=auth")
        shoot("auth", {"table": "table.compare", "rows": "table.compare tr"})
        page.set_viewport_size({"width": 1280, "height": 800})
        ui(theme=theme, palette=palette, view="simple")
        phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True,
                                    has_touch=True, bypass_csp=True, locale=locale, timezone_id="Europe/Berlin")
        phone.add_cookies([{"name": auth.COOKIE, "value": token, "url": base}])
        ppage = phone.new_page()
        ppage.goto(base + f"/mail?view=inbox&msg={PHISH}", wait_until="load")
        ppage.wait_for_timeout(600)
        shoot("phone", pg=ppage)
        browser.close()
    (out / "boxes.json").write_text(json.dumps(boxes, indent=1))


def demo_pictures(langs: list[str], assets: Path) -> None:
    """Start the demo instance (as tools/screenshots.py does) and take the pictures."""
    import screenshots as sh
    from mailanalyzer.config import load_config

    tmp = Path(tempfile.mkdtemp(prefix="ma-promo-"))
    data, url = tmp / "data", f"sqlite:///{tmp}/demo.db"
    subprocess.run([sys.executable, str(ROOT / "tools/demo_data.py"), url, str(data)], check=True, cwd=ROOT)
    ai_port, app_port = sh.free_port(), sh.free_port()
    server = ThreadingHTTPServer(("127.0.0.1", ai_port), sh.FakeAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp / "config.yaml").write_text(sh.CONFIG.format(data=data))
    env = {**os.environ, "DATABASE_URL": url, "MA_CONFIG": str(tmp / "config.yaml"), "MA_DATA_DIR": str(data),
           "DEMO_PASSWORD": "x", "MA_SETUP": "off", "MA_LOG_LEVEL": "info", "MA_ALLOW_PRIVATE_HOSTS": "1"}
    os.environ.update({k: env[k] for k in ("DATABASE_URL", "MA_DATA_DIR")})
    config = load_config(tmp / "config.yaml")
    token = sh.prepare(url, ai_port)
    app = subprocess.Popen([sys.executable, str(ROOT / "tools/demo_brands.py"), "serve", "--role", "web", "--host",
                            "127.0.0.1", "--port", str(app_port)], env=env, cwd=ROOT,
                           stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{app_port}"
        sh.wait_for(base)
        for lang in langs:
            capture(base, token, url, config, lang, assets / lang)
    finally:
        app.terminate()
        app.wait(timeout=10)
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------- frames
class Film:
    """tools/promo/promo.html in a browser, set to any point in time."""

    def __init__(self, browser, assets: Path, lang: str, cut: str, holds: dict[str, float] | None = None,
                 calm: bool = False):
        self.page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        setup = {"lang": lang, "cut": cut, "assets": assets.as_uri(), "holds": holds or {}, "calm": calm,
                 "boxes": json.loads((assets / lang / "boxes.json").read_text())}
        self.page.add_init_script(f"window.PROMO = {json.dumps(setup)};")
        errors: list[str] = []
        self.page.on("pageerror", lambda e: errors.append(str(e)))
        self.page.goto((PROMO / "promo.html").as_uri())
        if errors:
            raise SystemExit("promo.js: " + "; ".join(errors))
        self.page.evaluate("promo.ready()")
        self.total: float = self.page.evaluate("promo.total")
        self.scenes: list[dict] = self.page.evaluate("promo.scenes")

    def frame(self, seconds: float, kind: str = "jpeg") -> bytes:
        self.page.evaluate("t => promo.seek(t)", seconds)
        return self.page.screenshot(type=kind, quality=96) if kind == "jpeg" else self.page.screenshot(type=kind)

    def close(self) -> None:
        self.page.close()


def render(film: Film, ffmpeg_args: list[str], fps: int = FPS) -> None:
    """Every frame of the film, piped into ffmpeg."""
    count = round(film.total * fps)
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-"]
    proc = subprocess.Popen(cmd + ffmpeg_args, stdin=subprocess.PIPE)
    for i in range(count):
        proc.stdin.write(film.frame(i / fps))
        if i % (fps * 5) == 0:
            print(f"   {i / fps:5.1f} / {film.total:.1f} s", flush=True)
    proc.stdin.close()
    if proc.wait():
        raise SystemExit("ffmpeg failed")


# ------------------------------------------------------------- sound
VOICE_DELAY = 0.45       # seconds into a scene before its clip starts
VOICE_TAIL = 0.6         # seconds a scene goes on after its clip has ended
MUSIC_LEVEL = 0.35       # how loud the music is, before it steps back for the voice


def seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def clips(audio: Path, lang: str, scenes: list[dict]) -> dict[str, Path]:
    """The voice clip of each scene: <audio>/<lang>/01.mp3 for the first scene, and so on."""
    found = {}
    for number, scene in enumerate(scenes, 1):
        for path in sorted((audio / lang).glob(f"{number:02d}.*")):
            found[scene["id"]] = path
    return found


def sound(audio: Path, lang: str, scenes: list[dict], total: float) -> tuple[list[str], str]:
    """ffmpeg inputs and filter for the sound track [a]: the voice clips at the start of their
    scenes, music below them that steps back while someone speaks. Input 0 is the film."""
    voice = clips(audio, lang, scenes)
    music = next(iter(sorted(audio.glob("music.*"))), None)
    inputs, parts, labels = [], [], []
    for scene in scenes:
        if scene["id"] not in voice:
            continue
        inputs += ["-i", str(voice[scene["id"]])]
        ms = round((scene["start"] + VOICE_DELAY) * 1000)
        parts.append(f"[{len(labels) + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}:all=1[v{len(labels)}]")
        labels.append(f"[v{len(labels)}]")
    if labels:
        parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total}[voice]")
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        tune = (f"[{len(labels) + 1}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total},volume={MUSIC_LEVEL},"
                f"afade=t=in:d=1.2,afade=t=out:st={total - 2.5}:d=2.5")
        if labels:
            parts += ["[voice]asplit[say][key]", tune + "[tune]",
                      "[tune][key]sidechaincompress=threshold=0.02:ratio=9:attack=25:release=600[low]",
                      "[say][low]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]"]
        else:
            parts.append(tune + "[a]")
    elif labels:
        parts.append("[voice]alimiter=limit=0.95[a]")
    else:
        raise SystemExit(f"no sound found in {audio}")
    return inputs, ";".join(parts)


def encode(master: Path, dest: Path, total: float, max_mb: float | None,
           track: tuple[list[str], str] | None) -> None:
    """An MP4 from the master: H.264 in two passes, so that the file stays below max_mb (what is
    uploaded to GitHub) – or, without a limit, in high quality (for video platforms)."""
    audio_kbit = (160 if max_mb else 256) if track else 0
    video = ["-c:v", "libx264", "-preset", "slow", "-pix_fmt", "yuv420p"]
    quiet = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(master)]
    passes = [[]]
    if max_mb:
        video += ["-b:v", f"{int(max_mb * 8000 / total - audio_kbit - 12)}k", "-passlogfile", str(dest.with_suffix(".pass"))]
        subprocess.run(quiet + video + ["-pass", "1", "-an", "-f", "null", os.devnull], check=True)
        passes = [["-pass", "2"]]
    else:
        video += ["-crf", "16"]
    cmd = quiet + (track[0] if track else []) + video + passes[0]
    if track:
        cmd += ["-filter_complex", track[1], "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", f"{audio_kbit}k",
                "-t", f"{total}"]
    subprocess.run(cmd + ["-movflags", "+faststart", str(dest)], check=True)
    for leftover in dest.parent.glob(dest.with_suffix(".pass").name + "*"):
        leftover.unlink()


# ------------------------------------------------------------- the files
def short_cut(browser, assets: Path, dest: Path, fps: int = 15) -> None:
    """The short, silent cut as an animated WebP that loops – what the README shows.
    A full picture every second or so (kmax) keeps the dark gradients from turning blocky."""
    import io

    from PIL import Image
    film = Film(browser, assets, "en", "short", calm=True)
    print(f"short cut, {film.total:.1f} s -> {dest}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)

    def pictures(first: int):
        for i in range(first, round(film.total * fps)):
            with Image.open(io.BytesIO(film.frame(i / fps, "png"))) as im:
                yield im.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)

    next(pictures(0)).save(dest, save_all=True, append_images=pictures(1), duration=round(1000 / fps), loop=0,
                           quality=70, method=4, kmin=9, kmax=18)
    film.close()


def full_cut(browser, assets: Path, lang: str, audio: Path | None, dest: Path, max_mb: float, hq: bool) -> None:
    """The full cut as MP4 – with voice and music if there are any; with hq also as <name>-hq.mp4."""
    film = Film(browser, assets, lang, "full")
    voice = clips(audio, lang, film.scenes) if audio else {}
    if voice:                                   # every scene lasts at least as long as its clip
        holds = {s["id"]: max(0.0, round(VOICE_DELAY + seconds(voice[s["id"]]) + VOICE_TAIL - s["dur"], 2))
                 for s in film.scenes if s["id"] in voice}
        film.close()
        film = Film(browser, assets, lang, "full", holds)
    print(f"full cut ({lang}), {film.total:.1f} s -> {dest}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    master = dest.with_suffix(".master.mp4")
    render(film, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-r", str(FPS), str(master)])
    track = sound(audio, lang, film.scenes, film.total) if audio else None
    encode(master, dest, film.total, max_mb, track)
    if hq:
        encode(master, dest.with_name(dest.stem + "-hq.mp4"), film.total, None, track)
    master.unlink()
    film.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--full", nargs="*", metavar="LANG", choices=["en", "de"], default=[],
                    help="also make the full cut as MP4 in these languages (en, de)")
    ap.add_argument("--audio", type=Path, help="folder with <lang>/01.mp3 … and music.mp3 for the full cut")
    ap.add_argument("--max-mb", type=float, default=9.5, metavar="MB",
                    help="size limit of each MP4 (GitHub takes videos of up to 10 MB on free accounts)")
    ap.add_argument("--hq", action="store_true", help="also write promo-<lang>-hq.mp4 in high quality, without size limit")
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "promo", help="where the MP4 files go")
    ap.add_argument("--webp", type=Path, default=ROOT / "docs" / "video" / "promo.webp", help="the short cut")
    ap.add_argument("--no-short", action="store_true", help="leave the short cut as it is")
    ap.add_argument("--pictures", type=Path, help="keep the app's pictures in this folder and use them again")
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright

    langs = sorted({"en", *args.full} if not args.no_short else set(args.full))
    assets = args.pictures or Path(tempfile.mkdtemp(prefix="ma-promo-pictures-"))
    missing = [lang for lang in langs if not (assets / lang / "boxes.json").exists()]
    if missing:
        demo_pictures(missing, assets)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            if not args.no_short:
                short_cut(browser, assets, args.webp)
            for lang in args.full:
                full_cut(browser, assets, lang, args.audio, args.out / f"promo-{lang}.mp4", args.max_mb, args.hq)
            browser.close()
    finally:
        if not args.pictures:
            shutil.rmtree(assets, ignore_errors=True)


if __name__ == "__main__":
    main()
