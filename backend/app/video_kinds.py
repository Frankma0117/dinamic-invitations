"""Structure by event type: one data module for the event video (scenes, photos, tone) and the printable cards (texts).

Every template of `store.TEMPLATES` maps to one structure (`KIND_OF_TEMPLATE`); anything unknown falls back to `default`,
which keeps the original behaviour (cover, all the photos, one date scene, closing). Documented in docs/VIDEO-ESTRUCTURA.md.

Scene kinds (the stage in video/stage/stage.js draws each one):
  cover      portada: título, nombres, fecha y lugar
  photo      una foto (cada foto es una escena); `titles` = lista de fotos recomendadas para ese tramo (una por foto)
  countdown  cuenta regresiva (solo si la fecha es futura)
  details    lugar y hora (fecha, hora, lugar, dirección)
  date       cuenta regresiva + lugar y hora en una sola escena (estructura `default`)
  program    programa/itinerario (solo si la invitación tiene itinerario)
  dress      vestimenta (solo si hay indicaciones o colores)
  closing    cierre con el sobre (mascota quieta) y la invitación a confirmar
A scene without data is skipped; photo scenes only exist for the photos that are available.
"""

MAX_PHOTOS = 8
OWN_PHOTO_LIMIT = MAX_PHOTOS

# Spoken/visible tone of each type: 4 lines for the photos (real, generic phrases; the data lines come from the event itself).
TONES = {
    "calido": ["Momentos que queremos compartir contigo.", "Recuerdos que hacen especial este día.",
               "Gracias por ser parte de esta historia.", "Cada imagen guarda un pedacito de esta celebración."],
    "romantico": ["Una historia que se escribe de a dos.", "Cada día a tu lado vale la pena.",
                  "Gracias por acompañarnos en este camino.", "Los mejores momentos son los que compartimos contigo."],
    "festivo": ["Una fiesta para recordar.", "Los mejores momentos se viven en compañía.",
                "Gracias por ser parte de esta alegría.", "Cada foto cuenta un pedacito de la fiesta."],
    "tierno": ["Una espera llena de cariño.", "Cada detalle se hace con mucho amor.",
               "Gracias por acompañarnos en este momento tan especial.", "Los recuerdos más bonitos empiezan aquí."],
    "orgulloso": ["Un logro que celebramos juntos.", "Detrás de cada meta hay mucho esfuerzo.",
                  "Gracias por ser parte de este camino.", "Cada etapa deja grandes recuerdos."],
    "formal": ["Un espacio para compartir y conectar.", "Un encuentro pensado para ti.",
               "Gracias por ser parte de este evento.", "Contar contigo hace la diferencia."],
}


def _scene(kind: str, role: str, seconds: float = 0.0, titles: list | None = None) -> dict:
    s = {"kind": kind, "role": role, "seconds": seconds}
    if titles is not None:
        s["titles"] = titles
    return s


COVER = _scene("cover", "portada", 8.5)
COUNTDOWN = _scene("countdown", "cuenta regresiva", 7.0)
DETAILS = _scene("details", "detalles", 8.5)
PROGRAM = _scene("program", "programa", 9.0)
DRESS = _scene("dress", "vestimenta", 7.5)
CLOSING = _scene("closing", "cierre y confirmación", 8.0)


def _photos(role: str, *titles: str) -> dict:
    return _scene("photo", role, 5.5, list(titles))


