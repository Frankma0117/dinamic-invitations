"""Servicio lateral de video de Festix.

POST /render {spec, job{voice, music}} -> encola (un render a la vez, en un hilo, con nice 10)
GET  /jobs/{id}          -> {state, progress, error, warning}
GET  /out/{event_id}/{9x16|16x9}.mp4 y /out/{event_id}/poster.jpg
Solo escucha en la red interna de docker: no se publica ningún puerto.
"""
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import ai
import audio

HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
WEB_ASSETS = Path(os.getenv("WEB_ASSETS", "/web/assets"))
PORT = int(os.getenv("PORT", "8001"))
FPS = 25
SIZES = {"9x16": (1080, 1920), "16x9": (1920, 1080)}
MAX_QUEUE = 20
ID_RE = re.compile(r"[a-z0-9]{6,20}")
JOB_RE = re.compile(r"[a-f0-9]{8,32}")
# Lo único que el escenario puede leer: fotos de las invitaciones, del álbum y los recursos de la plantilla.
ALLOWED = {
    "data/media": DATA_DIR / "media",
    "data/album": DATA_DIR / "album",
    "web/assets": WEB_ASSETS,
    "promo/shots": Path(os.getenv("PROMO_SHOTS", str(HERE / "promo" / "shots"))),   # capturas del reel de publicidad
}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}

app = FastAPI(title="festix-video", docs_url=None, redoc_url=None)
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
pending: "queue.Queue[tuple[dict, dict]]" = queue.Queue()


def resolve(ref: str) -> Path | None:
    """'data/album/<id>/<file>' -> ruta real, solo dentro de las carpetas permitidas y solo imágenes."""
    if not isinstance(ref, str) or ".." in ref.split("/"):
        return None
    for prefix, root in ALLOWED.items():
        if ref.startswith(prefix + "/"):
            path = (root / ref[len(prefix) + 1:]).resolve()
            if path.is_relative_to(root.resolve()) and path.suffix.lower() in IMG_EXT and path.is_file():
                return path
    return None


@app.get("/healthz")
def healthz():
    return {"ok": True, "queued": pending.qsize()}


@app.get("/f/{ref:path}")
def stage_file(ref: str):
    path = resolve(ref)
    if not path:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "max-age=600"})


@app.get("/clip/{jid}/{n}/{frame}")
def clip_frame(jid: str, n: int, frame: int):
    """Cuadros de los clips de IA de un pedido en curso (los lee solo el escenario)."""
    if not JOB_RE.fullmatch(jid) or not 0 <= n < ai.MAX_PHOTOS or not 1 <= frame <= 99999:
        raise HTTPException(404)
    path = DATA_DIR / "aiframes" / jid / str(n) / f"{frame:05d}.jpg"
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "max-age=600"})


@app.post("/render")
def enqueue(body: dict = Body(...)):
    spec, job = body.get("spec"), body.get("job") or {}
    jid, event_id = str(job.get("id", "")), str(job.get("event_id", ""))
    formats = [f for f in job.get("formats") or list(SIZES) if f in SIZES]
    if not isinstance(spec, dict) or not JOB_RE.fullmatch(jid) or not ID_RE.fullmatch(event_id) or not formats:
        raise HTTPException(400, "Pedido inválido")
    spec["photos"] = [p for p in (spec.get("photos") or [])[:8] if isinstance(p, dict) and resolve(p.get("src"))]
    with jobs_lock:
        if jid in jobs:
            return {"state": jobs[jid]["state"]}
        if pending.qsize() >= MAX_QUEUE:
            raise HTTPException(503, "Cola llena")
        jobs[jid] = {"state": "queued", "progress": 0, "error": "", "ts": time.time()}
        for old in [k for k, v in jobs.items() if v["ts"] < time.time() - 86400]:
            jobs.pop(old, None)
    pending.put(({"id": jid, "event_id": event_id, "formats": formats, "voice": job.get("voice") is True,
                  "music": job.get("music") is True, "mode": "ia" if job.get("mode") == "ia" else "normal"}, spec))
    return {"state": "queued"}


@app.get("/jobs/{job_id}")
def job_state(job_id: str):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404, "No existe ese pedido")
    return {"state": j["state"], "progress": j["progress"], "error": j["error"], "warning": j.get("warning", "")}


@app.get("/out/{event_id}/{name}")
def out(event_id: str, name: str):
    if not ID_RE.fullmatch(event_id) or name not in ("9x16.mp4", "16x9.mp4", "poster.jpg"):
        raise HTTPException(404)
    path = DATA_DIR / "videos" / event_id / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "video/mp4")


app.mount("/stage", StaticFiles(directory=HERE / "stage", html=True), name="stage")


# ---------------- render ----------------

def set_job(jid: str, **kw) -> None:
    with jobs_lock:
        jobs[jid].update(kw)


