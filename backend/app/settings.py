"""Settings from the environment (.env in the server). Everything has a sensible default for running locally."""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
WEB_DIR = Path(os.getenv("WEB_DIR", ROOT / "web"))
BASE_URL = os.getenv("BASE_URL", "http://localhost:5700").rstrip("/")

EVENTS_DIR = DATA_DIR / "events"
MEDIA_DIR = DATA_DIR / "media"
TMP_DIR = DATA_DIR / "tmp"
USERS_DIR = DATA_DIR / "users"
ORDERS_DIR = DATA_DIR / "orders"
RSVP_DIR = DATA_DIR / "rsvp"
ALBUM_DIR = DATA_DIR / "album"
VIDEOS_DIR = DATA_DIR / "videos"

FFMPEG = os.getenv("FFMPEG", "ffmpeg")
FFPROBE = os.getenv("FFPROBE", "ffprobe")
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "14"))
MAX_UPLOAD_MB = {"image": 25, "audio": 40, "video": 600}
CHUNK_MAX = 4 * 1024 * 1024 + 1024          # the host nginx accepts 5 MB per request: files travel in 4 MB pieces

# First path segment of an invitation (/<slug>/) can't be one of these.
RESERVED = {"api", "panel", "css", "js", "assets", "media", "album", "plantillas", "healthz", "favicon.ico", "robots.txt", "_preview", "admin", "login", "og",
            "planes", "precios", "registro", "sitemap.xml", "demo", "landing", "ayuda", "terminos", "privacidad", "contacto", "pago", "pagos"}

# Payments (all optional: without Wompi keys the checkout falls back to a manual payment through WhatsApp).
WOMPI_PUBLIC_KEY = os.getenv("WOMPI_PUBLIC_KEY", "")
WOMPI_INTEGRITY_SECRET = os.getenv("WOMPI_INTEGRITY_SECRET", "")
WOMPI_EVENTS_SECRET = os.getenv("WOMPI_EVENTS_SECRET", "")
WOMPI_ENV = os.getenv("WOMPI_ENV", "sandbox")          # sandbox | production
PAY_WHATSAPP = re.sub(r"\D", "", os.getenv("PAY_WHATSAPP", ""))   # owner's number for manual payments (digits only)

# WhatsApp reminders to the event owner through Canix (optional: without both the job does nothing).
CANIX_URL = os.getenv("CANIX_URL", "").rstrip("/")
CANIX_KEY = os.getenv("CANIX_KEY", "")
REMINDERS_FILE = DATA_DIR / "reminders.json"

# Event video service (side container that renders with Chromium + ffmpeg).
VIDEO_URL = os.getenv("VIDEO_URL", "http://video:8001").rstrip("/")
FAL_KEY = os.getenv("FAL_KEY", "")     # only used to know whether narrated audio is available; the video service holds the real use

for d in (EVENTS_DIR, MEDIA_DIR, TMP_DIR, USERS_DIR, ORDERS_DIR, RSVP_DIR, ALBUM_DIR, VIDEOS_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _int_env(name: str, default: int, lo: int, hi: int, legacy: str = "") -> int:
    try:
        return min(hi, max(lo, int(os.getenv(name, "") or (os.getenv(legacy, "") if legacy else "") or default)))
    except ValueError:
        return default


# "Invit IA" add-on (AI video mode), sold per event apart from the plans: price in COP and videos per purchase.
IA_PRICE = _int_env("INVIT_IA_PRICE", 29900, 1000, 10_000_000, "FESTIX_IA_PRICE")
IA_CREDITS = _int_env("INVIT_IA_CREDITS", 2, 1, 50, "FESTIX_IA_CREDITS")
# OpenAI-compatible LLM that writes the narration of AI-mode videos (all three needed; without them the template script is used).
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "").rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "")
