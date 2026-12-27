"""Invitations on disk: data/events/<id>.json (config + slug + title) and data/media/<id>/ (their files).

A few dozen invitations, one administrator: plain JSON files are enough and easy to back up.
"""
import json
import re
import secrets
import shutil
import threading
import time
import unicodedata

from . import cards, plans, rsvp
from .settings import EVENTS_DIR, MEDIA_DIR, RESERVED, WEB_DIR

_lock = threading.Lock()
TEMPLATES_DIR = WEB_DIR / "plantillas"

BASE_TEMPLATES = [
    ("grado", "Fiesta de grado", "Azul noche y dorado, con birretes y destellos."),
    ("prom", "Prom botánico con video", "Crema y verde eucalipto; el video sale del sobre."),
    ("boda", "Boda elegante", "Papel crema, letra serif y corazón dibujado a mano."),
    ("quince", "Quince años", "Noche de gala: negro y dorado con brillos."),
    ("cumpleanos", "Cumpleaños infantil", "Colores pastel, globos y confeti."),
    ("babyshower", "Baby shower", "Rosa empolvado con flores en acuarela."),
    ("corporativo", "Evento corporativo", "Moderno minimalista, blanco y negro."),
    ("blanco", "En blanco", "Empieza desde cero con el tema crema."),
]
TEMPLATES = BASE_TEMPLATES + [(c[0], c[1], f"Tarjeta: {c[1].lower()}.") for c in cards.CARDS]


def slugify(text: str, fallback: str = "invitacion") -> str:
    s = unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48]
    return s or fallback


def _path(event_id: str):
    if not re.fullmatch(r"[a-z0-9]{6,20}", event_id or ""):
        return None
    return EVENTS_DIR / f"{event_id}.json"


def _write(ev: dict) -> None:
    p = EVENTS_DIR / f"{ev['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def get(event_id: str):
    p = _path(event_id)
    if not p or not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def all_events() -> list:
    out = []
    for p in EVENTS_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda e: e.get("updated_at", 0), reverse=True)


def by_slug(slug: str):
    slug = (slug or "").lower()
    return next((e for e in all_events() if e.get("slug") == slug), None)


def _free_slug(wanted: str, own_id: str = "", system: bool = False) -> str:
    base = slugify(wanted)
    if base in RESERVED:
        base += "-inv"
    elif base.startswith("demo-") and not system:       # demo-* belongs to the sample invitations
        base = "mi-" + base
    taken = {e["slug"] for e in all_events() if e["id"] != own_id}
    s, n = base, 2
    while s in taken:
        s = f"{base}-{n}"
        n += 1
    return s


def template_config(name: str) -> dict:
    p = TEMPLATES_DIR / f"{name}.json"
    if not re.fullmatch(r"[a-z]+", name or "") or not p.exists():
        p = TEMPLATES_DIR / "blanco.json"
    return json.loads(p.read_text(encoding="utf-8"))


def create(title: str, template: str, owner: str = "admin") -> dict:
    with _lock:
        now = time.time()
        ev = {
            "id": secrets.token_hex(5), "title": (title or "Nueva invitación").strip()[:120],
            "slug": _free_slug(title or template), "template": template,
            "created_at": now, "updated_at": now, "config": template_config(template), "owner": owner,
        }
        if owner == "admin":                       # the administrator has no limits and no expiry
            ev.update(plan="pro", expires_at=None)
        else:
            ev.update(plan="gratis", expires_at=now + plans.get("gratis")["days"] * 86400)
        _write(ev)
        return ev


def seed_demos() -> None:
    """One sample invitation per template (owner 'system', plan pro, no expiry), shown on the public site."""
    for key, label, _ in TEMPLATES:
        if key == "blanco":
            continue
        slug = f"demo-{key}"
        with _lock:
            old = next((e for e in all_events() if e.get("slug") == slug), None)
            if old:                                  # system demos always follow their template
                if old.get("owner") == "system":
                    cfg = template_config(key)
                    if old.get("config") != cfg:
                        old["config"] = cfg
                        old["updated_at"] = time.time()
                        _write(old)
                continue
            now = time.time()
            _write({"id": secrets.token_hex(5), "title": f"Demo: {label}", "slug": slug, "template": key,
                    "created_at": now, "updated_at": now, "config": template_config(key),
                    "owner": "system", "plan": "pro", "expires_at": None})


