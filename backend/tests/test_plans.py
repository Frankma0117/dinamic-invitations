import hashlib
import itertools
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, payments, rsvp, store, users
from app.main import app

_n = itertools.count(1)
EVENTS_SECRET = "test_events_x"


@pytest.fixture(autouse=True)
def _reset_limits():
    auth._hits.clear()
    auth._fails.clear()


def client() -> TestClient:
    return TestClient(app)


def register(c: TestClient, name="Ana Pérez"):
    email = f"u{next(_n)}@example.com"
    r = c.post("/api/register", json={"name": name, "email": email, "password": "secreto123", "accepted": True})
    assert r.status_code == 200, r.text
    return email, r.json()


def admin_client() -> TestClient:
    auth.set_password("adminpass123")
    c = client()
    assert c.post("/api/login", json={"password": "adminpass123"}).status_code == 200
    return c


def new_event(c: TestClient, title="Mi fiesta") -> dict:
    r = c.post("/api/events", json={"title": title, "template": "boda"})
    assert r.status_code == 200, r.text
    return r.json()


def save(c, ev_id, config, **extra):
    base = c.get(f"/api/events/{ev_id}").json()["updated_at"]
    return c.put(f"/api/events/{ev_id}", json={"base": base, "config": config, **extra})


def guests(n):
    return [{"name": f"G{i}", "slug": f"g{i}"} for i in range(n)]


def wompi_body(order, status="APPROVED", cents=None, secret=EVENTS_SECRET):
    tx = {"id": "tx-1", "status": status, "reference": order["id"],
          "amount_in_cents": cents if cents is not None else order["amount"] * 100, "currency": "COP"}
    props = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
    raw = "".join(str(tx[p.split(".")[1]]) for p in props) + "1700000000" + secret
    return {"event": "transaction.updated", "data": {"transaction": tx}, "timestamp": 1700000000,
            "signature": {"properties": props, "checksum": hashlib.sha256(raw.encode()).hexdigest()}}


def uid_of(c) -> str:
    return users.by_email(c.get("/api/me").json()["email"])["id"]


def test_register_login_me():
    c = client()
    email, me = register(c)
    assert me["role"] == "user" and me["email"] == email and me["wallet"] == {"evento": 0, "pro": 0}
    assert c.post("/api/register", json={"name": "X Y", "email": email.upper(), "password": "secreto123", "accepted": True}).status_code == 409
    assert c.post("/api/register", json={"name": "X Y", "email": "bad", "password": "secreto123", "accepted": True}).status_code == 400
    assert c.post("/api/register", json={"name": "X Y", "email": "a@b.co", "password": "corta"}).status_code == 400
    c2 = client()
    assert c2.get("/api/me").status_code == 401
    assert c2.post("/api/login", json={"email": email, "password": "mala"}).status_code == 401
    assert c2.post("/api/login", json={"email": email, "password": "secreto123", "accepted": True}).status_code == 200
    assert c2.get("/api/me").json()["email"] == email
    # changing the password signs out the other sessions
    assert c2.post("/api/password", json={"current": "secreto123", "new": "otraclave99"}).status_code == 200
    assert c2.get("/api/me").status_code == 200
    assert c.get("/api/me").status_code == 401
    a = admin_client()
    assert a.get("/api/me").json()["role"] == "admin"
    assert c2.get("/api/admin/users").status_code == 403


def test_register_rate_limit():
    c = client()
    codes = [c.post("/api/register", json={"name": "Ana", "email": f"r{next(_n)}@example.com", "password": "secreto123", "accepted": True}).status_code
             for _ in range(10)]
    assert codes[:8] == [200] * 8 and codes[8] == 429


def test_owner_isolation():
    a, b = client(), client()
    register(a)
    register(b)
    ev = new_event(a)
    assert ev["plan"] == "gratis" and ev["owner"] != "admin"
    assert b.get(f"/api/events/{ev['id']}").status_code == 404
    assert b.delete(f"/api/events/{ev['id']}").status_code == 404
    assert b.get(f"/api/events/{ev['id']}/rsvp").status_code == 404
    assert b.get("/api/events").json() == []
    assert ev["id"] in [e["id"] for e in a.get("/api/events").json()]
    adm = admin_client()
    assert ev["id"] in [e["id"] for e in adm.get("/api/events").json()]
    assert not [e for e in adm.get("/api/events").json() if e["slug"].startswith("demo-")]


