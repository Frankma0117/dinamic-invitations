"""Capturas REALES de Festix para el reel de publicidad (datos ficticios, móvil 390x844).

Levanta el backend con una carpeta de datos temporal, crea una boda demo, toma las capturas con Chrome (Playwright)
y escribe `shots/<nombre>.jpg` + `shots/boxes.json` (cajas en fracciones 0-1 de cada captura, para los recuadros).
Uso:  python video/promo/capture.py      (CHROME_PATH opcional; en Windows usa Chrome instalado)
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SHOTS = HERE / "shots"
W, H = 390, 844
CHROME_WIN = "C:/Program Files/Google/Chrome/Application/chrome.exe"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def seed(data: Path) -> dict:
    os.environ["DATA_DIR"] = str(data)
    os.environ["WEB_DIR"] = str(ROOT / "web")
    sys.path.insert(0, str(ROOT / "backend"))
    from app import rsvp, store, users
    u = users.create("Camila Rojas", "camila@example.com", "clave-demo-2026")
    ev = store.create("Boda de Camila y Andrés", "boda", owner=u["id"])
    store.apply_plan(ev["id"], "pro")
    cfg = store.get(ev["id"])["config"]
    sec = cfg["sections"]
    sec["header"].update({"title": "Nos casamos", "names": "Camila & Andrés"})
    sec["closing"]["signature"] = "Camila & Andrés"
    cfg["opening"]["seal"] = {"type": "initials", "text": "C&A"}
    cfg["event"].update({"date": "2027-02-06", "venue": "Hacienda Los Almendros"})
    cfg["guests"] = [
        {"name": n, "slug": s, "seats": k} for n, s, k in [
            ("Familia Rojas", "familia-rojas", 4), ("Laura Gómez", "laura-gomez", 2), ("Tío Mauricio", "tio-mauricio", 2),
            ("Daniela Pardo", "daniela-pardo", 1), ("Sebastián y Ana", "sebastian-y-ana", 2), ("Abuela Rosa", "abuela-rosa", 1)]]
    cfg["album"] = {"enabled": True, "challenges": ["Selfie con los novios", "Brindis con tres personas", "La mejor pose de baile"]}
    sec["rsvp"].update({"enabled": True, "phone": "573000000000", "twoButtons": True})
    cfg["notify"] = {"enabled": True, "phone": "573000000000"}
    store.save(ev["id"], config=cfg)
    answers = [("familia-rojas", "Familia Rojas", True, 4), ("laura-gomez", "Laura Gómez", True, 2), ("tio-mauricio", "Tío Mauricio", False, 0),
               ("daniela-pardo", "Daniela Pardo", True, 1)]
    for g, n, a, s in answers:
        rsvp.submit(ev["id"], guest=g, name=n, attending=a, seats=s, note="", ip_hash="demo")
    return {"id": ev["id"], "slug": store.get(ev["id"])["slug"]}


def start_server(data: Path, port: int) -> subprocess.Popen:
    env = {**os.environ, "DATA_DIR": str(data), "WEB_DIR": str(ROOT / "web"), "PYTHONPATH": str(ROOT / "backend")}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                         cwd=ROOT / "backend", env=env)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1)
            return p
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    p.kill()
    raise RuntimeError("El backend no arrancó")


def main() -> None:
    from playwright.sync_api import sync_playwright
    SHOTS.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="festix-promo-"))
    data = tmp / "data"
    data.mkdir()
    ev = seed(data)
    port = free_port()
    srv = start_server(data, port)
    base = f"http://127.0.0.1:{port}"
    boxes: dict[str, dict] = {}
    exe = os.getenv("CHROME_PATH") or (CHROME_WIN if Path(CHROME_WIN).is_file() else None)
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path=exe)
            ctx = br.new_context(viewport={"width": W, "height": H}, device_scale_factor=2, locale="es-CO", timezone_id="America/Bogota",
                                 has_touch=True, is_mobile=True)
            pg = ctx.new_page()

            def rel(name: str, key: str, *sels: str) -> None:
                """Guarda la caja del primer elemento que exista (fracciones de la captura) para los recuadros del reel."""
                for sel in sels:
                    loc = pg.locator(sel)
                    if loc.count():
                        b = loc.first.bounding_box(timeout=2000)
                        if b:
                            boxes.setdefault(name, {})[key] = [round(max(0, b["x"]) / W, 4), round(max(0, b["y"]) / H, 4),
                                                               round(min(b["width"], W) / W, 4), round(min(b["height"], H) / H, 4)]
                            return
                print(f"[capture] sin caja: {name}/{key}")

            def shot(name: str) -> None:
                pg.screenshot(path=str(SHOTS / f"{name}.jpg"), type="jpeg", quality=90)

            # --- fotos del álbum (las de las plantillas) por la API pública ---
            fotos = ROOT / "web" / "assets" / "fotos"
            for f, who, ch in [("brindis", "Laura", "Brindis con tres personas"), ("mesa", "Daniela", ""), ("globos", "Sebastián", ""),
                               ("pastel", "Tío Mauricio", ""), ("confeti", "Ana", "La mejor pose de baile"), ("carpa", "Familia Rojas", "")]:
                req = urllib.request.Request(f"{base}/api/i/{ev['slug']}/album?name={urllib.request.quote(who)}&challenge={urllib.request.quote(ch)}",
                                             data=(fotos / f"{f}.jpg").read_bytes(), method="POST", headers={"Content-Type": "image/jpeg"})
                urllib.request.urlopen(req, timeout=30).read()

            # --- invitación pública: sobre cerrado y confirmación ---
            pg.goto(f"{base}/{ev['slug']}/laura-gomez/", wait_until="networkidle")
            pg.wait_for_timeout(2500)
            pg.locator("#s-rsvp").first.wait_for(state="attached") if False else None
            pg.locator(".env-wrap").first.click()
            pg.wait_for_timeout(6000)
            pg.locator("#s-rsvp").scroll_into_view_if_needed()
            pg.wait_for_timeout(1500)
            shot("rsvp")
            rel("rsvp", "botones", "#s-rsvp .btn-row")
            rel("rsvp", "seccion", "#s-rsvp")

            # --- álbum público con retos ---
            pg.goto(f"{base}/{ev['slug']}/laura-gomez/?album=1", wait_until="networkidle")
            pg.wait_for_timeout(3000)
            shot("album")
            rel("album", "retos", ".retos")
            rel("album", "fotos", ".album-grid")

            # --- sesión y panel ---
            r = pg.request.post(f"{base}/api/login", data={"email": "camila@example.com", "password": "clave-demo-2026"})
            assert r.ok, r.status
            pg.goto(f"{base}/panel", wait_until="networkidle")
            pg.wait_for_timeout(1500)
            shot("panel")
            boxes.setdefault("panel", {})["conteo"] = [0.06, 0.685, 0.24, 0.045]   # línea "✓ 3  ✕ 1" bajo la tarjeta
            rel("panel", "botones", "text=Confirmaciones")
            rel("panel", "tarjeta", ".card, article")

            # --- editor (móvil) ---
            pg.goto(f"{base}/panel/editar/{ev['id']}", wait_until="networkidle")
            pg.wait_for_timeout(2500)
            shot("editor-design")
            rel("editor-design", "estilo", ".card")
            rel("editor-design", "vista", "text=Vista previa")
            pg.locator("#tabs .tab", has_text="Compartir").first.click()
            pg.wait_for_timeout(1500)
            pg.evaluate("el => el.scrollIntoView({block: 'center'})", pg.get_by_text("Con voz narrada").first.element_handle())
            pg.wait_for_timeout(1500)
            shot("editor-video")
            rel("editor-video", "modos", "button:has-text('Modo IA')")
            rel("editor-video", "audio", "label:has-text('Con voz narrada')")
            rel("editor-video", "generar", "button:has-text('Generar video')")
            card = pg.locator(".card", has_text="Avisos por WhatsApp").first
            pg.evaluate("el => el.scrollIntoView({block: 'start'})", card.element_handle())
            pg.wait_for_timeout(1500)
            shot("editor-notify")
            rel("editor-notify", "tel", "input[type=tel]")
            rel("editor-notify", "switch", ".card:has-text('Avisos por WhatsApp') .switch")
            rel("editor-notify", "nota", ".card:has-text('Avisos por WhatsApp') .hint")
            # --- impresión ---
            for pieza in ("cartel", "tarjetas"):
                pg.goto(f"{base}/panel/imprimir/{ev['id']}?pieza={pieza}", wait_until="networkidle")
                pg.wait_for_timeout(2500)
                shot(f"print-{pieza}")
                rel(f"print-{pieza}", "hoja", ".sheet")
            (SHOTS / "boxes.json").write_text(json.dumps(boxes, ensure_ascii=False, indent=1), encoding="utf-8")
            print("capturas listas:", sorted(p.name for p in SHOTS.glob("*.jpg")))
            br.close()
    finally:
        srv.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
