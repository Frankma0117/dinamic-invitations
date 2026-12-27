"""Invitaciones: panel to create invitations + the invitations themselves.

  /                         → public landing (web/landing.html)
  /panel, /panel/editar/<id> → panel and editor (admin)
  /<slug>/  /<slug>/<guest>/ → the invitation (general / for one guest), with its WhatsApp preview
  /api/...                   → JSON (public: /api/i/<slug>; the rest needs the session)
"""
import asyncio
import csv
import io
import contextlib
import json
import re
import time

import segno
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from starlette.background import BackgroundTask
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import album, auth, catalog, media, ogimage, pages, payments, plans, reminders, rsvp, store, users, video_kinds, videos
from .errors import ApiError
from .settings import ALBUM_DIR, BASE_URL, CHUNK_MAX, MEDIA_DIR, PAY_WHATSAPP, RESERVED, WEB_DIR

@contextlib.asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(reminders.loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Invitaciones", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
auth.ensure_admin()
store.seed_demos()
admin = [Depends(auth.require_admin)]
User = Depends(auth.require)


@app.middleware("http")
async def headers(request: Request, call_next):
    res = await call_next(request)
    res.headers.setdefault("X-Content-Type-Options", "nosniff")
    res.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path
    if path.startswith(("/css/", "/js/", "/plantillas/")) or path.endswith(".html"):
        res.headers["Cache-Control"] = "no-cache"
    return res


for folder in ("css", "js", "assets", "plantillas"):
    app.mount(f"/{folder}", StaticFiles(directory=WEB_DIR / folder), name=folder)


@app.get("/healthz")
def healthz():
    return {"ok": True, "events": len(store.all_events())}


@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError):
    return JSONResponse({"detail": exc.detail, "code": exc.code}, status_code=exc.status_code)


@app.get("/robots.txt", response_class=Response)
def robots():
    return Response("User-agent: *\nDisallow: /panel\nDisallow: /api/\nDisallow: /media/\nDisallow: /og/\nAllow: /\n"
                    f"Sitemap: {BASE_URL}/sitemap.xml\n", media_type="text/plain")


@app.get("/sitemap.xml", response_class=Response)
def sitemap():
    urls = [f"{BASE_URL}/", f"{BASE_URL}/legal"] + [f"{BASE_URL}/{e['slug']}/" for e in store.all_events() if e.get("owner") == "system"]
    body = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
                    media_type="application/xml")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(WEB_DIR / "assets" / "favicon.svg", media_type="image/svg+xml")


# ---------- Pages ----------

@app.get("/")
def root():
    landing = WEB_DIR / "landing.html"
    if not landing.exists():
        return RedirectResponse("/panel", 302)
    return HTMLResponse(landing.read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})