def test_guest_limit_and_free_slots():
    c = client()
    register(c)
    ev = new_event(c)
    cfg = c.get(f"/api/events/{ev['id']}").json()["config"]
    assert save(c, ev["id"], {**cfg, "guests": guests(15)}).status_code == 200
    r = save(c, ev["id"], {**cfg, "guests": guests(16)})
    assert r.status_code == 403 and r.json()["code"] == "limit_guests"
    r = save(c, ev["id"], cfg, slug="mi-enlace-propio")             # custom slug ignored on the free plan
    assert r.status_code == 200 and r.json()["slug"] != "mi-enlace-propio"
    new_event(c, "dos")
    new_event(c, "tres")
    r = c.post("/api/events", json={"title": "cuatro", "template": "boda"})
    assert r.status_code == 403 and r.json()["code"] == "limit_free"
    adm = admin_client()                                            # the admin has no limits
    e = new_event(adm, "admin ev")
    cfg = adm.get(f"/api/events/{e['id']}").json()["config"]
    assert save(adm, e["id"], {**cfg, "guests": guests(500)}).status_code == 200


def test_upload_limits_and_expiry():
    c = client()
    register(c)
    ev = new_event(c)
    r = c.post(f"/api/events/{ev['id']}/upload?uid=abcd1234&idx=0&total=2&name=v.mp4", content=b"x")
    assert r.status_code == 403 and r.json()["code"] == "limit_video"
    r = c.post(f"/api/events/{ev['id']}/upload?uid=abcd1234&idx=0&total=2&name=m.mp3", content=b"x")
    assert r.status_code == 403 and r.json()["code"] == "limit_audio"
    e = store.get(ev["id"])                                          # expired: not editable, public side answers 410
    e["expires_at"] = time.time() - 10
    store._write(e)
    cfg = c.get(f"/api/events/{ev['id']}").json()["config"]
    r = save(c, ev["id"], cfg)
    assert r.status_code == 403 and r.json()["code"] == "expired"
    assert c.get(f"/api/i/{e['slug']}").status_code == 410
    page = c.get(f"/{e['slug']}/")
    assert page.status_code == 410 and "terminó su ciclo" in page.text
    assert c.post(f"/api/i/{e['slug']}/rsvp", json={"name": "Luis", "attending": True}).status_code == 410


def test_wallet_and_apply_plan():
    c = client()
    register(c)
    ev = new_event(c)
    r = c.post(f"/api/events/{ev['id']}/plan", json={"plan": "evento"})
    assert r.status_code == 402 and r.json()["code"] == "no_credit"
    uid = uid_of(c)
    adm = admin_client()
    assert adm.post(f"/api/admin/users/{uid}/grant", json={"plan": "evento", "qty": 1}).json()["wallet"]["evento"] == 1
    r = c.post(f"/api/events/{ev['id']}/plan", json={"plan": "evento"})
    assert r.status_code == 200
    s = r.json()
    assert s["plan"] == "evento" and s["limits"]["max_guests"] == 100 and 179 <= s["days_left"] <= 180
    assert s["wallet"]["evento"] == 0
    cfg = c.get(f"/api/events/{ev['id']}").json()["config"]
    assert save(c, ev["id"], {**cfg, "guests": guests(100)}).status_code == 200
    assert save(c, ev["id"], cfg, slug="mi-enlace-propio").json()["slug"] == "mi-enlace-propio"
    assert c.get("/api/i/mi-enlace-propio").json()["_plan"] == {"brand": False}
    adm.post(f"/api/admin/users/{uid}/grant", json={"plan": "evento", "qty": 1})      # renewing adds time
    assert c.post(f"/api/events/{ev['id']}/plan", json={"plan": "evento"}).json()["days_left"] >= 359
    adm.post(f"/api/admin/users/{uid}/grant", json={"plan": "pro", "qty": 1})
    assert c.post(f"/api/events/{ev['id']}/plan", json={"plan": "pro"}).status_code == 200
    adm.post(f"/api/admin/users/{uid}/grant", json={"plan": "evento", "qty": 1})
    r = c.post(f"/api/events/{ev['id']}/plan", json={"plan": "evento"})              # lower plan over a higher active one
    assert r.status_code == 400 and r.json()["code"] == "plan_lower"
    free = new_event(c, "otra")
    assert c.get(f"/api/i/{free['slug']}").json()["_plan"] == {"brand": True}