def owner_of(ev: dict) -> str:
    return ev.get("owner") or "admin"


def plan_of(ev: dict) -> dict:
    """Plan of an invitation. Old ones (no field) count as pro."""
    return plans.get(ev.get("plan") or "pro") or plans.get("pro")


def is_expired(ev: dict) -> bool:
    exp = ev.get("expires_at")
    return bool(exp) and exp < time.time()


def apply_plan(event_id: str, plan_id: str) -> dict:
    """Set the plan; the new period starts now, or at the current expiry when renewing the same plan."""
    plan = plans.get(plan_id)
    with _lock:
        ev = get(event_id)
        if not ev or not plan:
            raise KeyError(event_id)
        now = time.time()
        start = now
        if ev.get("plan") == plan_id and (ev.get("expires_at") or 0) > now:
            start = ev["expires_at"]
        ev["plan"] = plan_id
        ev["expires_at"] = start + plan["days"] * 86400
        ev.setdefault("plan_history", []).append({"plan": plan_id, "at": now, "expires_at": ev["expires_at"]})
        ev["updated_at"] = now
        _write(ev)
        return ev


# ---------- Invit IA add-on (credits per event) ----------
# ev["addons"]["event_video_ia"] = {"credits": videos left, "total": videos ever granted}. Missing = never bought.

def ia_state(ev: dict) -> dict:
    a = (ev.get("addons") or {}).get("event_video_ia")
    return a if isinstance(a, dict) else {"credits": 0, "total": 0}


def ia_credits(ev: dict) -> int:
    return max(0, int(ia_state(ev).get("credits") or 0))


def add_ia_credits(event_id: str, qty: int) -> dict:
    """Grant (or, with a negative qty, take away) Invit IA videos; never below 0. KeyError if the event doesn't exist."""
    with _lock:
        ev = get(event_id)
        if not ev:
            raise KeyError(event_id)
        a = dict(ia_state(ev))
        a["credits"] = max(0, ia_credits(ev) + int(qty))
        if qty > 0:
            a["total"] = int(a.get("total") or 0) + int(qty)
        ev.setdefault("addons", {})["event_video_ia"] = a
        _write(ev)
        return ev


def use_ia_credit(event_id: str) -> bool:
    """Takes one credit if there is one (atomic). False when none is left."""
    with _lock:
        ev = get(event_id)
        if not ev or ia_credits(ev) < 1:
            return False
        add = dict(ia_state(ev))
        add["credits"] = ia_credits(ev) - 1
        ev["addons"]["event_video_ia"] = add
        _write(ev)
        return True


def refund_ia_credit(event_id: str) -> None:
    with _lock:
        ev = get(event_id)
        if ev:
            add_ia = dict(ia_state(ev))
            add_ia["credits"] = ia_credits(ev) + 1
            ev.setdefault("addons", {})["event_video_ia"] = add_ia
            _write(ev)


def clean_challenges(raw) -> list:
    """Album challenges: trimmed strings, 1-80 chars, no duplicates, at most 20."""
    out: list = []
    for x in raw if isinstance(raw, list) else []:
        s = " ".join(str(x).split())[:80].strip() if isinstance(x, (str, int, float)) else ""
        if s and s not in out:
            out.append(s)
    return out[:20]


def clean_notify(raw) -> dict:
    """WhatsApp reminders: {enabled: bool, phone: 8-15 digits}. An invalid phone leaves it empty and disabled."""
    raw = raw if isinstance(raw, dict) else {}
    phone = re.sub(r"\D", "", str(raw.get("phone") or "")) if isinstance(raw.get("phone"), (str, int)) else ""
    if not 8 <= len(phone) <= 15:
        phone = ""
    return {"enabled": raw.get("enabled") is True and bool(phone), "phone": phone}


VIDEO_PHOTO_SRC = re.compile(r"/(media|album)/[a-z0-9]{6,20}/[\w.-]+|/assets/(?:[\w-]+/)*[\w.-]+")


def clean_video(raw) -> dict:
    """Event video settings: {show: bool, photos: [{src, caption}]} (at most 8 photos of this site's own files, caption <= 60 chars)."""
    raw = raw if isinstance(raw, dict) else {}
    src_list = raw.get("photos")
    if isinstance(src_list, dict):
        src_list = list(src_list.values())
    photos: list = []
    for it in src_list if isinstance(src_list, list) else []:
        if not isinstance(it, dict) or not isinstance(it.get("src"), str):
            continue
        src = it["src"].split("?")[0]
        if ".." in src or len(src) > 200 or not VIDEO_PHOTO_SRC.fullmatch(src) or any(p["src"] == src for p in photos):
            continue
        cap = it.get("caption")
        photos.append({"src": src, "caption": " ".join(cap.split())[:60] if isinstance(cap, str) else ""})
    return {"show": raw.get("show") is True, "photos": photos[:8]}


