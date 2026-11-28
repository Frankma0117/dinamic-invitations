"""Event video: builds the spec from the invitation + album and talks to the side render service (video/).

Jobs of each event live in data/videos/<event_id>/jobs.json (the service keeps its own state in memory);
the finished files (9x16.mp4, 16x9.mp4, poster.jpg) are written by the service in that same folder.
"""
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import album, ogimage
from .errors import ApiError
from .settings import DATA_DIR, VIDEO_URL, VIDEOS_DIR, WEB_DIR

FORMATS = ("9x16", "16x9")
MAX_PHOTOS = 8
MAX_PER_DAY = 3
STALE_SECONDS = 45 * 60                 # an "active" job older than this is considered lost
ACTIVE = ("queued", "running")
_lock = threading.Lock()

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


class VideoDown(ApiError):
    def __init__(self):
        super().__init__(503, "El servicio de video no está disponible ahora. Inténtalo de nuevo en unos minutos.", "video_down")


# ---------- spec ----------

def _tz(raw: str) -> timezone:
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", raw or "")
    if not m:
        return timezone(timedelta(hours=-5))
    delta = timedelta(hours=int(m[2]), minutes=int(m[3]))
    return timezone(delta if m[1] == "+" else -delta)


def _when(event: dict, now: datetime | None = None) -> dict:
    """Spanish date/time text and days left (None when the date is missing, invalid or past)."""
    out = {"date": "", "time": "", "days_left": None}
    try:
        d = datetime.strptime(event.get("date") or "", "%Y-%m-%d").date()
    except ValueError:
        return out
    out["date"] = f"{WEEKDAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}"
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", event.get("time") or "")
    if m:
        hh, mm = int(m[1]), m[2]
        out["time"] = f"{hh % 12 or 12}:{mm} {'a. m.' if hh < 12 else 'p. m.'}"
    today = (now or datetime.now(timezone.utc)).astimezone(_tz(event.get("tz"))).date()
    left = (d - today).days
    out["days_left"] = left if left >= 0 else None
    return out


def local_ref(src: str) -> str | None:
    """'/media/x/f.jpg' -> 'data/media/x/f.jpg' (what the service can read), only if the file exists. Other URLs: None."""
    if not isinstance(src, str):
        return None
    m = re.fullmatch(r"/(media|album)/([a-z0-9]{6,20})/([\w.-]+)", src.split("?")[0])
    if m:
        ref, path = f"data/{m[1]}/{m[2]}/{m[3]}", DATA_DIR / m[1] / m[2] / m[3]
    else:
        m = re.fullmatch(r"/assets/((?:[\w-]+/)*[\w.-]+)", src.split("?")[0])
        if not m or ".." in m[1]:
            return None
        ref, path = f"web/assets/{m[1]}", WEB_DIR / "assets" / m[1]
    if not path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") or not path.is_file():
        return None
    return ref


