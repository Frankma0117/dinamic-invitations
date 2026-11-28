from datetime import datetime, timezone

import pytest

from app import ai_script, album, payments, plans, store, users, videos
from test_plans import admin_client
from test_videos import JPG, make, svc  # noqa: F401  (svc: autouse fixture of the video service)

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def fal(monkeypatch):
    monkeypatch.setattr(videos, "FAL_KEY", "test-key-not-real")


def post(c, ev, **body):
    return c.post(f"/api/events/{ev['id']}/video", json=body)


def credits(ev):
    return store.ia_credits(store.get(ev["id"]))


# ---------- limits whitelist and plans ----------

def test_flag_is_off_in_every_plan_and_in_limits():
    for p in plans.PLANS:
        assert p["event_video_ia"] is False
        assert plans.limits(p)["event_video_ia"] is False


def test_limits_follow_credits():
    c, ev = make()
    assert store.plan_fields(store.get(ev["id"]))["limits"]["event_video_ia"] is False
    store.add_ia_credits(ev["id"], 2)
    f = store.plan_fields(store.get(ev["id"]))
    assert f["limits"]["event_video_ia"] is True and f["ia_credits"] == 2


# ---------- credits ----------

def test_ia_needs_credit(svc, fal):
    c, ev = make()
    r = post(c, ev, mode="ia")
    assert r.status_code == 403 and r.json()["code"] == "ia_plan"
    assert svc.calls == []


def test_ia_without_fal_key_is_503(svc, monkeypatch):
    monkeypatch.setattr(videos, "FAL_KEY", "")
    c, ev = make()
    store.add_ia_credits(ev["id"], 1)
    r = post(c, ev, mode="ia")
    assert r.status_code == 503 and r.json()["code"] == "ia_down"
    assert credits(ev) == 1 and svc.calls == []


def test_invalid_mode(svc, fal):
    c, ev = make()
    assert post(c, ev, mode="xx").status_code == 400


def test_ia_consumes_one_credit_and_goes_to_service(svc, fal):
    c, ev = make()
    store.add_ia_credits(ev["id"], 2)
    r = post(c, ev, mode="ia")
    assert r.status_code == 200 and r.json()["mode"] == "ia" and r.json()["ia_credits"] == 1
    body = svc.calls[0][2]
    assert body["job"]["mode"] == "ia" and body["job"]["voice"] is True and body["job"]["music"] is True
    assert body["spec"]["mode"] == "ia"
    assert credits(ev) == 1


def test_ia_refund_when_service_is_down(svc, fal):
    c, ev = make()
    store.add_ia_credits(ev["id"], 1)
    svc.down = True
    assert post(c, ev, mode="ia").status_code == 503
    assert credits(ev) == 1


def test_ia_refund_when_job_fails(svc, fal):
    c, ev = make()
    store.add_ia_credits(ev["id"], 1)
    assert post(c, ev, mode="ia").status_code == 200 and credits(ev) == 0
    svc.state = {"state": "error", "progress": 10, "error": "No se pudo generar el video."}
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["state"] == "error" and s["ia_credits"] == 1
    c.get(f"/api/events/{ev['id']}/video")                  # refunds only once
    assert credits(ev) == 1


def test_one_active_ia_job_per_event(svc, fal):
    c, ev = make()
    store.add_ia_credits(ev["id"], 2)
    assert post(c, ev, mode="ia").status_code == 200
    assert post(c, ev, mode="ia").status_code == 409
    assert credits(ev) == 1


def test_status_reports_ia_fields(svc, fal):
    c, ev = make()
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["ia_credits"] == 0 and s["ia_available"] is True and s["ia_pack"] == payments.IA_CREDITS
    assert s["ia_price"] == payments.IA_PRICE and s["ia_max_photos"] == 6 and s["ia_note"]


def test_admin_grants_and_takes_credits():
    c, ev = make()
    a = admin_client()
    r = a.post(f"/api/admin/events/{ev['id']}/ia-credits", json={"qty": 3})
    assert r.status_code == 200 and r.json()["ia_credits"] == 3
    assert a.post(f"/api/admin/events/{ev['id']}/ia-credits", json={"qty": -10}).json()["ia_credits"] == 0
    assert a.post(f"/api/admin/events/{ev['id']}/ia-credits", json={"qty": 0}).status_code == 400
    assert a.post(f"/api/admin/events/{ev['id']}/ia-credits", json={"qty": 1000}).status_code == 400
    assert a.post("/api/admin/events/noexiste1/ia-credits", json={"qty": 1}).status_code == 404
    assert c.post(f"/api/admin/events/{ev['id']}/ia-credits", json={"qty": 1}).status_code == 403


