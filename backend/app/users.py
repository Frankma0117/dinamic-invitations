"""User accounts: data/users/<id>.json {id, name, email, salt, hash, wallet, created_at, disabled}.

Wallet = plan credits bought (or granted by the admin) and not yet applied to an invitation.
"""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time

from . import plans
from .errors import ApiError
from .settings import USERS_DIR

_lock = threading.RLock()
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")


def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240_000).hex()


def _path(uid: str):
    return USERS_DIR / f"{uid}.json" if re.fullmatch(r"[a-z0-9]{12}", uid or "") else None


def _write(u: dict) -> None:
    p = USERS_DIR / f"{u['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(u, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def get(uid: str):
    p = _path(uid)
    if not p or not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def all_users() -> list:
    out = []
    for p in USERS_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda u: u.get("created_at", 0), reverse=True)


def by_email(email: str):
    email = (email or "").strip().lower()
    return next((u for u in all_users() if u["email"] == email), None)


def public(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "email": u["email"], "wallet": u.get("wallet") or {}}


def _check_password_rules(password: str) -> None:
    if len(password) < 8:
        raise ApiError(400, "La contraseña debe tener al menos 8 caracteres", "weak_password")
    if len(password) > 200:
        raise ApiError(400, "La contraseña es demasiado larga", "weak_password")


def create(name: str, email: str, password: str) -> dict:
    name, email, password = str(name or "").strip(), str(email or "").strip().lower(), str(password or "")
    if not 2 <= len(name) <= 60:
        raise ApiError(400, "Escribe tu nombre (entre 2 y 60 letras)", "invalid_name")
    if not _EMAIL.match(email) or len(email) > 254:
        raise ApiError(400, "Escribe un correo válido", "invalid_email")
    _check_password_rules(password)
    with _lock:
        if by_email(email):
            raise ApiError(409, "Ya existe una cuenta con ese correo. Inicia sesión.", "email_taken")
        salt = secrets.token_hex(16)
        u = {"id": secrets.token_hex(6), "name": name, "email": email, "salt": salt, "hash": _hash(password, salt),
             "wallet": {"evento": 0, "pro": 0}, "created_at": time.time(), "disabled": False}
        _write(u)
        return u


def check_password(u: dict, password: str) -> bool:
    return hmac.compare_digest(_hash(password or "", u["salt"]), u["hash"])


def pw_version(u: dict) -> str:
    """Short fingerprint of the password hash: part of the cookie signature, so changing it signs out old sessions."""
    return u["hash"][:12]


def set_password(uid: str, new: str) -> dict:
    _check_password_rules(str(new or ""))
    with _lock:
        u = get(uid)
        if not u:
            raise ApiError(404, "No existe ese usuario", "not_found")
        u["salt"] = secrets.token_hex(16)
        u["hash"] = _hash(new, u["salt"])
        _write(u)
        return u


def set_disabled(uid: str, disabled: bool) -> dict:
    with _lock:
        u = get(uid)
        if not u:
            raise ApiError(404, "No existe ese usuario", "not_found")
        u["disabled"] = bool(disabled)
        _write(u)
        return u


def add_credits(uid: str, plan_id: str, qty: int) -> dict:
    if plan_id not in plans.PAID_IDS or qty < 1 or qty > 1000:
        raise ApiError(400, "Plan o cantidad inválidos", "invalid")
    with _lock:
        u = get(uid)
        if not u:
            raise ApiError(404, "No existe ese usuario", "not_found")
        w = u.setdefault("wallet", {})
        w[plan_id] = int(w.get(plan_id, 0)) + qty
        _write(u)
        return u


def consume_credit(uid: str, plan_id: str) -> bool:
    with _lock:
        u = get(uid)
        if not u or int((u.get("wallet") or {}).get(plan_id, 0)) < 1:
            return False
        u["wallet"][plan_id] -= 1
        _write(u)
        return True