def _is_dark(hex_color: str) -> bool:
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", hex_color or "")
    if not m:
        return False
    r, g, b = (int(m[1][i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 110


def build_spec(ev: dict, plan: dict, now: datetime | None = None) -> dict:
    cfg = ev.get("config") or {}
    sec = cfg.get("sections") or {}
    event = cfg.get("event") or {}
    header = sec.get("header") or {}
    when = _when(event, now)
    th = ogimage.theme_of(cfg)
    base_theme = cfg.get("theme") or {}
    secondary = base_theme.get("secondary") or th["primary"]

    photos, seen = [], set()

    def add(src, caption=""):
        ref = local_ref(src)
        if ref and ref not in seen and len(photos) < MAX_PHOTOS:
            seen.add(ref)
            photos.append({"src": ref, "caption": (caption or "")[:60]})

    media = sec.get("media") or {}
    add((cfg.get("meta") or {}).get("image"))
    if media.get("kind") == "image":
        add((media.get("image") or {}).get("src"))
    for it in (sec.get("gallery") or {}).get("images") or []:
        add(it.get("src"), it.get("alt", ""))
    # Album photos (in the album's own order); the guest's name is the caption.
    for it in album.list_items(ev["id"]):
        add(f"/album/{ev['id']}/{it['file']}", it.get("name", ""))

    closing = sec.get("closing") or {}
    return {
        "title": header.get("title") or ev.get("title") or "",
        "names": header.get("names") or "",
        "pretitle": header.get("pretitle") or "",
        "when": when["date"], "time": when["time"], "days_left": when["days_left"],
        "venue": event.get("venue") or "", "address": event.get("address") or "",
        "closing": closing.get("text") or "", "signature": closing.get("signature") or "",
        "photos": photos,
        "brand": bool(plan.get("brand")),
        "theme": {
            "bg": th["bg"], "paper": th["paper"], "ink": th["ink"], "primary": th["primary"], "secondary": secondary,
            "envelope": th["envelope"], "seal": th["seal"], "sealInk": th["sealInk"], "dark": _is_dark(th["bg"]),
        },
    }


# ---------- jobs on disk ----------

def _jobs_path(event_id: str) -> Path:
    return VIDEOS_DIR / event_id / "jobs.json"


def _read(event_id: str) -> list:
    try:
        return json.loads(_jobs_path(event_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(event_id: str, jobs: list) -> None:
    path = _jobs_path(event_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs[-20:], ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def out_file(event_id: str, name: str) -> Path | None:
    """Rendered file ('9x16.mp4', '16x9.mp4' or 'poster.jpg') if it exists."""
    if name not in ("9x16.mp4", "16x9.mp4", "poster.jpg") or not re.fullmatch(r"[a-z0-9]{6,20}", event_id or ""):
        return None
    path = VIDEOS_DIR / event_id / name
    return path if path.is_file() else None


def _call(method: str, path: str, body: dict | None = None, timeout: float = 8) -> dict:
    """JSON call to the service. VideoDown when it doesn't answer; the service's own HTTP errors come back as {'_status': n}."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(VIDEO_URL + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"_status": 404}
        raise VideoDown()
    except (urllib.error.URLError, OSError, ValueError):
        raise VideoDown()


def _refresh(event_id: str, jobs: list) -> list:
    """Updates the active job with what the service says (and closes the ones that got lost)."""
    if not jobs or jobs[-1]["state"] not in ACTIVE:
        return jobs
    job = jobs[-1]
    if time.time() - job["ts"] > STALE_SECONDS:
        job.update(state="error", error="El video tardó demasiado y se canceló. Inténtalo de nuevo.")
    else:
        r = _call("GET", f"/jobs/{job['id']}")
        if r.get("_status") == 404:
            job.update(state="error", error="Se interrumpió la generación del video. Inténtalo de nuevo.")
        else:
            job.update(state=r.get("state", job["state"]), progress=int(r.get("progress") or 0), error=r.get("error") or "")
    _write(event_id, jobs)
    return jobs


def status(event_id: str) -> dict:
    """State of the last job + which files exist. Raises VideoDown when it must ask the service and it's down."""
    with _lock:
        jobs = _refresh(event_id, _read(event_id))
    last = jobs[-1] if jobs else None
    files = {f: f"/api/events/{event_id}/video/{f}.mp4" for f in FORMATS if out_file(event_id, f + ".mp4")}
    return {
        "state": last["state"] if last else "none", "progress": last.get("progress", 0) if last else 0,
        "error": last.get("error", "") if last else "",
        "files": files, "poster": f"/api/events/{event_id}/video/poster.jpg" if out_file(event_id, "poster.jpg") else "",
        "updated": int(last["ts"]) if last else 0,
    }


def request(ev: dict, plan: dict) -> dict:
    """Queues a render. ApiError 429 when there is one active or 3 in the last 24 h; 503 if the service is down."""
    event_id = ev["id"]
    with _lock:
        jobs = _refresh(event_id, _read(event_id))
        if jobs and jobs[-1]["state"] in ACTIVE:
            raise ApiError(409, "Ya hay un video generándose para esta invitación. Espera a que termine.", "video_busy")
        if sum(1 for j in jobs if j["ts"] > time.time() - 86400) >= MAX_PER_DAY:
            raise ApiError(429, f"Puedes generar hasta {MAX_PER_DAY} videos por día en cada invitación. Inténtalo mañana.", "video_limit")
        job = {"id": secrets.token_hex(8), "ts": time.time(), "state": "queued", "progress": 0, "error": ""}
        spec = build_spec(ev, plan)
        r = _call("POST", "/render", {"spec": spec, "job": {"id": job["id"], "event_id": event_id, "formats": list(FORMATS)}})
        if r.get("_status"):
            raise VideoDown()
        _write(event_id, jobs + [job])
    return job


def clear(event_id: str) -> None:
    """Removes the rendered files of an event (called when it's deleted)."""
    import shutil
    if re.fullmatch(r"[a-z0-9]{6,20}", event_id or ""):
        shutil.rmtree(VIDEOS_DIR / event_id, ignore_errors=True)