def test_admin_runs_ia_for_free(svc, fal):
    c, ev = make()
    a = admin_client()
    r = a.post(f"/api/events/{ev['id']}/video", json={"mode": "ia"})
    assert r.status_code == 200 and credits(ev) == 0


# ---------- purchase ----------

def test_item_info_and_order(svc):
    info = payments.item_info("festix-ia")
    assert info["kind"] == "addon" and info["qty"] == payments.IA_CREDITS and info["price"] == payments.IA_PRICE
    c, ev = make()
    r = c.post("/api/checkout", json={"item": "festix-ia"})
    assert r.status_code == 400
    r = c.post("/api/checkout", json={"item": "festix-ia", "event_id": ev["id"]})
    assert r.status_code == 200
    order_id = r.json()["order_id"]
    payments.settle(order_id)
    payments.settle(order_id)                                # idempotent
    assert credits(ev) == payments.IA_CREDITS


def test_free_event_cannot_buy_ia():
    c, ev = make("gratis")
    r = c.post("/api/checkout", json={"item": "festix-ia", "event_id": ev["id"]})
    assert r.status_code == 403 and r.json()["code"] == "plan"


def test_plans_endpoint_lists_addon():
    c, _ = make()
    d = c.get("/api/plans").json()
    ia = next(a for a in d["addons"] if a["id"] == "festix-ia")
    assert ia["price"] == payments.IA_PRICE and ia["credits"] == payments.IA_CREDITS and ia["name"] == "Festix IA"


# ---------- spec and script ----------

def test_spec_ia_caps_photos_at_six():
    c, ev = make()
    for i in range(10):
        album.add(ev["id"], JPG + bytes([i]), "jpg", f"Invitado {i}")
    ev = store.get(ev["id"])
    assert len(videos.build_spec(ev, plans.get("evento"), NOW, mode="ia")["photos"]) == 6
    spec = videos.build_spec(ev, plans.get("evento"), NOW)
    assert len(spec["photos"]) == videos.MAX_PHOTOS and "mode" not in spec


BASE = {"cover": "Hola, Ana. El seis de diciembre.", "photo": ["a", "b"], "closing": "Te esperamos.", "date": "Fecha exacta 6"}


def test_validate_keeps_template_on_bad_output():
    assert ai_script.validate(None, BASE, "Ana", "el seis de diciembre") == BASE
    raw = {"cover": "x" * 200, "photo": ["Visita 12 de mayo", "x" * 141], "closing": "Escríbenos a @pepe", "date": "inventado"}
    out = ai_script.validate(raw, BASE, "Ana", "el seis de diciembre")
    assert out == BASE


def test_validate_accepts_clean_lines_and_never_touches_facts():
    raw = {"cover": "Ana te invita: el seis de diciembre, una noche para recordar.", "photo": ["Cada instante cuenta.", "Risas y abrazos."],
           "closing": "Gracias por ser parte.", "date": "otra fecha"}
    out = ai_script.validate(raw, BASE, "Ana", "el seis de diciembre")
    assert out["photo"] == ["Cada instante cuenta.", "Risas y abrazos."] and out["closing"] == "Gracias por ser parte."
    assert out["cover"].startswith("Ana te invita") and out["date"] == BASE["date"]


def test_validate_cover_must_keep_name_and_date():
    out = ai_script.validate({"cover": "Una noche especial."}, BASE, "Ana", "el seis de diciembre")
    assert out["cover"] == BASE["cover"]


def test_improve_falls_back(monkeypatch):
    monkeypatch.setattr(ai_script.settings, "AI_API_KEY", "")
    assert ai_script.improve(BASE, {"name": "Ana"}) == BASE
    for attr, val in (("AI_API_KEY", "k"), ("AI_BASE_URL", "https://llm.test/v1"), ("AI_MODEL", "m")):
        monkeypatch.setattr(ai_script.settings, attr, val)

    def boom(messages):
        raise OSError("sin red")
    monkeypatch.setattr(ai_script, "_chat", boom)
    assert ai_script.improve(BASE, {"name": "Ana", "spoken_date": "el seis de diciembre"}) == BASE
    monkeypatch.setattr(ai_script, "_chat", lambda m: "no es json")
    assert ai_script.improve(BASE, {"name": "Ana", "spoken_date": "el seis de diciembre"}) == BASE
    monkeypatch.setattr(ai_script, "_chat", lambda m: 'texto {"photo": ["Un momento hermoso.", "Otro momento."]} fin')
    out = ai_script.improve(BASE, {"name": "Ana", "spoken_date": "el seis de diciembre"})
    assert out["photo"] == ["Un momento hermoso.", "Otro momento."] and out["cover"] == BASE["cover"]