# `invite`: how the cover line says what is celebrated; `closing`: last spoken line.
KINDS = {
    "boda": {
        "label": "Boda", "tone": "romantico",
        "scenes": [COVER, _photos("historia", "Los novios", "Nuestra historia", "Nuestra historia"), COUNTDOWN,
                   _photos("momentos", "Un momento especial", "Familia y amigos"), DETAILS, PROGRAM, DRESS, CLOSING],
        "invite": "Te invitamos a celebrar nuestra boda",
        "closing": "Confirma tu asistencia desde la invitación. Será un honor contar contigo.",
        "print": {"album_lead": "Escanea el código y comparte las fotos de la boda", "invite_caption": "Escanea para ver tu invitación a la boda",
                  "retos": ["Foto con los novios", "Un brindis por los novios", "Foto con la mesa más divertida"]},
    },
    "quince": {
        "label": "Quince años", "tone": "calido",
        "scenes": [COVER, _photos("protagonista", "La quinceañera", "Su vestido", "Con su familia"), COUNTDOWN,
                   _photos("recuerdos", "Un recuerdo de niña", "Con sus amigas"), DETAILS, PROGRAM, DRESS, CLOSING],
        "invite": "Te invitamos a celebrar unos quince años muy especiales",
        "closing": "Confirma tu asistencia desde la invitación. ¡Te esperamos para celebrar!",
        "print": {"album_lead": "Escanea el código y comparte las fotos de los quince años", "invite_caption": "Escanea para ver tu invitación a los quince años",
                  "retos": ["Foto con la quinceañera", "La mejor pose del vals", "Selfie con tus amigas"]},
    },
    "cumpleanos": {
        "label": "Cumpleaños", "tone": "festivo",
        "scenes": [COVER, _photos("festejado", "El festejado", "Con la familia", "Sus mejores momentos"), COUNTDOWN, DETAILS, PROGRAM,
                   _photos("fiesta", "Una foto de otras fiestas"), CLOSING],
        "invite": "Te invitamos a celebrar un cumpleaños muy especial",
        "closing": "Confirma tu asistencia desde la invitación. ¡Va a ser una gran fiesta!",
        "print": {"album_lead": "Escanea el código y comparte las fotos del cumpleaños", "invite_caption": "Escanea para ver tu invitación al cumpleaños",
                  "retos": ["Foto con el festejado", "La mejor cara soplando las velas", "Selfie con los globos"]},
    },
    "babyshower": {
        "label": "Baby shower", "tone": "tierno",
        "scenes": [COVER, _photos("futuros_papas", "Los futuros papás", "La dulce espera", "Con la familia"), COUNTDOWN, DETAILS, PROGRAM, DRESS, CLOSING],
        "invite": "Te invitamos a celebrar la llegada de un nuevo integrante",
        "closing": "Confirma tu asistencia desde la invitación. Compartir este momento contigo nos hará muy felices.",
        "print": {"album_lead": "Escanea el código y comparte las fotos del baby shower", "invite_caption": "Escanea para ver tu invitación al baby shower",
                  "retos": ["Foto con los futuros papás", "Un deseo para el bebé", "Foto con la barriguita"]},
    },
    "graduacion": {
        "label": "Graduación", "tone": "orgulloso",
        "scenes": [COVER, _photos("graduado", "Quien se gradúa", "Con su familia", "Con sus compañeros"), COUNTDOWN, DETAILS, PROGRAM, DRESS,
                   _photos("recuerdos", "Un recuerdo de estos años"), CLOSING],
        "invite": "Te invitamos a celebrar una graduación muy esperada",
        "closing": "Confirma tu asistencia desde la invitación. ¡Te esperamos para celebrar este logro!",
        "print": {"album_lead": "Escanea el código y comparte las fotos de la graduación", "invite_caption": "Escanea para ver tu invitación a la graduación",
                  "retos": ["Foto con quien se gradúa", "Lanzando el birrete", "Selfie con tus compañeros"]},
    },
    "corporativo": {
        "label": "Evento corporativo", "tone": "formal",
        "scenes": [COVER, COUNTDOWN, DETAILS, PROGRAM, _photos("equipo", "El equipo", "El lugar"), DRESS, CLOSING],
        "invite": "Tenemos el gusto de invitarte a nuestro evento",
        "closing": "Confirma tu asistencia desde la invitación. Será un gusto contar contigo.",
        "print": {"album_lead": "Escanea el código y comparte las fotos del evento", "invite_caption": "Escanea para ver tu invitación al evento",
                  "retos": ["Foto con tu equipo", "Selfie con un colega nuevo", "El mejor momento del evento"]},
    },
    "default": {
        "label": "Evento", "tone": "calido",
        "scenes": [COVER, _photos("fotos", *["Un momento especial"] * MAX_PHOTOS), _scene("date", "cuenta regresiva y detalles", 8.0), CLOSING],
        "invite": "Te invitamos a celebrar con nosotros",
        "closing": "Confirma tu asistencia desde la invitación. ¡Te esperamos!",
        "print": {"album_lead": "Escanea el código y comparte las fotos de la fiesta", "invite_caption": "Escanea para ver tu invitación", "retos": []},
    },
}

