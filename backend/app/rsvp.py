"""Real RSVP answers: data/rsvp/<event_id>.json = list of {id, guest, name, attending, seats, note, at, ip_hash}."""
import json
import re
import secrets
import threading
import time
import unicodedata

from .settings import RSVP_DIR

_lock = threading.Lock()


def _path(event_id: str):
    return RSVP_DIR / f"{event_id}.json" if re.fullmatch(r"[a-z0-9]{6,20}", event_id or "") else None


def items(event_id: str) -> list:
    p = _path(event_id)
    if not p or not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(event_id: str, data: list) -> None:
    p = _path(event_id)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def submit(event_id: str, *, guest: str, name: str, attending: bool, seats: int, note: str, ip_hash: str) -> dict:
    """Create the answer, or update it when that guest (or that same name, without a guest) already answered."""
    seats = max(0, min(20, int(seats))) if attending else 0
    with _lock:
        data = items(event_id)
        if guest:
            row = next((r for r in data if r.get("guest") == guest), None)
        else:
            row = next((r for r in data if not r.get("guest") and _norm(r["name"]) == _norm(name)), None)
        if row is None:
            row = {"id": secrets.token_hex(4)}
            data.append(row)
        row.update({"guest": guest, "name": name, "attending": bool(attending), "seats": seats,
                    "note": note, "at": time.time(), "ip_hash": ip_hash})
        _write(event_id, data)
        return row


def counts(event_id: str) -> dict:
    data = items(event_id)
    yes = [r for r in data if r.get("attending")]
    return {"yes": len(yes), "no": len(data) - len(yes), "seats": sum(int(r.get("seats", 0)) for r in yes)}


def delete(event_id: str) -> None:
    p = _path(event_id)
    if p:
        p.unlink(missing_ok=True)


def public_row(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "ip_hash"}
