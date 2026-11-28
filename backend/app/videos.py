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

from . import ai_script, album, ogimage, store, video_kinds
from .errors import ApiError
from . import settings
from .settings import DATA_DIR, VIDEO_URL, VIDEOS_DIR, WEB_DIR

FAL_KEY = settings.FAL_KEY

FORMATS = ("9x16", "16x9")
MAX_PHOTOS = video_kinds.MAX_PHOTOS
IA_MAX_PHOTOS = 6                       # AI mode animates one clip per photo: at most 6 (cost)
MAX_PER_DAY = 3
MAX_AUDIO_PER_DAY = 2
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


_UNITS = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce", "trece",
          "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
          "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve"]
_TENS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta", 7: "setenta", 8: "ochenta", 9: "noventa"}
_HUNDREDS = {1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos", 5: "quinientos", 6: "seiscientos",
             7: "setecientos", 8: "ochocientos", 9: "novecientos"}


def num_es(n: int) -> str:
    """Spanish words for 0..999999 (dates and countdowns are read aloud, never as digits)."""
    if n < 30:
        return _UNITS[n]
    if n < 100:
        t, u = divmod(n, 10)
        return _TENS[t] + (f" y {_UNITS[u]}" if u else "")
    if n == 100:
        return "cien"
    if n < 1000:
        h, r = divmod(n, 100)
        return _HUNDREDS[h] + (f" {num_es(r)}" if r else "")
    th, r = divmod(n, 1000)
    return ("mil" if th == 1 else f"{num_es(th)} mil") + (f" {num_es(r)}" if r else "")


def _count_es(n: int) -> str:
    """Number before a masculine noun: un, veintiún, treinta y un."""
    s = num_es(n)
    if s.endswith("veintiuno"):
        return s[:-9] + "veintiún"
    return s[:-1] if s.endswith("uno") else s


def _clock(raw) -> str:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", raw or "") if isinstance(raw, str) else None
    if not m:
        return ""
    hh = int(m[1])
    return f"{hh % 12 or 12}:{m[2]} {'a. m.' if hh < 12 else 'p. m.'}"


def _when(event: dict, now: datetime | None = None) -> dict:
    """Spanish date/time text and days left (None when the date is missing, invalid or past)."""
    out = {"date": "", "time": "", "days_left": None, "spoken": ""}
    try:
        d = datetime.strptime(event.get("date") or "", "%Y-%m-%d").date()
    except ValueError:
        return out
    out["date"] = f"{WEEKDAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} de {d.year}"
    out["spoken"] = f"{WEEKDAYS[d.weekday()]} {'primero' if d.day == 1 else num_es(d.day)} de {MONTHS[d.month - 1]} de {num_es(d.year)}"
    out["time"] = _clock(event.get("time"))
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


PHOTO_LINES = video_kinds.TONES["calido"]


def build_script(name: str, spoken_date: str, days_left: int | None, venue: str, n_photos: int,
                 template: str | None = None, program: list | None = None, dress: str = "") -> dict:
    """One short spoken line per scene, from a template (no LLM). Only real event data; a missing date or venue drops its phrase.
    Keys match the stage scenes: cover, photo (one line per photo), date, countdown, details, program, dress, closing.
    The tone and the way the event is named come from video_kinds (by template)."""
    kind = video_kinds.get(template)
    name, venue = (name or "").strip().rstrip(".!?"), (venue or "").strip().rstrip(".!?")
    cover = f"{name}. " if name else ""
    cover += kind["invite"] + (f", el {spoken_date}." if spoken_date else ".")
    if days_left is None:
        count = ""
    elif days_left == 0:
        count = "¡Hoy es el gran día!"
    else:
        n = min(days_left, 999999)
        count = f"Falta un día." if n == 1 else f"Faltan {_count_es(n)} días."
    place = f"Te esperamos en {venue}." if venue else ""
    details = place or (f"Te esperamos el {spoken_date}." if spoken_date else "")
    titles = [str(it).strip().rstrip(".!?;,") for it in (program or []) if str(it).strip()][:4]
    prog = ""
    if titles:
        prog = "El programa del día: " + (titles[0] if len(titles) == 1 else ", ".join(titles[:-1]) + " y " + titles[-1]) + "."
    dress = (dress or "").strip().rstrip(".!?")
    lines = video_kinds.TONES[kind["tone"]]
    return {
        "cover": cover,
        "photo": [lines[i % len(lines)] for i in range(n_photos)],
        "date": " ".join(x for x in (count, place) if x),
        "countdown": count, "details": details, "program": prog,
        "dress": f"Código de vestimenta: {dress}." if dress else "",
        "closing": kind["closing"],
    }


