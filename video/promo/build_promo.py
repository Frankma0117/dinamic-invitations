"""Arma el reel de publicidad de Festix (9x16, 1080x1920) con el mismo motor de video, sin pasar por la API de eventos.

Uso (desde la raíz del repo):  python video/promo/build_promo.py
  - Con FAL_KEY en el entorno: voz (Chris) + música, y el reel se alarga lo que la voz necesite.
  - Sin FAL_KEY: sin voz, con subtítulos grandes.
  - CHROME_PATH opcional (en Windows usa Chrome instalado). DATA_DIR opcional (caché de voz); por defecto video/promo/.cache.
Salida: video/promo/out/festix-promo-9x16.mp4 y festix-promo-poster.jpg
"""
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIDEO = HERE.parent
OUT = HERE / "out"
CHROME_WIN = "C:/Program Files/Google/Chrome/Application/chrome.exe"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    port = free_port()
    os.environ["PORT"] = str(port)
    os.environ.setdefault("DATA_DIR", str(HERE / ".cache"))
    os.environ.setdefault("WEB_ASSETS", str(VIDEO.parent / "web" / "assets"))
    sys.path.insert(0, str(VIDEO))
    sys.path.insert(0, str(HERE))
    Path(os.environ["DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    import uvicorn
    import app
    import audio
    import spec as promo

    server = uvicorn.Server(uvicorn.Config(app.app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)

    data_dir = Path(os.environ["DATA_DIR"])
    durations: dict[str, float] = {}
    files: dict[str, Path] = {}
    music = None
    if audio.fal_key():
        print("[promo] FAL_KEY presente: generando voz y música", flush=True)
        for text in promo.lines(promo.build_spec()):
            files[text], durations[text] = audio.speak(text, data_dir)
        music = audio.music_track("calido", data_dir)
    else:
        print("[promo] sin FAL_KEY: se renderiza sin voz, con subtítulos", flush=True)
    spec = promo.build_spec(durations or None)

    OUT.mkdir(exist_ok=True)
    video, poster = OUT / "festix-promo-9x16.mp4", OUT / "festix-promo-poster.jpg"
    silent = OUT / "festix-promo-9x16.silent.mp4" if files else video
    exe = os.getenv("CHROME_PATH") or (CHROME_WIN if Path(CHROME_WIN).is_file() else None)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"], executable_path=exe)
        try:
            page = br.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            last = [-1]

            def progress(frac: float) -> None:
                if int(frac * 10) != last[0]:
                    last[0] = int(frac * 10)
                    print(f"[promo] render {int(frac * 100)} %", flush=True)

            app.render_format(page, spec, "9x16", silent, poster, progress, None)
            scenes = page.evaluate("window.sceneList")
            total = page.evaluate("window.total")
        finally:
            br.close()

    if files:
        clips = [(files[sc["sub"]], s["start"] + sc["lead"]) for sc, s in zip(spec["scenes"], scenes)]
        track = OUT / "festix-promo.track.m4a"
        try:
            subprocess.run(audio.mix_command(clips, music, total, track), check=True, timeout=600)
            subprocess.run(audio.mux_command(silent, track, video), check=True, timeout=300)
        finally:
            track.unlink(missing_ok=True)
            silent.unlink(missing_ok=True)
    print(f"[promo] listo: {video} ({total:.1f} s)")


if __name__ == "__main__":
    main()
