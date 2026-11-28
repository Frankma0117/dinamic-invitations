import json
from datetime import date

import pytest

from app import auth, reminders, rsvp, store
from test_plans import client, new_event, register

D = date(2026, 12, 20)


MADE: list = []


def make(plan="evento", event_date="2026-12-27", guests=None, notify=None):
    c = client()
    register(c)
    ev = new_event(c)
    if plan != "gratis":
        store.apply_plan(ev["id"], plan)
    cfg = store.get(ev["id"])["config"]
    cfg.setdefault("event", {})["date"] = event_date
    cfg["guests"] = guests if guests is not None else [
        {"name": "Ana Gómez", "slug": "ana-gomez"}, {"name": "Luis Pérez", "slug": "luis-perez"}]
    cfg["notify"] = notify if notify is not None else {"enabled": True, "phone": "573001112233"}
    store.save(ev["id"], config=cfg)
    MADE.append(ev["id"])
    return c, store.get(ev["id"])


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    auth._hits.clear()
    MADE.clear()
    real = store.all_events
    monkeypatch.setattr(reminders.store, "all_events", lambda: [e for e in real() if e["id"] in MADE])
    monkeypatch.setattr(reminders, "CANIX_URL", "http://canix.test")
    monkeypatch.setattr(reminders, "CANIX_KEY", "k-secret")
    monkeypatch.setattr(reminders, "REMINDERS_FILE", tmp_path / "reminders.json")
    monkeypatch.setattr(reminders, "_blocked_day", None)


def test_due():
    ev = lambda d: {"config": {"event": {"date": d}}}
    assert reminders.due(ev("2026-12-27"), D) == 7
    assert reminders.due(ev("2026-12-22"), D) == 2
    assert reminders.due(ev("2026-12-21"), D) is None
    assert reminders.due(ev("2026-12-19"), D) is None
    assert reminders.due(ev(""), D) is None and reminders.due({"config": {}}, D) is None


def test_pending_by_slug_and_name():
    _, ev = make(guests=[{"name": "Ana Gómez", "slug": "ana-gomez"}, {"name": "Luis Pérez", "slug": "luis-perez"},
                         {"name": "María", "slug": "maria"}])
    assert reminders.pending(ev) == ["Ana Gómez", "Luis Pérez", "María"]
    rsvp.submit(ev["id"], guest="ana-gomez", name="Ana Gómez", attending=True, seats=1, note="", ip_hash="x")
    rsvp.submit(ev["id"], guest="", name="luis perez", attending=False, seats=0, note="", ip_hash="x")
    assert reminders.pending(ev) == ["María"]


def test_sanitize_notify():
    _, ev = make(notify={"enabled": True, "phone": "+57 300-111 2233"})
    assert ev["config"]["notify"] == {"enabled": True, "phone": "573001112233"}
    _, ev = make(notify={"enabled": True, "phone": "123"})
    assert ev["config"]["notify"] == {"enabled": False, "phone": ""}
    _, ev = make(notify={"enabled": "yes", "phone": ["x"], "extra": 1})
    assert ev["config"]["notify"] == {"enabled": False, "phone": ""}


def test_run_once_sends_once(monkeypatch):
    _, ev = make()
    calls = []
    monkeypatch.setattr(reminders, "send", lambda phone, title, text: calls.append((phone, title, text)) or "ok")
    assert reminders.run_once(D) == 1
    assert reminders.run_once(D) == 0                         # deduplicated
    assert len(calls) == 1 and calls[0][0] == "573001112233"
    assert "Faltan 7 días" in calls[0][2] and "Han confirmado 0 de 2" in calls[0][2] and "Ana Gómez" in calls[0][2]
    assert json.loads(reminders.REMINDERS_FILE.read_text())[ev["id"]] == [7]
    assert reminders.run_once(date(2026, 12, 25)) == 1        # the 2-day one is separate
    assert json.loads(reminders.REMINDERS_FILE.read_text())[ev["id"]] == [7, 2]


def test_run_once_skips(monkeypatch):
    calls = []
    monkeypatch.setattr(reminders, "send", lambda *a: calls.append(a) or "ok")
    make(plan="gratis")
    make(notify={"enabled": False, "phone": "573001112233"})
    ev = make(guests=[{"name": "Ana", "slug": "ana"}])[1]
    rsvp.submit(ev["id"], guest="ana", name="Ana", attending=True, seats=1, note="", ip_hash="x")
    assert reminders.run_once(D) == 0 and not calls
    monkeypatch.setattr(reminders, "CANIX_KEY", "")
    make()
    assert reminders.run_once(D) == 0 and not calls


def test_failures_not_marked(monkeypatch):
    _, ev = make()
    monkeypatch.setattr(reminders, "send", lambda *a: "error")
    assert reminders.run_once(D) == 0 and not reminders.REMINDERS_FILE.exists()
    monkeypatch.setattr(reminders, "send", lambda *a: "blocked")
    assert reminders.run_once(D) == 0 and reminders._blocked_day == D


def test_send_http(monkeypatch):
    seen = {}

    class R:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout=0):
        seen.update(url=req.full_url, auth=req.get_header("Authorization"), body=json.loads(req.data))
        return R()
    monkeypatch.setattr(reminders.urllib.request, "urlopen", fake)
    assert reminders.send("573001112233", "t", "x") == "ok"
    assert seen["url"] == "http://canix.test/api/v1/messages" and seen["auth"] == "Bearer k-secret"
    assert seen["body"] == {"title": "t", "text": "x", "to": "573001112233"}


def test_test_endpoint(monkeypatch):
    c, ev = make()
    monkeypatch.setattr(reminders, "send", lambda *a: "ok")
    r = c.post(f"/api/events/{ev['id']}/notify/test")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert c.post(f"/api/events/{ev['id']}/notify/test").status_code == 429     # once per 10 min
    c2, ev2 = make(plan="gratis")
    assert c2.post(f"/api/events/{ev2['id']}/notify/test").status_code == 403
