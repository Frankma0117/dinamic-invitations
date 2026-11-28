"""Guion y spec del reel de publicidad de Festix (9x16). Puro, sin red ni navegador: lo usan build_promo.py y los tests."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "shots"
FADE = 1.3                  # igual que stage.js
AIR = 0.6
LEAD = 0.9                  # segundos desde el inicio de la escena hasta que arranca la frase
SECONDS = 6.0               # duración base de cada escena
MAX_SUB = 140               # caracteres por frase
MAX_LABEL_WORDS = 3
URL = "invitaciones.cania.app"

THEME = {"bg": "#f3ecdd", "paper": "#fbf7ee", "ink": "#1c1a15", "primary": "#2f5d50", "envelope": "#f3e6c8",
         "seal": "#c8643c", "sealInk": "#fbf7ee", "dark": False}
ACCENT = "#c8643c"

# (kind, captura, titular de la escena, frase hablada/subtítulo, [(caja, rótulo)])
PHONES = [
    ("editor-design", "Crea tu invitación", "Crea tu invitación en minutos: eliges el estilo y ves cómo queda al instante.",
     [("estilo", "Elige tu estilo"), ("vista", "Vista previa")]),
    ("rsvp", "Confirmaciones", "Tus invitados confirman con un toque, sin descargar nada.",
     [("botones", "Un toque")]),
    ("panel", "Tu panel", "Y tú ves al instante quién viene y quién no.",
     [("conteo", "Quién viene"), ("botones", "Confirmaciones")]),
    ("album", "Retos y álbum", "Los retos animan a tus invitados a subir fotos al álbum compartido.",
     [("retos", "Retos"), ("fotos", "Álbum compartido")]),
    ("print-tarjetas", "Tarjetas con QR", "Imprime tarjetas o un cartel con QR, y suben fotos sin instalar nada.",
     [("hoja", "Tarjetas con QR")]),
    ("editor-notify", "Avisos de Canix", "Canix te escribe por WhatsApp si faltan confirmaciones, 7 y 2 días antes.",
     [("switch", "Avisos activados"), ("tel", "Tu WhatsApp")]),
    ("editor-video", "Video de tu invitación", "Convierte tu invitación en video. Festix IA, un extra de pago aparte, anima tus fotos.",
     [("modos", "Extra: Festix IA"), ("generar", "Genera tu video")]),
]


def boxes() -> dict:
    return json.loads((SHOTS / "boxes.json").read_text(encoding="utf-8"))


def lines(spec: dict) -> list[str]:
    """Frases habladas, en orden, una por escena."""
    return [s["sub"] for s in spec["scenes"]]


def build_spec(durations: dict[str, float] | None = None) -> dict:
    """durations = {frase: segundos de voz}; con ellas cada escena se alarga lo que su frase necesite (need) y la boca se mueve (speak)."""
    bx = boxes()
    scenes: list[dict] = [{"kind": "hook", "title": "Tu invitación,", "accent": "viva.", "lead": 1.2, "seconds": SECONDS,
                           "sub": "Tu invitación, viva. Se abre como un sobre, suena y se comparte por WhatsApp."}]
    for shot, kicker, sub, calls in PHONES:
        scenes.append({"kind": "phone", "shot": f"promo/shots/{shot}.jpg", "kicker": kicker, "sub": sub, "lead": LEAD, "seconds": SECONDS,
                       "callouts": [{"box": bx[shot][k], "label": label} for k, label in calls]})
    scenes.append({"kind": "outro", "title": "Empieza gratis", "url": URL, "lead": 1.0, "seconds": SECONDS,
                   "sub": f"Crea tu invitación hoy en {URL}. Empieza gratis."})
    for sc in scenes:
        d = (durations or {}).get(sc["sub"])
        if d:
            sc["speak"] = round(d, 2)
            sc["need"] = round(sc["lead"] + d + AIR, 2)
    return {"promo": {"accent": ACCENT}, "theme": THEME, "scenes": scenes, "poster_at": 3.2}


def timeline(spec: dict) -> list[tuple[float, float]]:
    """(inicio, fin) de cada escena, igual que el cálculo de stage.js."""
    out, t = [], 0.0
    for sc in spec["scenes"]:
        dur = max(sc.get("seconds", 0), sc["need"] + FADE if sc.get("need") else 0)
        out.append((t, t + dur))
        t = t + dur - FADE
    return out


def total(spec: dict) -> float:
    return timeline(spec)[-1][1]
