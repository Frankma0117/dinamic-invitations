"""Template catalog: categories and levels (gratis | evento | pro). Defaults come from cards.py / store.TEMPLATES;
the administrator's changes live in data/catalog.json. Only the admin routes write it."""
import json
import re
import threading

from . import cards, plans
from .settings import DATA_DIR

FILE = DATA_DIR / "catalog.json"
_lock = threading.Lock()


def _base() -> list[tuple]:
    """(key, label, description, category, tier) of every built-in template."""
    from . import store
    out = []
    for key, label, desc in store.BASE_TEMPLATES:
        cat, tier = cards.EVENT_TEMPLATES.get(key, ("eventos", "gratis"))
        out.append((key, label, desc, cat, tier))
    for c in cards.CARDS:
        out.append((c[0], c[1], f"Tarjeta: {c[1].lower()}.", c[2], c[3]))
    return out


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def categories() -> list[dict]:
    d = _load()
    cats = d.get("categories") or [dict(c) for c in cards.CATEGORIES]
    return [{"id": str(c["id"]), "name": str(c["name"])} for c in cats]


def entries(include_hidden: bool = False) -> list[dict]:
    """Every template with its category, level and visibility, in category order."""
    d = _load()
    over = d.get("templates") or {}
    cat_ids = [c["id"] for c in categories()]
    out = []
    for key, label, desc, cat, tier in _base():
        o = over.get(key) or {}
        cat = o.get("category", cat)
        if cat not in cat_ids:
            cat = cat_ids[0] if cat_ids else "eventos"
        tier = o.get("tier", tier)
        e = {"id": key, "label": label, "description": desc, "category": cat,
             "tier": tier if tier in plans.PLAN_IDS else "gratis", "enabled": bool(o.get("enabled", True))}
        if e["enabled"] or include_hidden:
            out.append(e)
    out.sort(key=lambda e: cat_ids.index(e["category"]))
    return out


def tier_of(key: str) -> str:
    for e in entries(include_hidden=True):
        if e["id"] == key:
            return e["tier"]
    return "gratis"


def is_enabled(key: str) -> bool:
    return any(e["id"] == key for e in entries())


def update(body: dict) -> None:
    """Apply an admin edit: `categories` (full ordered list) and/or `templates` ({key: {tier, category, enabled}})."""
    with _lock:
        d = _load()
        if isinstance(body.get("categories"), list):
            cats, seen = [], set()
            for c in body["categories"]:
                name = str(c.get("name", "")).strip()[:50]
                cid = re.sub(r"[^a-z0-9]", "", str(c.get("id", "")).lower())[:20] or re.sub(r"[^a-z]", "", name.lower())[:12]
                if not name or not cid or cid in seen:
                    continue
                seen.add(cid)
                cats.append({"id": cid, "name": name})
            if not cats:
                raise ValueError("Debe quedar al menos una categoría")
            d["categories"] = cats
        if isinstance(body.get("templates"), dict):
            known = {b[0] for b in _base()}
            over = d.setdefault("templates", {})
            for key, v in body["templates"].items():
                if key not in known or not isinstance(v, dict):
                    continue
                o = over.setdefault(key, {})
                if v.get("tier") in plans.PLAN_IDS:
                    o["tier"] = v["tier"]
                if isinstance(v.get("category"), str):
                    o["category"] = v["category"]
                if "enabled" in v:
                    o["enabled"] = bool(v["enabled"])
        _save(d)
