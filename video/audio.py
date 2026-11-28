"""Audio del video del evento: voz narrada (ElevenLabs vía fal.ai) y música de fondo, mezcladas con ffmpeg.

Todo lo que toca a fal vive aquí. FAL_KEY solo se lee del entorno y nunca se escribe en registros ni respuestas.
Cachés en DATA_DIR/voicecache/: cada frase por sha256(modelo|voz|texto) y la música una vez por estilo.
"""
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

TTS_ENDPOINT = "fal-ai/elevenlabs/tts/multilingual-v2"
TTS_VOICE = "Chris"                  # voz narradora fija
TTS_VERSION = "v1-slow"              # cambia si cambia el procesado (invalida la caché)
SLOW = 0.93                          # ritmo pausado (atempo conserva el tono)
MUSIC_ENDPOINT = "CassetteAI/music-generator"
MUSIC_SECONDS = 90
LEAD = {"cover": 1.5}                # segundos desde el inicio de la escena hasta que empieza la frase
LEAD_DEFAULT = 0.8
AIR = 0.6                            # aire tras la frase
MUSIC_PROMPTS = {
    "calido": "Warm, gentle instrumental for a celebration: soft acoustic guitar and piano, slow tempo, romantic, no vocals, no drums",
    "elegante": "Elegant, cinematic instrumental for a formal celebration: soft strings and piano, slow tempo, refined, no vocals, no drums",
}


class AudioError(Exception):
    """Un fallo de audio; el mensaje es seguro de mostrar (sin claves ni detalles internos)."""


def fal_key() -> str:
    return os.environ.get("FAL_KEY", "")


def cache_dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "voicecache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_key(text: str, voice: str = TTS_VOICE) -> str:
    return hashlib.sha256(f"{TTS_ENDPOINT}|{voice}|{TTS_VERSION}|{text}".encode()).hexdigest()


# ---------- guion y tiempos (puro, sin red) ----------

def lead_of(kind: str) -> float:
    return LEAD.get(kind, LEAD_DEFAULT)


SINGLE = ("date", "countdown", "details", "program", "dress")      # una frase por escena, ademas de cover, photo[] y closing


def script_lines(script: dict) -> list[str]:
    """Textos distintos del guion, en orden y sin vacíos."""
    out: list[str] = []
    for text in [script.get("cover"), *(script.get("photo") or []), *[script.get(k) for k in SINGLE], script.get("closing")]:
        if isinstance(text, str) and text.strip() and text not in out:
            out.append(text.strip())
    return out


def line_for(script: dict, kind: str, idx: int = 0) -> str:
    if kind == "photo":
        lines = script.get("photo") or []
        text = lines[idx % len(lines)] if lines else ""
    else:
        text = script.get(kind) or ""
    return text.strip() if isinstance(text, str) else ""


def scene_needs(script: dict, durations: dict[str, float]) -> dict:
    """Segundos que cada escena necesita para su frase: arranque + frase + aire (el fundido lo suma el escenario).
    Forma: {"cover": s, "photo": [s, ...], "date": s, "closing": s}; 0 si la escena no tiene frase."""
    def need(kind: str, text) -> float:
        d = durations.get((text or "").strip()) if isinstance(text, str) else None
        return round(lead_of(kind) + d + AIR, 2) if d else 0.0
    out = {
        "cover": need("cover", script.get("cover")),
        "photo": [need("photo", t) for t in script.get("photo") or []],
        "closing": need("closing", script.get("closing")),
    }
    for k in SINGLE:
        out[k] = need(k, script.get(k))
    return out


def placements(script: dict, scenes: list[dict]) -> list[tuple[str, float]]:
    """[(texto, segundo en el video)] a partir de las escenas que reporta el escenario ({kind, idx, start})."""
    out = []
    for sc in scenes:
        text = line_for(script, sc.get("kind", ""), int(sc.get("idx") or 0))
        if text:
            out.append((text, float(sc["start"]) + lead_of(sc["kind"])))
    return out


# ---------- fal.ai ----------

def _fal_post(endpoint: str, body: dict, timeout: int) -> dict:
    key = fal_key()
    if not key:
        raise AudioError("Falta la clave del servicio de audio.")
    req = urllib.request.Request(f"https://fal.run/{endpoint}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Key {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _download(url: str, dest: Path, timeout: int) -> None:
    host = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or not host.endswith(("fal.media", "fal.ai")):
        raise AudioError("Respuesta inesperada del servicio de audio.")
    with urllib.request.urlopen(url, timeout=timeout) as r:
        dest.write_bytes(r.read())


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True, timeout=300)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True, timeout=60).stdout.strip()
    return float(out)


def speak(text: str, data_dir: Path, post=None) -> tuple[Path, float]:
    """Frase hablada (mp3 mono, pausada): de la caché si existe; si no, se pide a fal y se guarda."""
    path = cache_dir(data_dir) / f"{cache_key(text)}.mp3"
    if not path.is_file() or path.stat().st_size == 0:
        j = (post or _fal_post)(TTS_ENDPOINT, {"text": text, "voice": TTS_VOICE, "language_code": "es"}, 180)
        url = (j.get("audio") or j.get("audio_file") or {}).get("url")
        if not url:
            raise AudioError("Respuesta inesperada del servicio de audio.")
        with tempfile.TemporaryDirectory(prefix="voice-") as tmp:
            raw = Path(tmp) / "raw"
            _download(url, raw, 60)
            part = path.with_suffix(".part.mp3")
            _ffmpeg(["-i", str(raw), "-ac", "1", "-filter:a", f"atempo={SLOW}", "-b:a", "128k", str(part)])
            part.replace(path)
    return path, duration(path)