def save(event_id: str, *, config=None, title=None, slug=None) -> dict:
    with _lock:
        ev = get(event_id)
        if not ev:
            raise KeyError(event_id)
        if config is not None:
            if isinstance(config.get("album"), dict) and "challenges" in config["album"]:
                config["album"]["challenges"] = clean_challenges(config["album"]["challenges"])
            if "video" in config:
                config["video"] = clean_video(config["video"])
            if "notify" in config:
                config["notify"] = clean_notify(config["notify"])
            ev["config"] = config
        if title is not None:
            ev["title"] = str(title).strip()[:120] or ev["title"]
        if slug is not None and slugify(slug) != ev["slug"]:
            ev["slug"] = _free_slug(slug, own_id=event_id, system=owner_of(ev) == "system")
        ev["updated_at"] = time.time()
        _write(ev)
        return ev


def duplicate(event_id: str, owner: str = "admin") -> dict:
    src = get(event_id)
    if not src:
        raise KeyError(event_id)
    with _lock:
        now = time.time()
        ev = {**src, "id": secrets.token_hex(5), "title": f"{src['title']} (copia)",
              "slug": _free_slug(src["slug"] + "-copia"), "created_at": now, "updated_at": now}
        ev.pop("plan_history", None)
        ev["owner"] = owner
        if owner == "admin":
            ev.update(plan="pro", expires_at=None)
        else:                                       # a copy never inherits a paid plan
            ev.update(plan="gratis", expires_at=now + plans.get("gratis")["days"] * 86400)
        # The copy points to its own files: copy the folder and rewrite /media/<old>/ → /media/<new>/.
        old, new = MEDIA_DIR / src["id"], MEDIA_DIR / ev["id"]
        if old.exists():
            shutil.copytree(old, new)
        ev["config"] = json.loads(json.dumps(src["config"]).replace(f"/media/{src['id']}/", f"/media/{ev['id']}/"))
        _write(ev)
        return ev


def delete(event_id: str) -> None:
    with _lock:
        p = _path(event_id)
        if p and p.exists():
            p.unlink()
        rsvp.delete(event_id)
        for base in (MEDIA_DIR, MEDIA_DIR.parent / "og", MEDIA_DIR.parent / "album"):     # its files and its preview images
            folder = base / event_id
            if _path(event_id) and folder.exists() and folder.parent == base:   # never outside those folders
                shutil.rmtree(folder)


def plan_fields(ev: dict) -> dict:
    plan = plan_of(ev)
    exp = ev.get("expires_at")
    return {
        "plan": plan["id"], "plan_name": plan["name"], "expires_at": exp,
        "days_left": max(0, -(-int(exp - time.time()) // 86400)) if exp else None,
        "expired": is_expired(ev), "limits": {**plans.limits(plan), "event_video_ia": ia_credits(ev) > 0},
        "ia_credits": ia_credits(ev),
    }


def summary(ev: dict) -> dict:
    c = ev.get("config") or {}
    sec = c.get("sections") or {}
    media = sec.get("media") or {}
    cover = (c.get("meta") or {}).get("image") or ((media.get("image") or {}).get("src") if media.get("kind") == "image" else "") \
        or (media.get("video") or {}).get("poster") or ""
    return {
        "id": ev["id"], "slug": ev["slug"], "title": ev["title"], "template": ev.get("template", ""),
        "updated_at": ev.get("updated_at"), "created_at": ev.get("created_at"),
        "date": (c.get("event") or {}).get("date", ""), "time": (c.get("event") or {}).get("time", ""),
        "theme": (c.get("theme") or {}).get("preset", "crema"), "guests": len(c.get("guests") or []),
        "cover": cover if not str(cover).startswith("data:") else "",
        "owner": owner_of(ev), **plan_fields(ev), "rsvp": rsvp.counts(ev["id"]),
        "has_video": media.get("kind") == "video" and bool((media.get("video") or {}).get("src") or (media.get("video") or {}).get("url")),
    }
