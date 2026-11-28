"""WhatsApp reminders to the event owner through Canix: 7 and 2 days before the event, only if guests haven't answered.

State in data/reminders.json = {event_id: [7, 2]} (days already sent; never resent). The Canix key is never logged.
"""
import asyncio
import json
import logging
import threading
import urllib.error
import urllib.request
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import auth, rsvp, store
from .settings import BASE_URL, CANIX_KEY, CANIX_URL, REMINDERS_FILE

log = logging.getLogger("reminders")
TZ = ZoneInfo("America/Bogota")
DAYS = (7, 2)
_lock = threading.Lock()
_blocked_day: date | None = None        # Canix said 403/429: no more tries today


def today() -> date:
    return datetime.now(TZ).date()


def due(ev: dict, today: date) -> int | None:
    """7 or 2 when the event is exactly that many days away (America/Bogota dates), else None."""
    raw = ((ev.get("config") or {}).get("event") or {}).get("date")
    try:
        d = date.fromisoformat(str(raw)[:10])
    except (TypeError, ValueError):
        return None
    left = (d - today).days
    return left if left in DAYS else None


def _guests(ev: dict) -> list:
    guests = (ev.get("config") or {}).get("guests") or []
    guests = list(guests.values()) if isinstance(guests, dict) else guests
    return [g for g in guests if isinstance(g, dict) and str(g.get("name") or "").strip()]


def stats(ev: dict) -> tuple[int, list]:
    """(guests in total, names without an answer). Matches by guest slug or normalized name, like rsvp.py."""
    rows = rsvp.items(ev["id"])
    slugs = {r.get("guest") for r in rows if r.get("guest")}
    names = {rsvp._norm(str(r.get("name") or "")) for r in rows}
    guests = _guests(ev)
    waiting = [str(g["name"]).strip() for g in guests
               if not (g.get("slug") and g["slug"] in slugs) and rsvp._norm(str(g["name"])) not in names]
    return len(guests), waiting


def pending(ev: dict) -> list:
    return stats(ev)[1]


def message(ev: dict, days: int) -> tuple[str, str]:
    total, waiting = stats(ev)
    name = (ev.get("title") or "tu evento").strip()
    shown = ", ".join(waiting[:10]) + (f" y {len(waiting) - 10} más" if len(waiting) > 10 else "")
    when = f"Faltan {days} días" if days != 1 else "Falta 1 día"
    text = (f"{when} para {name}. Han confirmado {total - len(waiting)} de {total}; "
            f"{len(waiting)} {'sigue' if len(waiting) == 1 else 'siguen'} sin responder.\n"
            f"Pendientes: {shown}.\nPanel: {BASE_URL}/panel/editar/{ev['id']}")
    return f"Faltan {days} días: {name}"[:120], text[:1500]


def configured() -> bool:
    return bool(CANIX_URL and CANIX_KEY)


def send(phone: str, title: str, text: str) -> str:
    """POST to Canix. Returns 'ok' (201), 'blocked' (403/429: don't retry today) or 'error'."""
    body = json.dumps({"title": title[:120], "text": text[:1500], "to": phone}).encode()
    req = urllib.request.Request(f"{CANIX_URL}/api/v1/messages", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {CANIX_KEY}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return "ok" if r.status == 201 else "error"
    except urllib.error.HTTPError as e:
        return "blocked" if e.code in (403, 429) else "error"
    except Exception:
        return "error"


def sent_state() -> dict:
    try:
        d = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mark_sent(event_id: str, days: int) -> None:
    with _lock:
        d = sent_state()
        got = d.get(event_id) if isinstance(d.get(event_id), list) else []
        if days not in got:
            d[event_id] = sorted(got + [days], reverse=True)
        tmp = REMINDERS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(REMINDERS_FILE)


def notify_cfg(ev: dict) -> dict:
    return store.clean_notify((ev.get("config") or {}).get("notify"))


def run_once(now: date | None = None) -> int:
    """One pass over all events. Returns how many reminders were sent. Never raises."""
    global _blocked_day
    now = now or today()
    sent = 0
    if not configured() or _blocked_day == now:
        return 0
    try:
        events = store.all_events()
    except Exception:
        log.exception("reminders: listing events failed")
        return 0
    state = sent_state()
    for ev in events:
        try:
            cfg = notify_cfg(ev)
            days = due(ev, now)
            if (days is None or not cfg["enabled"] or not store.plan_of(ev).get("notify")
                    or store.is_expired(ev) or days in (state.get(ev["id"]) or [])):
                continue
            if not pending(ev):
                continue
            result = send(cfg["phone"], *message(ev, days))
            if result == "ok":
                mark_sent(ev["id"], days)
                sent += 1
            elif result == "blocked":
                _blocked_day = now
                log.warning("reminders: Canix refused (403/429); no more tries today")
                break
            else:
                log.warning("reminders: send failed for event %s", ev["id"])
        except Exception:
            log.exception("reminders: event %s failed", ev.get("id"))
    return sent


async def loop(first_delay: float = 60, every: float = 3600) -> None:
    await asyncio.sleep(first_delay)
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            log.exception("reminders: pass failed")
        await asyncio.sleep(every)


def send_test(ev: dict) -> tuple[bool, str]:
    """Test notice for the owner (rate limit: once per 10 min per event). Returns (ok, message)."""
    cfg = notify_cfg(ev)
    if not configured():
        return False, "Los avisos por WhatsApp no están disponibles en este momento."
    if not cfg["phone"]:
        return False, "Escribe y guarda un número de WhatsApp primero."
    if not auth.rate_hit("notify_test", ev["id"], 1, 600):
        return False, "Ya enviaste un aviso de prueba hace poco. Intenta de nuevo en unos minutos."
    res = send(cfg["phone"], "Aviso de prueba",
               f"Este es un aviso de prueba de {ev.get('title') or 'tu evento'}. "
               "Así recibirás los avisos de confirmaciones pendientes.")
    if res == "ok":
        return True, "Aviso enviado. Revisa tu WhatsApp."
    return False, "No se pudo enviar el aviso. Intenta más tarde."