def render_format(page, spec: dict, fmt: str, dest: Path, poster: Path | None, on_progress, ctx: dict | None = None) -> str:
    """Devuelve un aviso (vacío si todo salió bien) cuando el audio no pudo unirse al video."""
    """Graba el escenario cuadro por cuadro (window.stageAt(t)) y lo codifica en H.264."""
    w, h = SIZES[fmt]
    page.set_viewport_size({"width": w, "height": h})
    page.goto(f"http://127.0.0.1:{PORT}/stage/stage.html")
    page.evaluate("d => window.load(d)", spec)
    page.wait_for_function("window.ready === true", timeout=60000)
    total = page.evaluate("window.total")
    frames = int(total * FPS)
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-movflags", "+faststart", str(part)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(frames):
            page.evaluate("t => window.stageAt(t)", i / FPS)
            ff.stdin.write(page.screenshot(type="jpeg", quality=90))
            if i % FPS == 0:
                on_progress(i / frames)
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg no pudo armar el video")
    except BaseException:
        ff.kill()
        part.unlink(missing_ok=True)
        raise
    warning = ""
    if ctx and (ctx["voice"] or ctx["music"]):
        try:
            audio.add_audio(ctx, page.evaluate("window.sceneList"), total, part, dest)
            part.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001 - sin audio el video se entrega igual
            print(f"[video] mezcla: {type(e).__name__}", flush=True)
            warning = "No se pudo mezclar el audio; el video se entregó sin voz ni música."
            part.replace(dest)
    else:
        part.replace(dest)
    if poster is not None:
        page.evaluate("t => window.stageAt(t)", page.evaluate("window.posterAt"))
        poster.write_bytes(page.screenshot(type="jpeg", quality=88))
    return warning


def render(job: dict, spec: dict) -> str:
    """Renderiza todos los formatos; devuelve el aviso (vacío si no hubo)."""
    from playwright.sync_api import sync_playwright

    folder = DATA_DIR / "videos" / job["event_id"]
    folder.mkdir(parents=True, exist_ok=True)
    n = len(job["formats"])
    frames_root = DATA_DIR / "aiframes" / job["id"]
    try:
        return _render(job, spec, folder, n, frames_root)
    finally:
        shutil.rmtree(frames_root, ignore_errors=True)


def _render(job: dict, spec: dict, folder: Path, n: int, frames_root: Path) -> str:
    from playwright.sync_api import sync_playwright

    base = 0                              # en modo IA, los clips ocupan el primer 20 % del progreso
    ia_warning = ""
    if job.get("mode") == "ia" and spec.get("photos"):
        base = 20
        srcs = [resolve(p.get("src")) for p in spec["photos"][:ai.MAX_PHOTOS]]
        spec["photos"] = spec["photos"][:ai.MAX_PHOTOS]
        clips, failed = ai.prepare(srcs, DATA_DIR, frames_root, lambda f: set_job(job["id"], progress=int(f * base)))
        for p, c in zip(spec["photos"], clips):
            if c:
                p["clip"] = {"base": f"{job['id']}/{c['dir']}", "frames": c["frames"], "fps": c["fps"]}
        ia_warning = ai.warning_text(failed, len(clips))
    ctx = audio.prepare(spec, job.get("voice", False), job.get("music", False), DATA_DIR) if job.get("voice") or job.get("music") else None
    warnings = [w for w in [ia_warning, audio.warning_text(ctx) if ctx and ctx["warnings"] else ""] if w]
    with sync_playwright() as p:
        # --no-sandbox: el contenedor corre sin root y solo abre nuestro propio escenario.
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"],
                                    executable_path=os.getenv("CHROME_PATH") or None)
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            for k, fmt in enumerate(job["formats"]):
                w = render_format(page, spec, fmt, folder / f"{fmt}.mp4", folder / "poster.jpg" if k == 0 else None,
                                  lambda frac, k=k: set_job(job["id"], progress=int(base + (k + frac) / n * (100 - base))), ctx)
                if w and w not in warnings:
                    warnings.append(w)
        finally:
            browser.close()
    return " ".join(warnings)


def worker() -> None:
    if hasattr(os, "nice"):
        os.nice(10)                      # el render nunca debe quitarle CPU a la web
    while True:
        job, spec = pending.get()
        set_job(job["id"], state="running", progress=0)
        try:
            warning = render(job, spec)
            set_job(job["id"], state="done", progress=100, warning=warning or "")
        except Exception as e:           # noqa: BLE001 - lo que falle se le cuenta al usuario en español, sin trazas
            print(f"[video] fallo en {job['id']}: {e!r}", flush=True)
            set_job(job["id"], state="error", error="No se pudo generar el video. Inténtalo de nuevo en unos minutos.")


threading.Thread(target=worker, daemon=True, name="render").start()