@app.get("/legal", response_class=HTMLResponse)
def legal_page():
    return HTMLResponse((WEB_DIR / "legal.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})


@app.get("/privacidad")
@app.get("/terminos")
@app.get("/cookies")
def legal_alias(request: Request):
    return RedirectResponse("/legal#" + request.url.path.strip("/"), 301)


@app.get("/panel", response_class=HTMLResponse)
def panel_page():
    return HTMLResponse((WEB_DIR / "panel.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})


@app.get("/panel/editar/{event_id}", response_class=HTMLResponse)
def editor_page(event_id: str, request: Request):
    if not auth.principal(request):
        return RedirectResponse("/panel", 302)
    return HTMLResponse((WEB_DIR / "editor.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})


PRINT_PIECES = ("cartel", "tarjetas", "invitacion")


@app.get("/panel/imprimir/{event_id}", response_class=HTMLResponse)
def print_page(event_id: str, request: Request, pieza: str = "cartel"):
    """Printable pieces (poster, challenge cards, invitation QR cards): an A4 page the browser prints / saves as PDF."""
    p = auth.principal(request)
    if not p:
        return RedirectResponse("/panel", 302)
    _event(event_id, p)
    if pieza not in PRINT_PIECES:
        raise HTTPException(404, "Esa pieza no existe")
    return HTMLResponse((WEB_DIR / "print.html").read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex"})


@app.get("/_preview/", response_class=HTMLResponse)
def preview_page():
    return HTMLResponse(pages.invitation_page(None), headers={"Cache-Control": "no-cache"})


# ---------- Session and account ----------

def _set_session(response: Response, cookie: str) -> None:
    response.set_cookie(auth.COOKIE, cookie, **auth.cookie_kwargs())


def _me(p: dict) -> dict:
    if p["role"] == "admin":
        evs = [e for e in store.all_events() if store.owner_of(e) != "system"]
        return {"role": "admin", "name": "Administrador", "email": "", "wallet": {},
                "plan_summary": {"eventos": len(evs), "activos": sum(1 for e in evs if not store.is_expired(e))}}
    u = users.get(p["uid"])
    evs = [e for e in store.all_events() if store.owner_of(e) == p["uid"]]
    return {"role": "user", "name": u["name"], "email": u["email"], "wallet": {k: int(v) for k, v in (u.get("wallet") or {}).items()},
            "plan_summary": {"eventos": len(evs), "activos": sum(1 for e in evs if not store.is_expired(e))}}


@app.post("/api/register")
def register(request: Request, response: Response, body: dict = Body(...)):
    if not auth.rate_hit("register", auth.client_ip(request), 8, 3600):
        raise ApiError(429, "Demasiados registros desde esta conexión. Intenta más tarde.", "rate_limit")
    if body.get("accepted") is not True:
        raise ApiError(400, "Debes aceptar los términos y la política de privacidad.", "terms_required")
    u = users.create(body.get("name"), body.get("email"), body.get("password"))
    _set_session(response, auth.make_user_cookie(u))
    return _me({"role": "user", "uid": u["id"]})


@app.post("/api/login")
def login(request: Request, response: Response, body: dict = Body(...)):
    ip = auth.client_ip(request)
    wait = auth.locked(ip)
    if wait:
        raise HTTPException(429, f"Demasiados intentos. Espera {wait // 60 + 1} minuto(s).")
    if body.get("email"):                                   # user account
        u = users.by_email(str(body.get("email")))
        if not u or not users.check_password(u, str(body.get("password", ""))):
            auth.failed(ip)
            raise HTTPException(401, "Correo o contraseña incorrectos")
        if u.get("disabled"):
            raise HTTPException(403, "Esta cuenta está desactivada")
        _set_session(response, auth.make_user_cookie(u))
        return {"ok": True, "role": "user"}
    if not auth.check_password(str(body.get("password", ""))):   # legacy: only the password = administrator
        auth.failed(ip)
        raise HTTPException(401, "Contraseña incorrecta")
    _set_session(response, auth.make_cookie())
    return {"ok": True, "role": "admin"}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(p: dict = User):
    return _me(p)


@app.post("/api/password")
def change_password(response: Response, p: dict = User, body: dict = Body(...)):
    new = str(body.get("new", ""))
    if p["role"] == "admin":
        if not auth.check_password(str(body.get("current", ""))):
            raise HTTPException(400, "La contraseña actual no es correcta")
        if len(new) < 10:
            raise HTTPException(400, "La nueva contraseña debe tener al menos 10 caracteres")
        auth.set_password(new)
        (store.EVENTS_DIR.parent / "admin-password.txt").unlink(missing_ok=True)
        _set_session(response, auth.make_cookie())
        return {"ok": True}
    u = users.get(p["uid"])
    if not users.check_password(u, str(body.get("current", ""))):
        raise HTTPException(400, "La contraseña actual no es correcta")
    u = users.set_password(u["id"], new)
    _set_session(response, auth.make_user_cookie(u))
    return {"ok": True}


# ---------- Plans and payments ----------

@app.get("/api/plans")
def list_plans():
    return JSONResponse({
        "currency": payments.CURRENCY, "plans": plans.PLANS, "packs": plans.PACKS,
        "addons": [{**plans.ADDON_IA_INFO, "price": payments.IA_PRICE, "credits": payments.IA_CREDITS}],
        "payments": {"wompi": payments.wompi_enabled(), "manual": True, "whatsapp": PAY_WHATSAPP},
    }, headers={"Cache-Control": "no-cache"})


def _user_only(p: dict) -> dict:
    if p["role"] != "user":
        raise HTTPException(403, "Solo las cuentas de cliente pueden comprar")
    return users.get(p["uid"])


@app.post("/api/checkout")
def checkout(p: dict = User, body: dict = Body(...)):
    u = _user_only(p)
    o = payments.create_order(u, str(body.get("item", "")), str(body.get("event_id") or "") or None)
    if o["provider"] == "wompi":
        return {"order_id": o["id"], "url": payments.wompi_url(o)}
    return {"order_id": o["id"], "manual": True, "whatsapp_url": payments.whatsapp_url(o, u)}


@app.post("/api/payments/wompi")
def wompi_webhook(body: dict = Body(...)):
    return payments.handle_wompi(body)


def _order_view(o: dict) -> dict:
    return {k: o[k] for k in ("id", "item", "event_id", "amount", "currency", "status", "provider", "created_at", "paid_at")}


@app.get("/api/orders")
def list_orders(p: dict = User):
    return [_order_view(o) for o in payments.all_orders() if o["user"] == p["uid"]]


@app.get("/api/orders/{order_id}")
def get_order(order_id: str, p: dict = User):
    o = payments.get(order_id)
    if not o or (p["role"] != "admin" and o["user"] != p["uid"]):
        raise HTTPException(404, "No existe esa orden")
    return _order_view(o)


# ---------- Admin: users and orders ----------

@app.get("/api/admin/users", dependencies=admin)
def admin_users():
    evs = [e for e in store.all_events() if store.owner_of(e) != "system"]
    return [{**users.public(u), "disabled": bool(u.get("disabled")), "created_at": u.get("created_at"),
             "events": sum(1 for e in evs if store.owner_of(e) == u["id"])} for u in users.all_users()]


@app.post("/api/admin/users/{uid}/grant", dependencies=admin)
def admin_grant(uid: str, body: dict = Body(...)):
    try:
        qty = int(body.get("qty", 1))
    except (TypeError, ValueError):
        raise HTTPException(400, "Cantidad inválida")
    return users.public(users.add_credits(uid, str(body.get("plan", "")), qty))


@app.post("/api/admin/events/{event_id}/ia-credits", dependencies=admin)
def admin_ia_credits(event_id: str, body: dict = Body(...)):
    """Gives (or, with a negative qty, takes away) Invit IA videos of an invitation."""
    try:
        qty = int(body.get("qty", 1))
    except (TypeError, ValueError):
        raise HTTPException(400, "Cantidad inválida")
    if qty == 0 or abs(qty) > 100:
        raise HTTPException(400, "Cantidad inválida")
    try:
        ev = store.add_ia_credits(event_id, qty)
    except KeyError:
        raise HTTPException(404, "No existe esa invitación")
    return {"id": ev["id"], "ia_credits": store.ia_credits(ev)}


@app.post("/api/admin/users/{uid}/password", dependencies=admin)
def admin_password(uid: str, body: dict = Body(...)):
    users.set_password(uid, str(body.get("new", "")))
    return {"ok": True}


@app.post("/api/admin/users/{uid}/disable", dependencies=admin)
def admin_disable(uid: str, body: dict = Body(...)):
    return {"ok": True, "disabled": users.set_disabled(uid, bool(body.get("disabled", True)))["disabled"]}


@app.get("/api/admin/orders", dependencies=admin)
def admin_orders():
    names = {u["id"]: u for u in users.all_users()}
    return [{**_order_view(o), "user": o["user"], "user_name": (names.get(o["user"]) or {}).get("name", ""),
             "user_email": (names.get(o["user"]) or {}).get("email", "")} for o in payments.all_orders()]


@app.post("/api/admin/orders/{order_id}/paid", dependencies=admin)
def admin_order_paid(order_id: str):
    o = payments.settle(order_id, "manual")
    if not o:
        raise HTTPException(404, "No existe esa orden")
    return _order_view(o)


# ---------- Invitations (owner / admin) ----------

@app.get("/api/templates")
def templates(p: dict = User):
    out = []
    for e in catalog.entries():
        c = store.template_config(e["id"])
        out.append({**e, "theme": (c.get("theme") or {}).get("preset", "crema"), "tier_name": plans.get(e["tier"])["name"]})
    return {"categories": catalog.categories(), "templates": out}


@app.get("/api/public/templates")
def public_templates():
    """Cards shown on the public landing: only enabled ones, grouped by category."""
    cats = catalog.categories()
    names = {c["id"]: c["name"] for c in cats}
    out = []
    for e in catalog.entries():
        th = store.template_config(e["id"]).get("theme") or {}
        out.append({"id": e["id"], "label": e["label"], "description": e.get("description", ""),
                    "category": e["category"], "tier": e["tier"], "tier_name": plans.get(e["tier"])["name"],
                    "primary": th.get("primary", ""), "secondary": th.get("secondary", ""), "bg": th.get("bg", "")})
    used = {t["category"] for t in out}
    return {"categories": [c for c in cats if c["id"] in used and c["id"] in names], "templates": out}


@app.get("/api/admin/catalog", dependencies=admin)
def admin_catalog():
    return {"categories": catalog.categories(), "templates": catalog.entries(include_hidden=True),
            "tiers": [{"id": x["id"], "name": x["name"]} for x in plans.PLANS]}


@app.put("/api/admin/catalog", dependencies=admin)
def admin_catalog_save(body: dict = Body(...)):
    try:
        catalog.update(body)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return admin_catalog()


def _template_plan(p: dict, template: str) -> str | None:
    """Level a user must pay for to use this template (None when free or the caller is the admin)."""
    if p["role"] != "user":
        return None
    if not catalog.is_enabled(template):
        raise HTTPException(400, "Esa tarjeta no está disponible")
    tier = catalog.tier_of(template)
    return tier if tier != "gratis" else None


def _event(event_id: str, p: dict) -> dict:
    """The invitation if the caller may see it: the admin sees all (also demos by id); a user only their own."""
    ev = store.get(event_id)
    if not ev or (p["role"] != "admin" and store.owner_of(ev) != p["uid"]):
        raise HTTPException(404, "No existe esa invitación")
    return ev


def _editable(ev: dict, p: dict) -> None:
    if p["role"] != "admin" and store.is_expired(ev):
        raise ApiError(403, "Esta invitación ya terminó su ciclo. Renueva su plan para volver a editarla.", "expired")


def _check_free_slots(p: dict) -> None:
    if p["role"] != "user":
        return
    active = [e for e in store.all_events() if store.owner_of(e) == p["uid"] and store.plan_of(e)["id"] == "gratis"
              and not store.is_expired(e)]
    if len(active) >= 3:
        raise ApiError(403, "Ya tienes 3 invitaciones gratis activas. Elimina una o mejora su plan para crear otra.", "limit_free")


@app.get("/api/events")
def list_events(p: dict = User):
    return [store.summary(e) for e in store.all_events()
            if store.owner_of(e) != "system" and (p["role"] == "admin" or store.owner_of(e) == p["uid"])]


@app.post("/api/events")
def create_event(p: dict = User, body: dict = Body(...)):
    template = str(body.get("template", "blanco"))
    tier = _template_plan(p, template)
    if tier:
        if users.get(p["uid"]) and not users.consume_credit(p["uid"], tier):
            raise ApiError(402, f"Esta tarjeta es del nivel {plans.get(tier)['name']}. No tienes créditos de ese nivel.", "no_credit")
    else:
        _check_free_slots(p)
    ev = store.create(str(body.get("title", "")), template, p["uid"])
    if tier:
        ev = store.apply_plan(ev["id"], tier)
    return {**store.summary(ev), "wallet": users.public(users.get(p["uid"]))["wallet"]} if tier else store.summary(ev)


@app.get("/api/events/{event_id}")
def get_event(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    return {"id": ev["id"], "slug": ev["slug"], "title": ev["title"], "config": ev["config"], "updated_at": ev["updated_at"],
            "owner": store.owner_of(ev), "template": ev.get("template", ""), "kind": video_kinds.describe(ev.get("template")),
            **store.plan_fields(ev)}


@app.put("/api/events/{event_id}")
def save_event(event_id: str, p: dict = User, body: dict = Body(...)):
    current = _event(event_id, p)
    _editable(current, p)
    base = body.get("base")                      # updated_at the editor started from: never overwrite a newer version
    if base is None or abs(float(base) - float(current.get("updated_at", 0))) > 1e-3:
        raise HTTPException(409, "Esta invitación se cambió en otra ventana. Recarga para ver la última versión.")
    config = body.get("config")
    if config is not None and not isinstance(config, dict):
        raise HTTPException(400, "Configuración inválida")
    if config is not None and isinstance(config.get("guests"), dict):      # a list that arrived as {"0": …}
        config["guests"] = list(config["guests"].values())
    if config is not None and len(json.dumps(config)) > 3_000_000:
        raise HTTPException(413, "La configuración es demasiado grande (¿una imagen pegada como texto?)")
    slug = body.get("slug")
    if p["role"] != "admin":
        plan = store.plan_of(current)
        n = len((config or {}).get("guests") or [])
        if config is not None and n > plan["max_guests"]:
            raise ApiError(403, f"Tu plan {plan['name']} permite hasta {plan['max_guests']} invitados (tienes {n}). Mejora el plan para agregar más.", "limit_guests")
        if not plan["custom_slug"]:
            slug = None                          # a custom link is a paid feature: the change is ignored
    ev = store.save(event_id, config=config, title=body.get("title"), slug=slug)
    return {"slug": ev["slug"], "title": ev["title"], "updated_at": ev["updated_at"]}


@app.post("/api/events/{event_id}/duplicate")
def duplicate_event(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    if _template_plan(p, ev.get("template", "")):
        raise ApiError(402, "Para usar esta tarjeta crea una nueva desde el catálogo.", "plan")
    _check_free_slots(p)
    return store.summary(store.duplicate(event_id, p["uid"]))


@app.delete("/api/events/{event_id}")
def delete_event(event_id: str, p: dict = User):
    _event(event_id, p)
    store.delete(event_id)
    videos.clear(event_id)
    return {"ok": True}


@app.post("/api/events/{event_id}/plan")
def set_plan(event_id: str, p: dict = User, body: dict = Body(...)):
    ev = _event(event_id, p)
    plan_id = str(body.get("plan", ""))
    if plan_id not in plans.PLAN_IDS:
        raise HTTPException(400, "Ese plan no existe")
    if p["role"] == "user":
        current = store.plan_of(ev)["id"]
        if plan_id == "gratis":
            if current != "gratis":
                raise ApiError(400, "Esta invitación ya tiene un plan de pago", "plan_lower")
            return {**store.summary(ev), "wallet": users.public(users.get(p["uid"]))["wallet"]}
        if not store.is_expired(ev) and plans.rank(current) > plans.rank(plan_id):
            raise ApiError(400, "Esta invitación ya tiene un plan superior vigente", "plan_lower")
        if not users.consume_credit(p["uid"], plan_id):
            raise ApiError(402, f"No tienes créditos del plan {plans.get(plan_id)['name']}. Cómpralo para aplicarlo.", "no_credit")
    ev = store.apply_plan(event_id, plan_id)
    out = store.summary(ev)
    if p["role"] == "user":
        out["wallet"] = users.public(users.get(p["uid"]))["wallet"]
    return out


@app.post("/api/events/{event_id}/upload")
async def upload(event_id: str, request: Request, uid: str, idx: int, total: int, name: str, p: dict = User):
    """One piece of a file (raw body). On the last piece the file is stored and, if needed, converted."""
    ev = _event(event_id, p)
    k = media.kind_of(name)
    if not k:
        raise HTTPException(400, "Tipo de archivo no permitido (usa imágenes, MP3 o videos)")
    if p["role"] != "admin":
        _editable(ev, p)
        plan = store.plan_of(ev)
        if k[0] == "video":
            if not plan["video"]:
                raise ApiError(403, f"El plan {plan['name']} no incluye video. Mejora el plan para subirlo.", "limit_video")
            if (total - 1) * 4 >= plan["video_mb"]:      # smallest size a file of `total` 4 MB pieces can have
                raise ApiError(403, f"El video supera los {plan['video_mb']} MB de tu plan {plan['name']}.", "limit_video")
        if k[0] == "audio" and not plan["audio"]:
            raise ApiError(403, f"El plan {plan['name']} no incluye música. Mejora el plan para subirla.", "limit_audio")
    data = await request.body()
    if len(data) > CHUNK_MAX:
        raise HTTPException(413, "Parte demasiado grande")
    try:
        media.append_chunk(uid, idx, data, k[0])
        if idx < total - 1:
            return {"state": "partial"}
        return media.finish(event_id, uid, name)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/events/{event_id}/media-status")
def media_status(event_id: str, file: str, p: dict = User):
    _event(event_id, p)
    if not re.fullmatch(r"[\w.-]+", file):
        raise HTTPException(400, "Archivo inválido")
    return media.status(event_id, file)


# ---------- RSVP ----------

@app.get("/api/events/{event_id}/rsvp")
def event_rsvp(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    data = rsvp.items(event_id)
    yes = [r for r in data if r.get("attending")]
    summary = {"yes": len(yes), "no": len(data) - len(yes), "seats_yes": sum(int(r.get("seats", 0)) for r in yes), "total": len(data)}
    if p["role"] != "admin" and not store.plan_of(ev)["rsvp_panel"]:
        return {"summary": summary, "items": [], "locked": True}
    return {"summary": summary, "items": [rsvp.public_row(r) for r in sorted(data, key=lambda r: r["at"], reverse=True)], "locked": False}


@app.post("/api/events/{event_id}/notify/test")
async def event_notify_test(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    if p["role"] != "admin" and not store.plan_of(ev).get("notify"):
        raise ApiError(403, "Los avisos por WhatsApp están disponibles desde el plan Básico.", "plan")
    ok, msg = await asyncio.to_thread(reminders.send_test, ev)
    if not ok:
        raise ApiError(429 if "hace poco" in msg else 400, msg, "notify")
    return {"ok": True, "message": msg}


def _csv_cell(v) -> str:
    v = str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v      # no formulas when opened in Excel


@app.get("/api/events/{event_id}/rsvp.csv")
def event_rsvp_csv(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    if p["role"] != "admin" and not store.plan_of(ev)["rsvp_export"]:
        raise ApiError(403, "La exportación a Excel es del plan Premium.", "plan")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Nombre", "Asiste", "Cupos", "Nota", "Fecha"])
    for r in sorted(rsvp.items(event_id), key=lambda r: r["at"]):
        w.writerow([_csv_cell(r["name"]), "Sí" if r["attending"] else "No", r["seats"], _csv_cell(r.get("note", "")),
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(r["at"]))])
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="confirmaciones-{ev["slug"]}.csv"'})


# ---------- QR codes (panel) ----------

@app.get("/api/events/{event_id}/qr.svg")
def event_qr(event_id: str, target: str = "invite", download: int = 0, p: dict = User):
    ev = _event(event_id, p)
    if target not in ("invite", "album"):
        raise HTTPException(400, "Destino de QR inválido")
    url = f"{BASE_URL}/{ev['slug']}/" + ("?album=1" if target == "album" else "")
    buf = io.BytesIO()
    segno.make(url, error="q", micro=False).save(buf, kind="svg", scale=10, border=3, dark="#1c1a15", light="#ffffff",
                                                  xmldecl=False, nl=False)
    headers = {"Cache-Control": "private, max-age=300"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="qr-{target}-{ev["slug"]}.svg"'
    return Response(buf.getvalue(), media_type="image/svg+xml", headers=headers)


# ---------- Album (panel) ----------

def _album_row(event_id: str, i: dict) -> dict:
    return {"id": i["id"], "url": f"/album/{event_id}/{i['file']}", "name": i.get("name", ""), "ts": i["ts"],
            "challenge": i.get("challenge", "")}


@app.get("/api/events/{event_id}/album")
def event_album(event_id: str, p: dict = User):
    ev = _event(event_id, p)
    items = album.list_items(event_id)
    by_challenge: dict = {}
    for i in items:
        if i.get("challenge"):
            by_challenge[i["challenge"]] = by_challenge.get(i["challenge"], 0) + 1
    return {"items": [_album_row(event_id, i) for i in items], "count": len(items), "max": store.plan_of(ev)["album_max"],
            "by_challenge": by_challenge}


@app.get("/api/events/{event_id}/album.zip")
def event_album_zip(event_id: str, p: dict = User):
    ev = _event(event_id, p)               # allowed even when the plan expired: the owner can download their photos
    path = album.zip_file(event_id)
    return FileResponse(path, media_type="application/zip", filename=f"album-{ev['slug']}.zip",
                        background=BackgroundTask(lambda: path.unlink(missing_ok=True)))


@app.delete("/api/events/{event_id}/album/{photo_id}")
def event_album_delete(event_id: str, photo_id: str, p: dict = User):
    _event(event_id, p)
    if not album.remove(event_id, photo_id):
        raise HTTPException(404, "No existe esa foto")
    return {"ok": True}


# ---------- Event video (panel) ----------

def _video_event(event_id: str, p: dict) -> dict:
    ev = _event(event_id, p)
    if p["role"] != "admin" and not store.plan_of(ev).get("event_video"):
        raise ApiError(403, "El video del evento está disponible desde el plan Básico.", "plan")
    return ev


def _video_status(ev: dict) -> dict:
    """Job state + what the AI mode card needs: credits left, whether it can run, price and cost note."""
    st = videos.status(ev["id"])
    st.update(ia_credits=store.ia_credits(store.get(ev["id"]) or ev), ia_available=videos.ia_available(), ia_price=payments.IA_PRICE,
              ia_pack=payments.IA_CREDITS, ia_max_photos=videos.IA_MAX_PHOTOS,
              ia_note="Cada video con Invit IA usa 1 crédito (se devuelve si falla). Anima hasta "
                      f"{videos.IA_MAX_PHOTOS} fotos y puede tardar varios minutos.")
    return st


@app.post("/api/events/{event_id}/video")
async def event_video_start(event_id: str, body: dict | None = Body(None), p: dict = User):
    ev = _video_event(event_id, p)
    body = body or {}
    mode = body.get("mode", "normal")
    if mode not in ("normal", "ia"):
        raise ApiError(400, "Modo de video inválido", "invalid_mode")
    ia = mode == "ia"
    # Invit IA: voice and music are on by default (and don't need the Pro plan: they're part of the add-on)
    voice, music = (body.get("voice") is not False, body.get("music") is not False) if ia else (body.get("voice") is True, body.get("music") is True)
    if ia:
        if p["role"] != "admin" and store.ia_credits(ev) < 1:
            raise ApiError(403, "No tienes videos de Invit IA en esta invitación. Obtén Invit IA para que la IA anime tus fotos y narre el video.", "ia_plan")
        if not videos.ia_available():
            raise ApiError(503, "Invit IA no está disponible por ahora. Genera el video normal o inténtalo más tarde.", "ia_down")
    else:
        if (voice or music) and p["role"] != "admin" and not store.plan_of(ev).get("event_video_audio"):
            raise ApiError(403, "La voz narrada y la música del video están disponibles en el plan Premium.", "plan")
        if (voice or music) and not videos.audio_available():
            raise ApiError(503, "La voz y la música del video no están disponibles por ahora. Genera el video sin audio o inténtalo más tarde.", "audio_down")
    _editable(ev, p)
    await asyncio.to_thread(videos.request, ev, store.plan_of(ev), voice, music, mode, p["role"] == "admin")
    return await asyncio.to_thread(_video_status, store.get(event_id) or ev)


@app.get("/api/events/{event_id}/video")
async def event_video_status(event_id: str, p: dict = User):
    ev = _video_event(event_id, p)
    return await asyncio.to_thread(_video_status, ev)


@app.get("/api/events/{event_id}/video/{name}")
def event_video_file(event_id: str, name: str, download: int = 0, p: dict = User):
    ev = _video_event(event_id, p)
    path = videos.out_file(event_id, name)
    if not path:
        raise HTTPException(404, "Ese video todavía no está listo")
    headers = {"Cache-Control": "private, no-cache"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{ev["slug"]}-{name}"'
    return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "video/mp4", headers=headers)


# ---------- Public ----------

@app.get("/media/{event_id}/{file}")
def media_file(event_id: str, file: str):
    path = MEDIA_DIR / event_id / file
    if not re.fullmatch(r"[a-z0-9]{6,20}", event_id) or not re.fullmatch(r"[\w-]+\.[a-z0-9]+", file) or ".work." in file or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=2592000, immutable"})


@app.get("/og/{slug}/{key}.jpg")
def og_image(slug: str, key: str):
    """Link preview: the envelope with the guest's name (generated once per change, then cached)."""
    ev = store.by_slug(slug)
    if not ev or store.is_expired(ev):
        raise HTTPException(404)
    guest = None if key == "_" else _guest(ev, key)
    if key != "_" and not guest:
        raise HTTPException(404)
    path = ogimage.cached(ev["id"], ev["config"], guest)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


def _live(slug: str) -> dict:
    ev = store.by_slug(slug)
    if not ev:
        raise HTTPException(404, "No existe esa invitación")
    if store.is_expired(ev):
        raise ApiError(410, "Esta invitación ya terminó su ciclo", "expired")
    return ev


def _album_on(ev: dict) -> bool:
    return bool((ev["config"].get("album") or {}).get("enabled")) and bool(store.plan_of(ev)["album"])


@app.get("/album/{event_id}/{file}")
def album_file(event_id: str, file: str):
    path = ALBUM_DIR / event_id / file
    if not re.fullmatch(r"[a-z0-9]{6,20}", event_id) or not album.FILE_RE.fullmatch(file) or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=album.MIME[file.rsplit(".", 1)[1]],
                        headers={"Cache-Control": "public, max-age=604800", "X-Content-Type-Options": "nosniff"})


@app.get("/api/i/{slug}/album")
def public_album(slug: str):
    ev = _live(slug)
    if not _album_on(ev):
        return JSONResponse([], headers={"Cache-Control": "no-cache"})
    return JSONResponse([_album_row(ev["id"], i) for i in album.list_items(ev["id"])], headers={"Cache-Control": "no-cache"})


@app.post("/api/i/{slug}/album")
async def public_album_add(slug: str, request: Request, name: str = "", challenge: str = ""):
    ev = _live(slug)
    plan = store.plan_of(ev)
    if not _album_on(ev):
        raise ApiError(403, "El álbum de esta invitación no está habilitado.", "album_off")
    ip = auth.client_ip(request)
    if not auth.rate_hit("album", f"{ev['id']}|{ip}", 30, 3600):
        raise ApiError(429, "Subiste muchas fotos seguidas. Intenta de nuevo más tarde.", "rate_limit")
    data = await request.body()
    if not data:
        raise HTTPException(400, "No llegó ninguna foto")
    if len(data) > album.MAX_BYTES:
        raise HTTPException(413, "La foto supera los 4 MB")
    ext = album.sniff(data)
    if not ext:
        raise HTTPException(415, "Solo se permiten fotos JPG, PNG o WEBP")
    valid = store.clean_challenges((ev["config"].get("album") or {}).get("challenges"))
    challenge = challenge.strip()
    item = album.add(ev["id"], data, ext, name.strip()[:40], challenge if challenge in valid else "", limit=plan["album_max"])
    if not item:
        raise ApiError(409, f"El álbum llegó a su límite de {plan['album_max']} fotos.", "album_full")
    return _album_row(ev["id"], item)


@app.get("/api/i/{slug}")
def public_config(slug: str):
    ev = _live(slug)
    cfg = {**ev["config"], "_plan": {"brand": bool(store.plan_of(ev)["brand"])}}
    vid = videos.public_info(ev)
    cfg["video"] = {"show": bool(vid)}              # the photos used to make the video are not needed by the guest page
    if vid:
        cfg["_video"] = vid
    if "album" in cfg:                               # effective: also needs a plan that includes it
        cfg["album"] = {**(cfg["album"] if isinstance(cfg["album"], dict) else {}), "enabled": _album_on(ev)}
    return JSONResponse(cfg, headers={"Cache-Control": "no-cache"})


@app.get("/api/i/{slug}/video/{name}")
def public_video(slug: str, name: str):
    """Event video shown inside the invitation: read-only, only while the owner has it switched on. Range requests (streaming) are served by FileResponse."""
    ev = _live(slug)
    path = videos.out_file(ev["id"], name) if videos.is_shown(ev) else None
    if not path:
        raise HTTPException(404, "Esta invitación no tiene video")
    return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "video/mp4",
                        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})


@app.post("/api/i/{slug}/rsvp")
def public_rsvp(slug: str, request: Request, body: dict = Body(...)):
    ev = _live(slug)
    ip = auth.client_ip(request)
    if not auth.rate_hit("rsvp", f"{ev['id']}|{ip}", 10, 3600):
        raise ApiError(429, "Ya enviaste varias respuestas. Intenta de nuevo más tarde.", "rate_limit")
    guest_slug = str(body.get("guest") or "")
    guest = _guest(ev, guest_slug) if guest_slug else None
    if guest_slug and not guest:
        raise HTTPException(404, "No encontramos tu invitación")
    name = str((guest or {}).get("name") or "").strip() if guest else str(body.get("name") or "").strip()
    if not guest and not 1 <= len(name) <= 60:
        raise HTTPException(400, "Escribe tu nombre (máximo 60 letras)")
    name = name[:60] or guest_slug
    attending = body.get("attending")
    if not isinstance(attending, bool):
        raise HTTPException(400, "Indica si asistirás")
    try:
        seats = int(body.get("seats", 1 if attending else 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Número de cupos inválido")
    if not 0 <= seats <= 20:
        raise HTTPException(400, "Los cupos van de 0 a 20")
    row = rsvp.submit(ev["id"], guest=guest_slug, name=name, attending=attending, seats=seats,
                      note=str(body.get("note") or "").strip()[:200], ip_hash=auth.ip_hash(ip))
    return {"ok": True, "attending": row["attending"], "seats": row["seats"]}


def _guest(ev: dict, guest_slug: str):
    guests = ev["config"].get("guests") or []
    guests = list(guests.values()) if isinstance(guests, dict) else guests
    return next((g for g in guests if isinstance(g, dict) and g.get("slug") == guest_slug), None)


@app.get("/{slug}")
def invitation_redirect(slug: str):
    if slug in RESERVED:
        raise HTTPException(404)
    return RedirectResponse(f"/{slug}/", 301)


def _gone() -> HTMLResponse:
    return HTMLResponse(pages.expired_page(), 410)


@app.get("/{slug}/", response_class=HTMLResponse)
def invitation(slug: str):
    ev = store.by_slug(slug)
    if not ev:
        return HTMLResponse(pages.not_found_page(), 404)
    if store.is_expired(ev):
        return _gone()
    return HTMLResponse(pages.invitation_page(ev), headers={"Cache-Control": "no-cache"})


@app.get("/{slug}/{guest_slug}")
def guest_redirect(slug: str, guest_slug: str):
    return RedirectResponse(f"/{slug}/{guest_slug}/", 301)


@app.get("/{slug}/{guest_slug}/", response_class=HTMLResponse)
def guest_invitation(slug: str, guest_slug: str):
    ev = store.by_slug(slug)
    g = ev and _guest(ev, guest_slug)
    if not ev:
        return HTMLResponse(pages.not_found_page(), 404)
    if store.is_expired(ev):
        return _gone()
    if not g:                                   # a mistyped guest link still opens the general invitation
        return RedirectResponse(f"/{slug}/", 302)
    return HTMLResponse(pages.invitation_page(ev, g), headers={"Cache-Control": "no-cache"})