def build_spec(ev: dict, plan: dict, now: datetime | None = None, audio: dict | None = None, mode: str = "normal") -> dict:
    cfg = ev.get("config") or {}
    sec = cfg.get("sections") or {}
    event = cfg.get("event") or {}
    header = sec.get("header") or {}
    when = _when(event, now)
    th = ogimage.theme_of(cfg)
    base_theme = cfg.get("theme") or {}
    secondary = base_theme.get("secondary") or th["primary"]

    ia = mode == "ia"
    max_photos = IA_MAX_PHOTOS if ia else MAX_PHOTOS
    photos, seen = [], set()

    def add(src, caption=""):
        ref = local_ref(src)
        if ref and ref not in seen and len(photos) < max_photos:
            seen.add(ref)
            photos.append({"src": ref, "caption": (caption or "")[:60]})

    # Own photos of the video (config.video.photos) win; without them the cover, gallery and album photos are used.
    for it in (cfg.get("video") or {}).get("photos") or []:
        if isinstance(it, dict):
            add(it.get("src"), it.get("caption", ""))
    if not photos:
        media = sec.get("media") or {}
        add((cfg.get("meta") or {}).get("image"))
        if media.get("kind") == "image":
            add((media.get("image") or {}).get("src"))
        for it in (sec.get("gallery") or {}).get("images") or []:
            add(it.get("src"), it.get("alt", ""))
        # Album photos (in the album's own order); the guest's name is the caption.
        for it in album.list_items(ev["id"]):
            add(f"/album/{ev['id']}/{it['file']}", it.get("name", ""))

    program = []
    itin = sec.get("itinerary") or {}
    if itin.get("enabled"):
        for it in itin.get("items") or []:
            if isinstance(it, dict) and str(it.get("title") or "").strip():
                program.append({"time": _clock(it.get("time")), "title": str(it["title"]).strip()[:60]})
    program = program[:6]
    dc = sec.get("dresscode") or {}
    dress = {"text": "", "colors": []}
    if dc.get("enabled"):
        dress = {"text": str(dc.get("text") or "").strip()[:120],
                 "colors": [c for c in (dc.get("colors") or []) if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)][:6]}
    template = ev.get("template")
    scenes = video_kinds.plan_scenes(template, n_photos=len(photos), countdown=when["days_left"] is not None,
                                     details=bool(when["date"] or when["time"] or event.get("venue")),
                                     program=bool(program), dress=bool(dress["text"] or dress["colors"]))

    closing = sec.get("closing") or {}
    spec = {
        "title": header.get("title") or ev.get("title") or "",
        "names": header.get("names") or "",
        "pretitle": header.get("pretitle") or "",
        "when": when["date"], "time": when["time"], "days_left": when["days_left"],
        "venue": event.get("venue") or "", "address": event.get("address") or "",
        "closing": closing.get("text") or "", "signature": closing.get("signature") or "",
        "photos": photos, "program": program, "dress": dress, "scenes": scenes,
        "kind": video_kinds.kind_key(template),
        "brand": bool(plan.get("brand")),
        "theme": {
            "bg": th["bg"], "paper": th["paper"], "ink": th["ink"], "primary": th["primary"], "secondary": secondary,
            "envelope": th["envelope"], "seal": th["seal"], "sealInk": th["sealInk"], "dark": _is_dark(th["bg"]),
        },
    }
    audio = audio or {}
    if audio.get("voice") or audio.get("music"):
        spec["audio"] = {"voice": bool(audio.get("voice")), "music": bool(audio.get("music")),
                         "music_style": "elegante" if spec["theme"]["dark"] else "calido"}
    if ia:
        spec["mode"] = "ia"
    if audio.get("voice"):
        spec["script"] = build_script(spec["names"] or spec["title"], when["spoken"], when["days_left"], spec["venue"], len(photos), template,
                                     [p["title"] for p in program], dress["text"])
        if ia:    # narration written by the LLM (only names; dates/places stay from the template); the template if it fails
            kind = video_kinds.get(template)
            spec["script"] = ai_script.improve(spec["script"], {"kind_label": kind.get("label", ""), "tone": kind.get("tone", ""),
                                                                "name": (spec["names"] or spec["title"]).strip(), "spoken_date": when["spoken"]})
    return spec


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
            job.update(state=r.get("state", job["state"]), progress=int(r.get("progress") or 0), error=r.get("error") or "",
                       warning=r.get("warning") or "")
    if job["state"] == "error" and job.get("charged") and not job.get("refunded"):
        store.refund_ia_credit(event_id)                   # the AI video never came out: the credit goes back
        job["refunded"] = True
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
        "error": last.get("error", "") if last else "", "warning": last.get("warning", "") if last and last["state"] == "done" else "",
        "files": files, "poster": f"/api/events/{event_id}/video/poster.jpg" if out_file(event_id, "poster.jpg") else "",
        "updated": int(last["ts"]) if last else 0,
        "mode": last.get("mode", "normal") if last else "normal",
    }