def test_plans_endpoint_and_checkout():
    c = client()
    j = c.get("/api/plans").json()
    assert j["currency"] == "COP" and [p["id"] for p in j["plans"]] == ["gratis", "evento", "pro"]
    assert {p["id"]: p["saving_pct"] for p in j["packs"]}["pro-x10"] == 30
    assert j["payments"] == {"wompi": True, "manual": True, "whatsapp": "573001112233"}
    register(c)
    ev = new_event(c)
    r = c.post("/api/checkout", json={"item": "evento", "event_id": ev["id"]}).json()
    assert r["url"].startswith("https://checkout.wompi.co/p/?public-key=pub_test_x")
    o = payments.get(r["order_id"])
    assert hashlib.sha256(f"{o['id']}3990000COPtest_integrity_x".encode()).hexdigest() in r["url"]
    assert c.post("/api/checkout", json={"item": "nada"}).status_code == 400
    assert c.get(f"/api/orders/{o['id']}").json()["status"] == "pending"
    assert client().get(f"/api/orders/{o['id']}").status_code == 401


def test_wompi_webhook_idempotent():
    c = client()
    email, _ = register(c)
    uid = users.by_email(email)["id"]
    o = payments.get(c.post("/api/checkout", json={"item": "pro-x3"}).json()["order_id"])
    hook = client()
    assert hook.post("/api/payments/wompi", json=wompi_body(o, secret="otro-secreto")).status_code == 400
    assert users.get(uid)["wallet"]["pro"] == 0
    assert hook.post("/api/payments/wompi", json=wompi_body(o, cents=1)).status_code == 400      # amount mismatch
    good = wompi_body(o)
    assert hook.post("/api/payments/wompi", json=good).status_code == 200
    assert hook.post("/api/payments/wompi", json=good).status_code == 200
    assert users.get(uid)["wallet"]["pro"] == 3
    assert c.get(f"/api/orders/{o['id']}").json()["status"] == "paid"
    o2 = payments.get(c.post("/api/checkout", json={"item": "evento"}).json()["order_id"])
    assert hook.post("/api/payments/wompi", json=wompi_body(o2, status="DECLINED")).status_code == 200
    assert payments.get(o2["id"])["status"] == "failed" and users.get(uid)["wallet"]["evento"] == 0


def test_wompi_with_event_applies_immediately():
    c = client()
    email, _ = register(c)
    ev = new_event(c)
    o = payments.get(c.post("/api/checkout", json={"item": "pro", "event_id": ev["id"]}).json()["order_id"])
    assert client().post("/api/payments/wompi", json=wompi_body(o)).status_code == 200
    assert store.get(ev["id"])["plan"] == "pro"
    assert users.by_email(email)["wallet"]["pro"] == 0


def test_manual_order_confirmed_by_admin(monkeypatch):
    monkeypatch.setattr(payments, "WOMPI_PUBLIC_KEY", "")
    c = client()
    email, _ = register(c)
    r = c.post("/api/checkout", json={"item": "evento-x3"}).json()
    assert r["manual"] is True and r["whatsapp_url"].startswith("https://wa.me/573001112233?text=")
    adm = admin_client()
    assert adm.post(f"/api/admin/orders/{r['order_id']}/paid").status_code == 200
    assert adm.post(f"/api/admin/orders/{r['order_id']}/paid").status_code == 200
    assert users.by_email(email)["wallet"]["evento"] == 3