# Every template of store.TEMPLATES (a test checks it).
KIND_OF_TEMPLATE = {
    "boda": "boda", "quince": "quince", "cumpleanos": "cumpleanos", "babyshower": "babyshower",
    "grado": "graduacion", "prom": "graduacion", "corporativo": "corporativo", "blanco": "default",
}
from .cards import CARDS as _CARDS  # noqa: E402  (greeting cards use the default structure)
KIND_OF_TEMPLATE.update({c[0]: "default" for c in _CARDS})


def kind_key(template: str | None) -> str:
    return KIND_OF_TEMPLATE.get(template or "", "default")


def get(template: str | None) -> dict:
    return KINDS[kind_key(template)]


def photo_titles(template: str | None) -> list[str]:
    """Suggested title of each recommended photo, in order ("Foto 1: Los novios")."""
    return [t for s in get(template)["scenes"] if s["kind"] == "photo" for t in s["titles"]][:MAX_PHOTOS]


def recommended_photos(template: str | None) -> int:
    return len(photo_titles(template))


def plan_scenes(template: str | None, *, n_photos: int, countdown: bool, details: bool, program: bool, dress: bool) -> list[dict]:
    """Ordered scenes for one event: [{kind, role, seconds, photo?}]. Scenes without data are dropped and the photos are handed
    out in order (first tramo first); photos beyond the recommended count go to the last photo tramo."""
    base = get(template)["scenes"]
    groups = [s for s in base if s["kind"] == "photo"]
    counts = [0] * len(groups)
    left = max(0, min(n_photos, MAX_PHOTOS))
    for i, g in enumerate(groups):
        counts[i] = min(len(g["titles"]), left)
        left -= counts[i]
    if left and groups:
        counts[-1] += left
    has = {"countdown": countdown, "details": details, "program": program, "dress": dress,
           "date": countdown or details, "cover": True, "closing": True}
    out, gi, next_photo = [], 0, 0
    for s in base:
        if s["kind"] == "photo":
            for _ in range(counts[gi]):
                out.append({"kind": "photo", "role": s["role"], "seconds": s["seconds"], "photo": next_photo})
                next_photo += 1
            gi += 1
        elif has.get(s["kind"]):
            out.append({"kind": s["kind"], "role": s["role"], "seconds": s["seconds"]})
    return out


def describe(template: str | None) -> dict:
    """What the editor and the print page need (JSON-safe)."""
    k = get(template)
    return {
        "key": kind_key(template), "label": k["label"], "tone": k["tone"],
        "photo_titles": photo_titles(template), "recommended_photos": recommended_photos(template),
        "scenes": [{"kind": s["kind"], "role": s["role"], **({"photos": len(s["titles"])} if s["kind"] == "photo" else {})} for s in k["scenes"]],
        "print": print_texts(template),
    }


def print_texts(template: str | None) -> dict:
    """Texts of the printable cards for this type (same wording as before for `default`)."""
    p = get(template)["print"]
    return {"album_kicker": "Álbum de fotos", "album_lead": p["album_lead"], "card_foot": "Súbela al álbum",
            "invite_caption": p["invite_caption"], "retos": list(p["retos"])}