def music_track(style: str, data_dir: Path, post=None) -> Path:
    """Pista de fondo del estilo: se genera una sola vez y se reutiliza para todos los eventos."""
    style = style if style in MUSIC_PROMPTS else "calido"
    path = cache_dir(data_dir) / f"music-{style}.mp3"
    if not path.is_file() or path.stat().st_size == 0:
        j = (post or _fal_post)(MUSIC_ENDPOINT, {"prompt": MUSIC_PROMPTS[style], "duration": MUSIC_SECONDS}, 300)
        url = (j.get("audio_file") or j.get("audio") or {}).get("url")
        if not url:
            raise AudioError("Respuesta inesperada del servicio de audio.")
        with tempfile.TemporaryDirectory(prefix="music-") as tmp:
            raw = Path(tmp) / "raw"
            _download(url, raw, 120)
            part = path.with_suffix(".part.mp3")
            _ffmpeg(["-i", str(raw), "-ac", "2", "-b:a", "160k", str(part)])
            part.replace(path)
    return path


# ---------- preparación (antes de renderizar) ----------

def prepare(spec: dict, want_voice: bool, want_music: bool, data_dir: Path, post=None) -> dict:
    """Pide voz y música. Si algo falla, sigue sin eso y lo anota en `warnings` (en español).
    Ajusta `spec["timing"]` para que cada escena dure lo que su frase necesita. Devuelve el contexto del mezclador."""
    ctx = {"voice": {}, "music": None, "warnings": [], "script": {}}
    if want_voice:
        script = spec.get("script") or {}
        try:
            durations, files = {}, {}
            for text in script_lines(script):
                files[text], durations[text] = speak(text, data_dir, post)
            if not files:
                raise AudioError("Sin guion.")
            ctx["voice"], ctx["script"] = files, script
            spec["timing"] = scene_needs(script, durations)
        except Exception as e:  # noqa: BLE001 — el video se entrega igual, sin voz
            print(f"[video] voz: {type(e).__name__}", flush=True)
            ctx["warnings"].append("la voz narrada")
    if want_music:
        style = (spec.get("audio") or {}).get("music_style") or "calido"
        try:
            ctx["music"] = music_track(style, data_dir, post)
        except Exception as e:  # noqa: BLE001
            print(f"[video] música: {type(e).__name__}", flush=True)
            ctx["warnings"].append("la música")
    return ctx


def warning_text(ctx: dict) -> str:
    w = list(ctx.get("warnings") or [])
    if not w:
        return ""
    return f"No se pudo generar {' ni '.join(w)}; el video se entregó sin ese audio."


# ---------- mezcla ----------

def mix_command(clips: list[tuple[Path, float]], music: Path | None, total: float, out: Path) -> list[str]:
    """Comando ffmpeg: voz (cada frase en su segundo) + música baja que cede ante la voz, loudnorm a -16 LUFS."""
    inputs: list[str] = []
    chains: list[str] = []
    for i, (path, at) in enumerate(clips):
        ms = int(at * 1000)
        inputs += ["-i", str(path)]
        chains.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={ms}|{ms}[v{i}]")
    if clips:
        labels = "".join(f"[v{i}]" for i in range(len(clips)))
        chains.append(f"{labels}amix=inputs={len(clips)}:normalize=0:duration=longest,volume=1.5[voice]")
    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        m = len(clips)
        fades = f"afade=t=in:d=1.5,afade=t=out:st={max(0.0, total - 2.5):.2f}:d=2.5"
        if clips:
            chains.append(f"[{m}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.22,{fades}[mus]")
            chains.append("[voice]asplit=2[vo][sc]")
            chains.append("[mus][sc]sidechaincompress=threshold=0.04:ratio=6:attack=40:release=600[duck]")
            chains.append("[vo][duck]amix=inputs=2:normalize=0:duration=longest[mix]")
        else:
            chains.append(f"[{m}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.5,{fades}[mix]")
        last = "[mix]"
    else:
        last = "[voice]"
    chains.append(f"{last}atrim=0:{total:.2f},loudnorm=I=-16:TP=-1.5:LRA=11[out]")
    return ["ffmpeg", "-nostdin", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chains), "-map", "[out]",
            "-c:a", "aac", "-ar", "48000", "-b:a", "160k", str(out)]


def mux_command(video: Path, audio: Path, out: Path) -> list[str]:
    return ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(out)]


def add_audio(ctx: dict, scenes: list[dict], total: float, video: Path, out: Path) -> None:
    """Mezcla la pista y la une al MP4 `video` (sin audio) dejando el resultado en `out`."""
    clips = [(ctx["voice"][text], at) for text, at in placements(ctx["script"], scenes) if text in ctx["voice"]] if ctx["voice"] else []
    if not clips and not ctx["music"]:
        raise AudioError("Sin audio que mezclar.")
    track = out.with_name(out.stem + ".track.m4a")
    try:
        subprocess.run(mix_command(clips, ctx["music"], total, track), check=True, timeout=600)
        subprocess.run(mux_command(video, track, out), check=True, timeout=300)
    finally:
        track.unlink(missing_ok=True)