def is_shown(ev: dict) -> bool:
    """The owner switched the video on in the invitation (config.video.show)."""
    v = (ev.get("config") or {}).get("video")
    return isinstance(v, dict) and v.get("show") is True


def public_info(ev: dict) -> dict | None:
    """What the guest page needs to show the video: public URLs of the rendered files and a version for the cache. None when there's nothing to show."""
    if not is_shown(ev):
        return None
    slug = ev["slug"]
    files = {f: f"/api/i/{slug}/video/{f}.mp4" for f in FORMATS if out_file(ev["id"], f + ".mp4")}
    if not files:
        return None
    ver = int(max((out_file(ev["id"], f + ".mp4").stat().st_mtime for f in files), default=0))
    poster = f"/api/i/{slug}/video/poster.jpg" if out_file(ev["id"], "poster.jpg") else ""
    return {"files": files, "poster": poster, "v": ver}


def audio_available() -> bool:
    return bool(FAL_KEY)


def ia_available() -> bool:
    return bool(FAL_KEY)


def request(ev: dict, plan: dict, voice: bool = False, music: bool = False, mode: str = "normal", free_ia: bool = False) -> dict:
    """Queues a render. ApiError 429 when there is one active or 3 in the last 24 h (2 with audio); 503 if the service is down.
    mode="ia" (Festix IA): takes 1 credit of the event once it's sure to be queued (403 ia_plan without credits; `free_ia` = admin,
    nothing charged) and gives it back if the service fails right away. The AI videos' narration/music don't count in the audio limit."""
    event_id = ev["id"]
    ia = mode == "ia"
    with_audio = bool(voice or music) and not ia
    with _lock:
        jobs = _refresh(event_id, _read(event_id))
        if jobs and jobs[-1]["state"] in ACTIVE:
            raise ApiError(409, "Ya hay un video generándose para esta invitación. Espera a que termine.", "video_busy")
        if sum(1 for j in jobs if j["ts"] > time.time() - 86400) >= MAX_PER_DAY:
            raise ApiError(429, f"Puedes generar hasta {MAX_PER_DAY} videos por día en cada invitación. Inténtalo mañana.", "video_limit")
        if with_audio and sum(1 for j in jobs if j.get("audio") and j["ts"] > time.time() - 86400) >= MAX_AUDIO_PER_DAY:
            raise ApiError(429, f"Puedes generar hasta {MAX_AUDIO_PER_DAY} videos con voz o música por día en cada invitación. "
                                "Genera uno sin audio o inténtalo mañana.", "video_audio_limit")
        job = {"id": secrets.token_hex(8), "ts": time.time(), "state": "queued", "progress": 0, "error": "", "warning": "",
               "audio": with_audio, "mode": "ia" if ia else "normal"}
        spec = build_spec(ev, plan, audio={"voice": voice, "music": music}, mode=mode)
        charged = False
        if ia:
            if not free_ia and not store.use_ia_credit(event_id):
                raise ApiError(403, "No te quedan videos de Festix IA en esta invitación. Obtén Festix IA para generar otro.", "ia_plan")
            charged = not free_ia
            job.update(ia=True, charged=charged)
        try:
            r = _call("POST", "/render", {"spec": spec, "job": {"id": job["id"], "event_id": event_id, "formats": list(FORMATS),
                                                                "voice": bool(voice), "music": bool(music), "mode": mode}})
            if r.get("_status"):
                raise VideoDown()
        except BaseException:
            if charged:
                store.refund_ia_credit(event_id)
            raise
        _write(event_id, jobs + [job])
    return job


def clear(event_id: str) -> None:
    """Removes the rendered files of an event (called when it's deleted)."""
    import shutil
    if re.fullmatch(r"[a-z0-9]{6,20}", event_id or ""):
        shutil.rmtree(VIDEOS_DIR / event_id, ignore_errors=True)
