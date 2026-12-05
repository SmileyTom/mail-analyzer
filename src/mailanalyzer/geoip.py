"""Country and network of a sign-in address – looked up on this server.

The data are DB-IP's free databases "IP to Country Lite" and "IP to ASN Lite"
(CC BY 4.0, https://db-ip.com). When the admin allows it (Settings →
Security → sign-in protection) the worker downloads them once a month into
``<data>/geoip/``; an admin may also put files there by hand (installations
without internet; MaxMind GeoLite2 files of the same kind work too).

Every look-up stays local – no sign-in address is ever sent anywhere. Only the
monthly download (and, daily, the public list of Tor exit nodes) leaves the
server.

Kinds of network:
  home     own network (private addresses, the Docker gateway)
  tailnet  Tailscale or another private range (100.64.0.0/10)
  isp      an ordinary provider (DSL, cable, mobile)
  hosting  data centre or cloud – where most VPNs and attack tools run
  relay    privacy relays such as iCloud Private Relay (country stays right)
  tor      a Tor exit node
  unknown  no data
"""

from __future__ import annotations

import gzip
import http.client
import ipaddress
import logging
import os
import re
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

DIR = "geoip"
FILES = {"country": "dbip-country-lite.mmdb", "asn": "dbip-asn-lite.mmdb"}
TOR_FILE = "tor-exits.txt"
URL = "https://download.db-ip.com/free/dbip-{kind}-lite-{month}.mmdb.gz"
TOR_URL = "https://check.torproject.org/torbulkexitlist"
# database types (metadata) accepted per kind – DB-IP and the compatible MaxMind files
TYPES = {"country": ("DBIP-Country", "GeoLite2-Country", "GeoIP2-Country"),
         "asn": ("DBIP-ASN", "GeoLite2-ASN", "GeoIP2-ASN")}
MAX_GZ = 48 * 1024 * 1024            # the files are about 5 MB packed
MAX_DB = 192 * 1024 * 1024           # and about 10 MB unpacked
MAX_TOR = 2 * 1024 * 1024
MAX_TOR_ENTRIES = 50_000
MAX_AGE_DAYS = 120                   # a downloaded file older than this is refused
TIMEOUT = 30
RECHECK_SECONDS = 60                 # how often a changed file on disk is noticed
RETRY_AFTER = timedelta(hours=6)     # after a failed download
TOR_EVERY = timedelta(hours=24)
STATUS_KEY = "geoip:status"
REQUEST_KEY = "geoip:request"
SAMPLE_IP = "8.8.8.8"                # every complete database knows this one

# Networks of large clouds and hosters (ASN → name). Sign-ins from there are
# rarely people at home – but often attack tools and commercial VPNs.
HOSTING_ASNS = {
    16509: "Amazon", 14618: "Amazon", 8987: "Amazon", 15169: "Google", 396982: "Google Cloud",
    8075: "Microsoft", 14061: "DigitalOcean", 16276: "OVH", 24940: "Hetzner", 63949: "Akamai Linode",
    20473: "Vultr", 9009: "M247", 51167: "Contabo", 60781: "Leaseweb", 28753: "Leaseweb", 12876: "Scaleway",
    197540: "netcup", 31898: "Oracle Cloud", 45102: "Alibaba Cloud", 212238: "Datacamp", 60068: "CDN77",
    8100: "QuadraNet", 46606: "Unified Layer", 26496: "GoDaddy", 62240: "Clouvider", 8560: "IONOS",
    6724: "Strato",
}
# Privacy relays that keep the user's country (iCloud Private Relay runs on these)
RELAY_ASNS = {36183: "Akamai Private Relay", 13335: "Cloudflare", 54113: "Fastly"}
_HOSTING_WORDS = re.compile(r"\b(hosting|hoster|datacent(er|re)|data cent(er|re)|cloud|vps|colo(cation)?|"
                            r"dedicated|server(s)?)\b", re.I)


class GeoError(RuntimeError):
    pass


class NotPublished(GeoError):
    """The file of that month does not exist (yet)."""


@dataclass(frozen=True)
class Place:
    country: str = ""
    asn: int | None = None
    asn_org: str = ""
    net: str = "unknown"


