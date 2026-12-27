"""Orders and payments: data/orders/<id>.json. Wompi checkout + webhook, or manual payment confirmed by the admin."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from urllib.parse import quote, urlencode

from . import plans, store, users
from .errors import ApiError
from .settings import (BASE_URL, IA_CREDITS, IA_PRICE, ORDERS_DIR, PAY_WHATSAPP, WOMPI_ENV, WOMPI_EVENTS_SECRET, WOMPI_INTEGRITY_SECRET,
                       WOMPI_PUBLIC_KEY)

_lock = threading.RLock()
CURRENCY = "COP"


def wompi_enabled() -> bool:
    return bool(WOMPI_PUBLIC_KEY and WOMPI_INTEGRITY_SECRET and WOMPI_EVENTS_SECRET)


def _path(order_id: str):
    return ORDERS_DIR / f"{order_id}.json" if re.fullmatch(r"[a-z0-9]{6,24}", order_id or "") else None


def _write(o: dict) -> None:
    p = ORDERS_DIR / f"{o['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def get(order_id: str):
    p = _path(order_id)
    if not p or not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def all_orders() -> list:
    out = []
    for p in ORDERS_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda o: o.get("created_at", 0), reverse=True)


def item_info(item: str) -> dict | None:
    """{'kind': 'plan'|'pack'|'addon', 'plan': plan id, 'qty': n, 'price': COP, 'name': ...} for a purchasable item.
    The add-on 'invit-ia' (AI video, per event): qty = videos granted to the event, price from settings."""
    if item in (plans.ADDON_IA, plans.ADDON_IA_LEGACY):
        return {"kind": "addon", "plan": "", "qty": IA_CREDITS, "price": IA_PRICE, "name": f"Invit IA ({IA_CREDITS} videos)"}
    if item in plans.PAID_IDS:
        p = plans.get(item)
        return {"kind": "plan", "plan": item, "qty": 1, "price": p["price"], "name": f"Plan {p['name']}"}
    pk = plans.pack(item)
    if pk:
        return {"kind": "pack", "plan": pk["plan"], "qty": pk["qty"], "price": pk["price"], "name": pk["name"]}
    return None


def create_order(user: dict, item: str, event_id: str | None) -> dict:
    info = item_info(item)
    if not info:
        raise ApiError(400, "Ese plan o paquete no existe", "invalid_item")
    if info["kind"] == "addon" and not event_id:
        raise ApiError(400, "Invit IA se compra para una invitación en particular", "invalid_item")
    if event_id:
        ev = store.get(event_id)
        if info["kind"] == "pack" or not ev or store.owner_of(ev) != user["id"]:
            raise ApiError(404, "No existe esa invitación", "not_found")
        if info["kind"] == "addon" and not store.plan_of(ev).get("event_video"):
            raise ApiError(403, "Invit IA está disponible para invitaciones con plan Básico o Premium.", "plan")
    o = {"id": secrets.token_hex(8), "user": user["id"], "item": item, "event_id": event_id or "",
         "amount": info["price"], "currency": CURRENCY, "status": "pending",
         "provider": "wompi" if wompi_enabled() else "manual", "reference": "", "created_at": time.time(), "paid_at": None}
    o["reference"] = o["id"]
    _write(o)
    return o


def wompi_url(o: dict) -> str:
    cents = str(o["amount"] * 100)
    sig = hashlib.sha256(f"{o['reference']}{cents}{CURRENCY}{WOMPI_INTEGRITY_SECRET}".encode()).hexdigest()
    q = urlencode({"public-key": WOMPI_PUBLIC_KEY, "currency": CURRENCY, "amount-in-cents": cents,
                   "reference": o["reference"], "signature:integrity": sig,
                   "redirect-url": f"{BASE_URL}/panel?pago={o['id']}"}, quote_via=quote)
    return f"https://checkout.wompi.co/p/?{q}"


def whatsapp_url(o: dict, user: dict) -> str:
    if not PAY_WHATSAPP:
        return ""
    info = item_info(o["item"]) or {}
    money = f"{o['amount']:,}".replace(",", ".")
    text = f"Quiero pagar la orden {o['id']} ({info.get('name', o['item'])}, ${money} COP) de {user['name']} ({user['email']})."
    return f"https://wa.me/{PAY_WHATSAPP}?text={quote(text)}"


def _credit(order: dict) -> None:
    info = item_info(order["item"])
    if info["kind"] == "addon":                       # credits go straight to the event, not to the wallet
        if order.get("event_id") and store.get(order["event_id"]):
            store.add_ia_credits(order["event_id"], info["qty"])
        return
    users.add_credits(order["user"], info["plan"], info["qty"])
    if info["kind"] == "plan" and order.get("event_id"):
        ev = store.get(order["event_id"])
        if ev and store.owner_of(ev) == order["user"] and users.consume_credit(order["user"], info["plan"]):
            store.apply_plan(ev["id"], info["plan"])


def settle(order_id: str, provider: str | None = None) -> dict | None:
    """Mark paid and credit the wallet. Idempotent: a paid order is never credited twice."""
    with _lock:
        o = get(order_id)
        if not o:
            return None
        if o["status"] == "paid":
            return o
        if not users.get(o["user"]) or not item_info(o["item"]):
            return o
        o["status"], o["paid_at"] = "paid", time.time()
        if provider:
            o["provider"] = provider
        _write(o)                                   # written first: if crediting fails midway it is never repeated
        _credit(o)
        return o


def fail(order_id: str) -> None:
    with _lock:
        o = get(order_id)
        if o and o["status"] == "pending":
            o["status"] = "failed"
            _write(o)


def _prop(data: dict, path: str):
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return ""
        cur = cur[part]
    return cur


def valid_wompi_signature(body: dict) -> bool:
    """checksum = sha256(values of signature.properties taken from `data`, then timestamp, then the events secret)."""
    if not WOMPI_EVENTS_SECRET:
        return False
    try:
        sig = body["signature"]
        raw = "".join(str(_prop(body.get("data") or {}, p)) for p in sig["properties"]) + str(body["timestamp"]) + WOMPI_EVENTS_SECRET
        return hmac.compare_digest(hashlib.sha256(raw.encode()).hexdigest(), str(sig["checksum"]).lower())
    except (KeyError, TypeError):
        return False


def handle_wompi(body: dict) -> dict:
    if not valid_wompi_signature(body):
        raise ApiError(400, "Firma inválida", "bad_signature")
    if body.get("event") != "transaction.updated":
        return {"ok": True, "ignored": True}
    tx = ((body.get("data") or {}).get("transaction")) or {}
    o = get(str(tx.get("reference", "")))
    if not o:
        return {"ok": True, "ignored": True}
    if tx.get("amount_in_cents") != o["amount"] * 100 or tx.get("currency") != o["currency"]:
        raise ApiError(400, "El monto no coincide con la orden", "amount_mismatch")
    status = tx.get("status")
    if status == "APPROVED":
        settle(o["id"], "wompi")
    elif status in ("DECLINED", "ERROR", "VOIDED"):
        fail(o["id"])
    return {"ok": True}
