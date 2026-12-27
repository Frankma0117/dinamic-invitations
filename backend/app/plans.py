"""Plans and credit packs (prices in COP, whole pesos). Pure data: no I/O."""

PLANS = [
    {
        "id": "gratis", "name": "Gratis", "price": 0, "max_guests": 15, "video": False, "video_mb": 0, "audio": False,
        "brand": True, "days": 30, "rsvp_panel": False, "rsvp_export": False, "custom_slug": False,
        "album": False, "album_max": 0, "notify": False, "event_video": False, "event_video_audio": False, "event_video_ia": False,
        "tagline": "Para probar tu primera invitación",
        "features": ["Hasta 15 invitados con enlace propio", "Tarjetas y plantillas del nivel Gratis", "Vigente 30 días",
                     "Conteo de confirmaciones", "Lleva la marca «Hecho con Invit»"],
    },
    {
        "id": "evento", "name": "Básico", "price": 39900, "max_guests": 100, "video": True, "video_mb": 150, "audio": True,
        "brand": False, "days": 180, "rsvp_panel": True, "rsvp_export": False, "custom_slug": True,
        "album": True, "album_max": 150, "notify": True, "event_video": True, "event_video_audio": False, "event_video_ia": False,
        "tagline": "Una invitación completa para tu celebración",
        "features": ["Hasta 100 invitados con enlace propio", "Video de hasta 150 MB y música", "Sin marca de Canix",
                     "Lista completa de confirmaciones", "Enlace personalizado", "Álbum con fotos de los invitados (hasta 150)", "Video resumen del evento", "Vigente 6 meses", "Invit IA disponible como extra aparte"],
    },
    {
        "id": "pro", "name": "Premium", "price": 69900, "max_guests": 400, "video": True, "video_mb": 600, "audio": True,
        "brand": False, "days": 365, "rsvp_panel": True, "rsvp_export": True, "custom_slug": True,
        "album": True, "album_max": 600, "notify": True, "event_video": True, "event_video_audio": True, "event_video_ia": False,
        "tagline": "Para bodas y eventos grandes",
        "features": ["Hasta 400 invitados con enlace propio", "Video de hasta 600 MB y música", "Sin marca de Canix",
                     "Lista de confirmaciones y exportación a Excel (CSV)", "Enlace personalizado", "Álbum con fotos de los invitados (hasta 600)", "Video resumen del evento con voz narrada y música", "Vigente 1 año", "Invit IA disponible como extra aparte"],
    },
]
# Add-ons: bought apart for one event, never included in a plan (`event_video_ia` is False in every plan).
# The price and the number of videos per purchase come from settings (INVIT_IA_PRICE / INVIT_IA_CREDITS).
ADDON_IA = "invit-ia"
ADDON_IA_LEGACY = "festix-ia"   # id of orders created before the rename to Invit
ADDON_IA_INFO = {
    "id": ADDON_IA, "name": "Invit IA", "tagline": "La IA anima tus fotos y narra tu video",
    "features": ["Cada foto cobra vida con un movimiento de cámara suave", "Narración con guion hecho con los datos de tu evento",
                 "Voz y música incluidas, sin necesitar el plan Premium", "Se compra aparte, por invitación (planes Básico y Premium)"],
}
PLAN_IDS = [p["id"] for p in PLANS]
PAID_IDS = [p["id"] for p in PLANS if p["price"] > 0]

_PACKS = [
    {"id": "evento-x3", "name": "Paquete 3 Básico", "plan": "evento", "qty": 3, "price": 99900},
    {"id": "pro-x3", "name": "Paquete 3 Premium", "plan": "pro", "qty": 3, "price": 179900},
    {"id": "pro-x10", "name": "Paquete 10 Premium", "plan": "pro", "qty": 10, "price": 489000},
]


def get(plan_id: str) -> dict | None:
    return next((p for p in PLANS if p["id"] == plan_id), None)


def rank(plan_id: str) -> int:
    return PLAN_IDS.index(plan_id) if plan_id in PLAN_IDS else -1


def _pack(p: dict) -> dict:
    full = get(p["plan"])["price"] * p["qty"]
    return {**p, "saving_pct": round((1 - p["price"] / full) * 100) if full else 0}


PACKS = [_pack(p) for p in _PACKS]


def pack(pack_id: str) -> dict | None:
    return next((p for p in PACKS if p["id"] == pack_id), None)


def limits(plan: dict) -> dict:
    keys = ("max_guests", "video", "video_mb", "audio", "brand", "days", "rsvp_panel", "rsvp_export", "custom_slug",
            "album", "album_max", "notify", "event_video", "event_video_audio", "event_video_ia")
    return {k: plan[k] for k in keys}