def directory(data_dir: str | Path) -> Path:
    return Path(data_dir) / DIR


# ------------------------------------------------------------------ looking up
_lock = threading.Lock()
_readers: dict[str, tuple[float, float, object]] = {}      # path → (checked, mtime, reader or None)
_tor: dict[str, tuple[float, float, frozenset]] = {}


def _reader(path: Path):
    key, now = str(path), time.monotonic()
    with _lock:
        hit = _readers.get(key)
        if hit is not None and now - hit[0] < RECHECK_SECONDS:
            return hit[2]
        try:
            mtime = path.stat().st_mtime
        except OSError:
            _readers[key] = (now, 0.0, None)
            return None
        if hit is not None and hit[1] == mtime:
            _readers[key] = (now, mtime, hit[2])
            return hit[2]
        try:
            import maxminddb
            reader = maxminddb.open_database(key)
        except Exception as exc:                     # noqa: BLE001 – a broken file only means "no data"
            log.warning("geo data %s not usable: %s", path.name, exc)
            reader = None
        # the previous reader is not closed: another thread may still use it (mmap stays valid)
        _readers[key] = (now, mtime, reader)
        return reader


def tor_exits(data_dir: str | Path) -> frozenset:
    path = directory(data_dir) / TOR_FILE
    key, now = str(path), time.monotonic()
    with _lock:
        hit = _tor.get(key)
        if hit is not None and now - hit[0] < RECHECK_SECONDS:
            return hit[2]
        try:
            mtime = path.stat().st_mtime
        except OSError:
            _tor[key] = (now, 0.0, frozenset())
            return frozenset()
        if hit is not None and hit[1] == mtime:
            _tor[key] = (now, mtime, hit[2])
            return hit[2]
        try:
            entries = frozenset(_parse_tor(path.read_text(encoding="ascii", errors="ignore")))
        except OSError:
            entries = frozenset()
        _tor[key] = (now, mtime, entries)
        return entries


