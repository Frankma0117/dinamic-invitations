"""Modo IA (Festix IA): anima cada foto con image-to-video de fal.ai y deja los cuadros listos para el escenario.

Todo lo que toca a fal para el video vive aquí. FAL_KEY solo se lee del entorno y nunca se escribe en registros ni respuestas.
Caché en DATA_DIR/voicecache/ai-<sha256>.mp4 (clave: modelo + guion de movimiento + bytes de la imagen reducida).
Si un clip falla, esa foto queda estática con su movimiento suave de siempre (Ken Burns) y se avisa en español.

API de fal (verificado contra https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=<modelo>, sin usar la clave):
  - fal-ai/kling-video/v2.1/standard/image-to-video (modelo por defecto): entrada {prompt, image_url, duration: "5"|"10",
    negative_prompt, cfg_scale}; salida {video: {url}}. La relación de aspecto sale de la imagen de entrada.
  - fal-ai/ltx-video/image-to-video: entrada {prompt, image_url, negative_prompt, ...}; salida {video: {url}}.
  - Se acepta un data URI base64 en image_url (documentado por fal).
NO VERIFICADO: la llamada real (sin clave) y los campos de otros modelos puestos en FAL_VIDEO_MODEL; solo `duration` se envía
y solo si el modelo es de la familia Kling. Cualquier campo extra de otro modelo hay que revisarlo antes de cambiarlo.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_MODEL = "fal-ai/kling-video/v2.1/standard/image-to-video"
MODEL_RE = re.compile(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*){1,5}")
VERSION = "v1"                       # cambia si cambia el procesado (invalida la caché)
CLIP_SECONDS = 5
CLIP_FPS = 25
MAX_PHOTOS = 6
IMG_W, IMG_H = 768, 1024             # foto de entrada recortada a vertical 3:4 (el cuadro del escenario es 900x1260)
MAX_CLIP_BYTES = 80 * 1024 * 1024
PROMPT = ("Subtle, slow, gentle camera movement (a slight push-in and soft drift). Keep every face, body and object exactly as in "
          "the photo: no deformation, no morphing, no new people, no text. Natural, realistic, elegant, vertical video.")
NEGATIVE = "deformed face, distorted, morphing, extra people, text, watermark, blur, low quality, jitter"
HOSTS = ("fal.media", "fal.ai")


class AiError(Exception):
    """Un fallo del modo IA; el mensaje es seguro de mostrar (sin claves ni detalles internos)."""


def fal_key() -> str:
    return os.environ.get("FAL_KEY", "")


def model() -> str:
    m = (os.environ.get("FAL_VIDEO_MODEL") or "").strip().strip("/")
    return m if MODEL_RE.fullmatch(m) else DEFAULT_MODEL


def cache_dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "voicecache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_key(model_id: str, image: bytes) -> str:
    h = hashlib.sha256(f"{model_id}|{VERSION}|{PROMPT}|".encode())
    h.update(image)
    return h.hexdigest()


def _ffmpeg(args: list[str], timeout: int = 300) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True, timeout=timeout)


def prepare_image(src: Path) -> bytes:
    """Foto -> JPEG vertical 3:4 de 768x1024 (recorte centrado): menos peso para subir y salida vertical."""
    with tempfile.TemporaryDirectory(prefix="aiimg-") as tmp:
        out = Path(tmp) / "in.jpg"
        _ffmpeg(["-i", str(src), "-vf", f"scale={IMG_W}:{IMG_H}:force_original_aspect_ratio=increase,crop={IMG_W}:{IMG_H}",
                 "-frames:v", "1", "-q:v", "3", str(out)], timeout=60)
        return out.read_bytes()


def _fal_post(endpoint: str, body: dict, timeout: int) -> dict:
    key = fal_key()
    if not key:
        raise AiError("Falta la clave del servicio de IA.")
    req = urllib.request.Request(f"https://fal.run/{endpoint}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Key {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _download(url: str, dest: Path, timeout: int) -> None:
    u = urlparse(url)
    host = u.hostname or ""
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise AiError("Respuesta inesperada del servicio de IA.")
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = r.read(MAX_CLIP_BYTES + 1)
    if not data or len(data) > MAX_CLIP_BYTES:
        raise AiError("Respuesta inesperada del servicio de IA.")
    dest.write_bytes(data)


def request_body(model_id: str, image: bytes) -> dict:
    body = {"prompt": PROMPT, "negative_prompt": NEGATIVE,
            "image_url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}
    if "kling" in model_id:
        body["duration"] = str(CLIP_SECONDS)
    return body


def animate(src: Path, data_dir: Path, post=None, download=None) -> Path:
    """Clip mp4 de una foto: de la caché si existe; si no, se pide a fal y se guarda. AiError si no se pudo."""
    try:
        image = prepare_image(src)
    except (subprocess.SubprocessError, OSError) as e:
        raise AiError("No se pudo leer la foto.") from e
    m = model()
    path = cache_dir(data_dir) / f"ai-{cache_key(m, image)}.mp4"
    if path.is_file() and path.stat().st_size > 0:
        return path
    try:
        j = (post or _fal_post)(m, request_body(m, image), 600)
    except AiError:
        raise
    except Exception as e:  # noqa: BLE001 - red, HTTP, JSON: al usuario solo le llega un aviso genérico
        raise AiError("El servicio de IA no respondió.") from e
    url = ((j or {}).get("video") or {}).get("url")
    if not isinstance(url, str) or not url:
        raise AiError("Respuesta inesperada del servicio de IA.")
    part = path.with_suffix(".part")
    try:
        (download or _download)(url, part, 180)
        if not part.is_file() or part.stat().st_size == 0:
            raise AiError("Respuesta inesperada del servicio de IA.")
        part.replace(path)
    except AiError:
        part.unlink(missing_ok=True)
        raise
    except Exception as e:  # noqa: BLE001
        part.unlink(missing_ok=True)
        raise AiError("No se pudo descargar el clip de IA.") from e
    return path


def extract_frames(clip: Path, dest: Path) -> int:
    """Clip -> dest/00001.jpg ... a CLIP_FPS cuadros por segundo (el escenario los pone según el segundo). Devuelve cuántos."""
    dest.mkdir(parents=True, exist_ok=True)
    _ffmpeg(["-i", str(clip), "-vf", f"fps={CLIP_FPS}", "-q:v", "3", "-start_number", "1", str(dest / "%05d.jpg")], timeout=300)
    n = len(list(dest.glob("*.jpg")))
    if n < 2:
        raise AiError("El clip de IA salió vacío.")
    return n


def warning_text(failed: int, total: int) -> str:
    if not failed:
        return ""
    if failed == total:
        return "La IA no pudo animar las fotos; el video se hizo con las fotos y su movimiento suave de siempre."
    return f"La IA no pudo animar {failed} de {total} fotos; esas quedaron con su movimiento suave de siempre."


def prepare(photos: list[Path], data_dir: Path, frames_root: Path, on_progress=None, post=None, download=None) -> tuple[list[dict | None], int]:
    """Anima cada foto (máx. MAX_PHOTOS). Devuelve ([{dir, frames, fps} | None por foto], fallos). Una foto que falla es None."""
    out: list[dict | None] = []
    failed = 0
    for i, src in enumerate(photos[:MAX_PHOTOS]):
        try:
            clip = animate(src, data_dir, post=post, download=download)
            n = extract_frames(clip, frames_root / str(i))
            out.append({"dir": str(i), "frames": n, "fps": CLIP_FPS})
        except (AiError, subprocess.SubprocessError, OSError) as e:
            print(f"[video] ia foto {i + 1}: {type(e).__name__}: {e if isinstance(e, AiError) else ''}", flush=True)
            out.append(None)
            failed += 1
        if on_progress:
            on_progress((i + 1) / max(1, min(len(photos), MAX_PHOTOS)))
    return out, failed