def test_rsvp_flow_and_gating():
    c = client()
    register(c)
    ev = new_event(c)
    cfg = c.get(f"/api/events/{ev['id']}").json()["config"]
    save(c, ev["id"], {**cfg, "guests": [{"name": "Carolina", "slug": "carolina"}]})
    pub = client()
    url = f"/api/i/{ev['slug']}/rsvp"
    assert pub.post(url, json={"guest": "carolina", "attending": True, "seats": 2, "note": "Ahí estaré"}).status_code == 200
    pub.post(url, json={"guest": "carolina", "attending": False})                        # updates, no duplicate
    pub.post(url, json={"name": "Luis  Gómez", "attending": True, "seats": 3})
    pub.post(url, json={"name": "luis gomez", "attending": True, "seats": 4})            # same name: dedupe
    assert pub.post(url, json={"guest": "nadie", "attending": True}).status_code == 404
    assert pub.post(url, json={"attending": True}).status_code == 400
    j = c.get(f"/api/events/{ev['id']}/rsvp").json()
    assert j["summary"] == {"yes": 1, "no": 1, "seats_yes": 4, "total": 2}
    assert j["locked"] is True and j["items"] == []                                       # free plan: counts only
    assert c.get(f"/api/events/{ev['id']}/rsvp.csv").json()["code"] == "plan"
    assert c.get("/api/events").json()[0]["rsvp"] == {"yes": 1, "no": 1, "seats": 4}
    uid = uid_of(c)
    users.add_credits(uid, "evento", 1)
    c.post(f"/api/events/{ev['id']}/plan", json={"plan": "evento"})
    j = c.get(f"/api/events/{ev['id']}/rsvp").json()
    assert j["locked"] is False and len(j["items"]) == 2 and "ip_hash" not in j["items"][0]
    assert c.get(f"/api/events/{ev['id']}/rsvp.csv").status_code == 403
    users.add_credits(uid, "pro", 1)
    c.post(f"/api/events/{ev['id']}/plan", json={"plan": "pro"})
    csv_r = c.get(f"/api/events/{ev['id']}/rsvp.csv")
    assert csv_r.status_code == 200 and "Carolina" in csv_r.text
    dup = c.post(f"/api/events/{ev['id']}/duplicate").json()                              # a copy has no RSVP and no plan
    assert dup["rsvp"] == {"yes": 0, "no": 0, "seats": 0} and dup["plan"] == "gratis"
    assert c.delete(f"/api/events/{ev['id']}").status_code == 200
    assert rsvp.items(ev["id"]) == []


def test_rsvp_rate_limit():
    c = client()
    register(c)
    ev = new_event(c)
    pub = client()
    codes = [pub.post(f"/api/i/{ev['slug']}/rsvp", json={"name": f"Persona {i}", "attending": True}).status_code for i in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_demos_and_public_seo():
    c = client()
    assert c.get("/api/i/demo-boda").status_code == 200
    page = c.get("/demo-boda/")
    assert page.status_code == 200 and "noindex" not in page.text
    c2 = client()
    register(c2)
    own = new_event(c2)
    assert 'content="noindex"' in c2.get(f"/{own['slug']}/").text
    sm = c.get("/sitemap.xml").text
    assert "/demo-boda/" in sm and own["slug"] not in sm
    assert "Disallow: /panel" in c.get("/robots.txt").text
    assert c.get("/", follow_redirects=False).status_code in (200, 302)
    assert store._free_slug("demo-x") == "mi-demo-x"                           # users can't take demo-* slugs
    assert not [e for e in admin_client().get("/api/events").json() if e["slug"].startswith("demo-")]


def _tmpl(c, key):
    return next(t for t in c.get("/api/templates").json()["templates"] if t["id"] == key)


def test_templates_grouped_with_levels():
    c = client(); register(c)
    d = c.get("/api/templates").json()
    ids = {t["id"] for t in d["templates"]}
    assert {"navidad", "aniversario", "boda"} <= ids and len(d["categories"]) >= 5
    assert _tmpl(c, "navidad")["tier"] == "gratis" and _tmpl(c, "brindis")["tier"] == "pro"


def test_paid_card_needs_credit_then_applies_plan():
    c = client(); email, _ = register(c)
    r = c.post("/api/events", json={"title": "Brindis", "template": "brindis"})
    assert r.status_code == 402 and r.json()["code"] == "no_credit"
    users.add_credits(users.by_email(email)["id"], "pro", 1)
    r = c.post("/api/events", json={"title": "Brindis", "template": "brindis"})
    assert r.status_code == 200, r.text


def test_only_admin_edits_catalog():
    c = client(); register(c)
    assert c.put("/api/admin/catalog", json={}).status_code in (401, 403)
    a = admin_client()
    r = a.put("/api/admin/catalog", json={"templates": {"navidad": {"tier": "evento"}, "reyes": {"enabled": False}}})
    assert r.status_code == 200
    assert _tmpl(a, "navidad")["tier"] == "evento"
    assert all(t["id"] != "reyes" for t in a.get("/api/templates").json()["templates"])
    a.put("/api/admin/catalog", json={"templates": {"navidad": {"tier": "gratis"}, "reyes": {"enabled": True}}})


def test_public_templates_for_landing():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/api/public/templates")
    assert r.status_code == 200
    d = r.json()
    assert len(d["templates"]) >= 34 and d["categories"]
    assert all(t["category"] in {c["id"] for c in d["categories"]} for t in d["templates"])