def _parse_tor(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            out.append(str(ipaddress.ip_address(line)))
        except ValueError:
            continue
        if len(out) >= MAX_TOR_ENTRIES:
            break
    return out


def forget() -> None:
    """Drop cached readers (tests, after installing files by hand)."""
    with _lock:
        _readers.clear()
        _tor.clear()


def net_kind(asn: int | None, org: str, tor: bool = False) -> str:
    if tor:
        return "tor"
    if asn in RELAY_ASNS:
        return "relay"
    if asn in HOSTING_ASNS or (org and _HOSTING_WORDS.search(org)):
        return "hosting"
    return "isp" if asn else "unknown"


def lookup(data_dir: str | Path, ip: str | None) -> Place:
    """Where an address is – only from the local files; never raises."""
    from .loginwatch import ip_kind
    kind = ip_kind(ip)
    if kind == "home":
        return Place(net="home")
    if kind == "private":
        return Place(net="tailnet")
    if kind != "external":
        return Place()
    try:
        addr = ipaddress.ip_address((ip or "").strip())
        if getattr(addr, "ipv4_mapped", None):
            addr = addr.ipv4_mapped
        text = str(addr)
        d = directory(data_dir)
        country, asn, org = "", None, ""
        r = _reader(d / FILES["country"])
        if r is not None:
            rec = r.get(text) or {}
            code = ((rec.get("country") or rec.get("registered_country") or {}).get("iso_code") or "")
            if re.fullmatch(r"[A-Z]{2}", str(code)) and code != "ZZ":
                country = code
        r = _reader(d / FILES["asn"])
        if r is not None:
            rec = r.get(text) or {}
            number = rec.get("autonomous_system_number")
            asn = number if isinstance(number, int) and number > 0 else None
            org = str(rec.get("autonomous_system_organization") or "")[:128]
        return Place(country=country, asn=asn, asn_org=org,
                     net=net_kind(asn, org, text in tor_exits(data_dir)))
    except Exception:                                # noqa: BLE001 – a look-up must never break a sign-in
        log.exception("geo look-up failed")
        return Place()


def installed(data_dir: str | Path) -> dict[str, dict]:
    """kind → {"type", "built", "size"} of the files in place (for the settings page)."""
    out = {}
    for kind, name in FILES.items():
        path = directory(data_dir) / name
        r = _reader(path)
        if r is None:
            continue
        m = r.metadata()
        out[kind] = {"type": m.database_type, "built": datetime.fromtimestamp(m.build_epoch, timezone.utc),
                     "size": path.stat().st_size if path.exists() else 0}
    return out


# ------------------------------------------------------------------ downloading
def _fetch(url: str, dest: Path, limit: int) -> None:
    """GET over HTTPS from a public address into ``dest`` (at most ``limit`` bytes)."""
    from . import netguard
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise GeoError("only https")
    port = u.port or 443
    try:
        ip = netguard.public_ip(u.hostname, port)
    except netguard.PrivateTarget as exc:
        raise GeoError(str(exc)) from exc
    raw = socket.create_connection((ip, port), timeout=TIMEOUT)
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        sock = ctx.wrap_socket(raw, server_hostname=u.hostname)
    except Exception:
        raw.close()
        raise
    conn = http.client.HTTPSConnection(u.hostname, port, timeout=TIMEOUT)
    conn.sock = sock
    try:
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request("GET", path, headers={"User-Agent": "mail-analyzer (geo data)", "Accept": "*/*",
                                           "Accept-Encoding": "identity"})
        r = conn.getresponse()
        if r.status == 404:
            raise NotPublished(url)
        if r.status != 200:
            raise GeoError(f"HTTP {r.status}")
        size = 0
        with open(dest, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise GeoError(f"larger than {limit // (1024 * 1024)} MB")
                f.write(chunk)
    finally:
        conn.close()


def _gunzip(src: Path, dest: Path) -> None:
    size = 0
    try:
        with gzip.open(src, "rb") as g, open(dest, "wb") as f:
            while True:
                chunk = g.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_DB:
                    raise GeoError("unpacked file too large")
                f.write(chunk)
    except (OSError, EOFError) as exc:
        raise GeoError(f"not a gzip file: {exc}") from exc


def validate(kind: str, path: Path, now: datetime | None = None, max_age_days: int | None = MAX_AGE_DAYS) -> dict:
    """Open the file and check its kind, age and one sample record. Returns the metadata."""
    import maxminddb
    now = now or datetime.now(timezone.utc)
    try:
        r = maxminddb.open_database(str(path), maxminddb.MODE_MEMORY)
    except Exception as exc:                          # noqa: BLE001 – any parse error means "not a database"
        raise GeoError(f"not a MaxMind DB file: {exc}") from exc
    try:
        m = r.metadata()
        if not str(m.database_type).startswith(TYPES[kind]):
            raise GeoError(f"wrong kind of database: {m.database_type}")
        built = datetime.fromtimestamp(m.build_epoch, timezone.utc)
        if built > now + timedelta(days=2):
            raise GeoError("built in the future")
        if max_age_days is not None and built < now - timedelta(days=max_age_days):
            raise GeoError(f"too old ({built:%Y-%m-%d})")
        rec = r.get(SAMPLE_IP) or {}
        ok = ((rec.get("country") or {}).get("iso_code") if kind == "country"
              else rec.get("autonomous_system_number"))
        if not ok:
            raise GeoError("sample address not found – incomplete database")
        return {"type": m.database_type, "built": built.isoformat(timespec="seconds")}
    finally:
        r.close()


def _install(kind: str, month: str, d: Path, now: datetime) -> dict:
    gz, part = d / f".{kind}.gz.part", d / f".{kind}.mmdb.part"
    try:
        _fetch(URL.format(kind=kind, month=month), gz, MAX_GZ)
        _gunzip(gz, part)
        meta = validate(kind, part, now)
        os.chmod(part, 0o644)
        os.replace(part, d / FILES[kind])
        return meta
    finally:
        for p in (gz, part):
            try:
                p.unlink()
            except OSError:
                pass


def _previous_month(now: datetime) -> str:
    first = now.replace(day=1)
    return (first - timedelta(days=1)).strftime("%Y-%m")


def _install_tor(d: Path) -> int:
    part = d / ".tor.part"
    try:
        _fetch(TOR_URL, part, MAX_TOR)
        entries = _parse_tor(part.read_text(encoding="ascii", errors="ignore"))
        if not entries:
            raise GeoError("empty Tor list")
        part.write_text("\n".join(entries) + "\n", encoding="ascii")
        os.chmod(part, 0o644)
        os.replace(part, d / TOR_FILE)
        return len(entries)
    finally:
        try:
            part.unlink()
        except OSError:
            pass


def _stamp(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def status(factory) -> dict:
    from .models import Setting
    with factory() as s:
        row = s.get(Setting, STATUS_KEY)
        return dict(row.value or {}) if row is not None else {}


def _save_status(factory, value: dict) -> None:
    from .models import Setting
    with factory() as s:
        row = s.get(Setting, STATUS_KEY)
        if row is None:
            s.add(Setting(key=STATUS_KEY, value=value))
        else:
            row.value = value
            row.updated_at = datetime.now(timezone.utc)
        s.commit()


def _take_request(factory) -> bool:
    from .models import Setting
    with factory() as s:
        row = s.get(Setting, REQUEST_KEY)
        if row is None:
            return False
        s.delete(row)
        s.commit()
        return True


def request_refresh(s) -> None:
    """The admin's "update now" – the worker picks it up within a few minutes."""
    from .models import Setting
    row = s.get(Setting, REQUEST_KEY)
    value = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if row is None:
        s.add(Setting(key=REQUEST_KEY, value=value))
    else:
        row.value = value


def refresh(data_dir: str | Path, factory, now: datetime | None = None, force: bool = False,
            enabled: bool = True) -> bool:
    """Download what is due: the databases once per month, the Tor list daily.
    Returns True when something new was installed."""
    now = now or datetime.now(timezone.utc)
    force = _take_request(factory) or force
    if not enabled and not force:
        return False
    d = directory(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    st = status(factory)
    month = now.strftime("%Y-%m")
    missing = any(not (d / name).exists() for name in FILES.values())
    checked = _stamp(st.get("checked_at"))
    # after a failure, or while this month's files are not out yet: wait a few hours
    waiting = ((st.get("error") or st.get("pending") == month) and checked is not None
               and now - checked < RETRY_AFTER)
    changed = False
    if force or ((st.get("version") != month or missing) and not waiting):
        st["checked_at"] = now.isoformat(timespec="seconds")
        try:
            version = month
            for kind in FILES:
                try:
                    st[kind] = _install(kind, month, d, now)
                except NotPublished:
                    if not missing and not force:
                        raise                               # keep last month's files, try again later
                    version = _previous_month(now)          # the 1st of a month: last month's files
                    st[kind] = _install(kind, version, d, now)
            st.update(version=version, updated_at=now.isoformat(timespec="seconds"), error="", pending="")
            changed = True
            log.info("geo data %s installed", version)
        except NotPublished:
            st.update(error="", pending=month)              # not out yet – not a failure
        except Exception as exc:                            # noqa: BLE001 – shown on the settings page
            st["error"] = str(exc)[:200] or type(exc).__name__
            log.warning("geo data download failed: %s", st["error"])
        forget()
    tor = st.get("tor") if isinstance(st.get("tor"), dict) else {}
    tor_at = _stamp(tor.get("checked_at"))
    if force or tor_at is None or now - tor_at >= (RETRY_AFTER if tor.get("error") else TOR_EVERY):
        tor["checked_at"] = now.isoformat(timespec="seconds")
        try:
            tor.update(count=_install_tor(d), updated_at=now.isoformat(timespec="seconds"), error="")
            changed = True
        except Exception as exc:                            # noqa: BLE001
            tor["error"] = str(exc)[:200] or type(exc).__name__
            log.warning("Tor exit list download failed: %s", tor["error"])
        st["tor"] = tor
        forget()
    _save_status(factory, st)
    return changed


def remove(data_dir: str | Path) -> None:
    """Switching the geo data off deletes the files (nothing is looked up any more)."""
    d = directory(data_dir)
    for name in (*FILES.values(), TOR_FILE):
        try:
            (d / name).unlink()
        except OSError:
            pass
    forget()
