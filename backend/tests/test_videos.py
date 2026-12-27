import time
from datetime import datetime, timezone

import pytest

from app import album, auth, plans, store, videos
from test_plans import client, new_event, register

JPG = b"\xff\xd8\xff\xe0" + b"0" * 64


class FakeService:
    """Stands in for the render service: records the calls and answers what a real one would."""

    def __init__(self):
        self.calls, self.down, self.state = [], False, {"state": "running", "progress": 30, "error": ""}

    def __call__(self, method, path, body=None, timeout=8):
        if self.down:
            raise videos.VideoDown()
        self.calls.append((method, path, body))
        if method == "POST":
            return {"state": "queued"}
        return dict(self.state)


@pytest.fixture(autouse=True)
def svc(monkeypatch):
    auth._hits.clear()
    auth._fails.clear()
    fake = FakeService()
    monkeypatch.setattr(videos, "_call", fake)
    return fake


def make(plan="evento"):
    c = client()
    register(c)
    ev = new_event(c)
    if plan != "gratis":
        store.apply_plan(ev["id"], plan)
    return c, store.get(ev["id"])


def test_plan_flag():
    assert plans.get("gratis")["event_video"] is False
    assert plans.get("evento")["event_video"] is True and plans.get("pro")["event_video"] is True
    assert plans.limits(plans.get("evento"))["event_video"] is True


def test_free_plan_blocked(svc):
    c, ev = make("gratis")
    r = c.post(f"/api/events/{ev['id']}/video")
    assert r.status_code == 403 and r.json()["code"] == "plan" and "plan Básico" in r.json()["detail"]
    assert c.get(f"/api/events/{ev['id']}/video").status_code == 403
    assert svc.calls == []


def test_owner_only():
    c, ev = make()
    other = client()
    register(other)
    assert other.post(f"/api/events/{ev['id']}/video").status_code == 404
    assert client().post(f"/api/events/{ev['id']}/video").status_code == 401


def test_start_and_status(svc):
    c, ev = make()
    assert c.get(f"/api/events/{ev['id']}/video").json()["state"] == "none"
    r = c.post(f"/api/events/{ev['id']}/video")
    assert r.status_code == 200 and r.json()["state"] in ("queued", "running")
    method, path, body = svc.calls[0]
    assert (method, path) == ("POST", "/render")
    assert body["job"]["event_id"] == ev["id"] and body["job"]["formats"] == ["9x16", "16x9"]
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["state"] == "running" and s["progress"] == 30 and s["files"] == {}
    svc.state = {"state": "done", "progress": 100, "error": ""}
    out = videos.VIDEOS_DIR / ev["id"]
    (out / "9x16.mp4").write_bytes(b"x" * 10)
    (out / "poster.jpg").write_bytes(JPG)
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["state"] == "done" and list(s["files"]) == ["9x16"] and s["poster"].endswith("/video/poster.jpg")
    f = c.get(s["files"]["9x16"])
    assert f.status_code == 200 and f.headers["content-type"] == "video/mp4" and f.content == b"x" * 10
    assert "attachment" in c.get(s["files"]["9x16"] + "?download=1").headers["content-disposition"]
    assert c.get(f"/api/events/{ev['id']}/video/16x9.mp4").status_code == 404
    assert c.get(f"/api/events/{ev['id']}/video/jobs.json").status_code == 404
    assert client().get(s["files"]["9x16"]).status_code == 401


def test_one_active_per_event(svc):
    c, ev = make()
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200
    r = c.post(f"/api/events/{ev['id']}/video")
    assert r.status_code == 409 and r.json()["code"] == "video_busy"
    assert sum(1 for x in svc.calls if x[0] == "POST") == 1


def test_three_per_day(svc):
    c, ev = make()
    for _ in range(3):
        assert c.post(f"/api/events/{ev['id']}/video").status_code == 200
        svc.state = {"state": "done", "progress": 100, "error": ""}
        c.get(f"/api/events/{ev['id']}/video")          # closes the active job
    r = c.post(f"/api/events/{ev['id']}/video")
    assert r.status_code == 429 and r.json()["code"] == "video_limit"
    # a day later the oldest ones don't count any more
    jobs = videos._read(ev["id"])
    for j in jobs:
        j["ts"] -= 90000
    videos._write(ev["id"], jobs)
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200


def test_service_down_is_503(svc):
    c, ev = make()
    svc.down = True
    r = c.post(f"/api/events/{ev['id']}/video")
    assert r.status_code == 503 and "no está disponible" in r.json()["detail"]
    assert videos._read(ev["id"]) == []                  # nothing is left queued
    svc.down = False
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200
    svc.down = True
    assert c.get(f"/api/events/{ev['id']}/video").status_code == 503


def test_lost_job_is_closed(svc):
    c, ev = make()
    c.post(f"/api/events/{ev['id']}/video")
    svc.state = {"_status": 404}
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["state"] == "error" and "interrumpió" in s["error"]
    svc.state = {"state": "running", "progress": 1, "error": ""}
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200


def test_spec_with_and_without_photos():
    c, ev = make()
    ev = store.get(ev["id"])
    cfg = ev["config"]
    cfg["sections"]["gallery"]["images"] = []
    cfg["sections"]["media"] = {"enabled": True, "kind": "video", "video": {}}
    cfg["meta"]["image"] = ""
    cfg["event"] = {"tz": "-05:00", "date": "2026-12-06", "time": "15:30", "venue": "Casa", "address": "Calle 1"}
    cfg["theme"] = {"preset": "gala"}
    store.save(ev["id"], config=cfg)
    ev = store.get(ev["id"])
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    spec = videos.build_spec(ev, plans.get("gratis"), now)
    assert spec["photos"] == [] and spec["brand"] is True
    assert spec["when"] == "domingo 6 de diciembre de 2026" and spec["time"] == "3:30 p. m." and spec["days_left"] == 8
    assert spec["venue"] == "Casa" and spec["theme"]["dark"] is True and spec["theme"]["primary"] == "#d4af37"
    assert videos.build_spec(ev, plans.get("pro"), now)["brand"] is False
    # album photos go in as local paths of /data; at most 8, no URLs
    for i in range(10):
        album.add(ev["id"], JPG + bytes([i]), "jpg", f"Invitado {i}")
    spec = videos.build_spec(store.get(ev["id"]), plans.get("evento"), now)
    assert len(spec["photos"]) == videos.MAX_PHOTOS
    assert all(p["src"].startswith("data/album/" + ev["id"] + "/") for p in spec["photos"])
    assert spec["photos"][0]["caption"].startswith("Invitado")
    # past or missing date: no countdown
    cfg["event"]["date"] = "2026-01-01"
    store.save(ev["id"], config=cfg)
    assert videos.build_spec(store.get(ev["id"]), plans.get("evento"), now)["days_left"] is None


def test_local_ref_rejects_outside_paths():
    assert videos.local_ref("https://example.com/a.jpg") is None
    assert videos.local_ref("/media/abcdef123/../../x.jpg") is None
    assert videos.local_ref("/assets/../backend/app/main.py") is None
    assert videos.local_ref("/assets/fotos/globos.jpg") == "web/assets/fotos/globos.jpg"


# ---------- Phase 5b: narrated voice and music ----------

AUDIO = {"voice": True, "music": True}


@pytest.fixture
def fal(monkeypatch):
    monkeypatch.setattr(videos, "FAL_KEY", "test-key-not-real")


def test_audio_plan_flag():
    assert plans.get("gratis")["event_video_audio"] is False
    assert plans.get("evento")["event_video_audio"] is False
    assert plans.get("pro")["event_video_audio"] is True
    assert plans.limits(plans.get("evento"))["event_video_audio"] is False
    assert plans.limits(plans.get("pro"))["event_video_audio"] is True


def test_audio_needs_pro(svc, fal):
    c, ev = make("evento")
    r = c.post(f"/api/events/{ev['id']}/video", json={"voice": True})
    assert r.status_code == 403 and r.json()["code"] == "plan" and "plan Premium" in r.json()["detail"]
    assert svc.calls == []
    assert c.post(f"/api/events/{ev['id']}/video", json={"voice": False, "music": False}).status_code == 200   # no audio: allowed
    body = svc.calls[0][2]
    assert body["job"]["voice"] is False and body["job"]["music"] is False and "script" not in body["spec"]


def test_audio_without_fal_key_is_503(svc, monkeypatch):
    monkeypatch.setattr(videos, "FAL_KEY", "")
    c, ev = make("pro")
    r = c.post(f"/api/events/{ev['id']}/video", json={"music": True})
    assert r.status_code == 503 and r.json()["code"] == "audio_down" and "sin audio" in r.json()["detail"]
    assert svc.calls == [] and videos._read(ev["id"]) == []
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200       # without audio it still works


def test_audio_request_goes_to_service(svc, fal):
    c, ev = make("pro")
    assert c.get(f"/api/events/{ev['id']}").json()["limits"]["event_video_audio"] is True
    assert c.post(f"/api/events/{ev['id']}/video", json=AUDIO).status_code == 200
    _, _, body = svc.calls[0]
    assert body["job"]["voice"] is True and body["job"]["music"] is True
    assert body["spec"]["audio"]["music_style"] in ("calido", "elegante")
    assert set(body["spec"]["script"]) == {"cover", "photo", "date", "countdown", "details", "program", "dress", "closing"}


def test_audio_limit_two_per_day(svc, fal):
    c, ev = make("pro")
    for _ in range(2):
        assert c.post(f"/api/events/{ev['id']}/video", json={"voice": True}).status_code == 200
        svc.state = {"state": "done", "progress": 100, "error": ""}
        c.get(f"/api/events/{ev['id']}/video")
    r = c.post(f"/api/events/{ev['id']}/video", json={"music": True})
    assert r.status_code == 429 and r.json()["code"] == "video_audio_limit"
    assert c.post(f"/api/events/{ev['id']}/video").status_code == 200       # the third (no audio) still fits the daily 3


def test_warning_from_service_is_reported(svc, fal):
    c, ev = make("pro")
    c.post(f"/api/events/{ev['id']}/video", json=AUDIO)
    svc.state = {"state": "done", "progress": 100, "error": "", "warning": "No se pudo generar la voz narrada; el video se entregó sin ese audio."}
    s = c.get(f"/api/events/{ev['id']}/video").json()
    assert s["state"] == "done" and "sin ese audio" in s["warning"]


def test_spanish_numbers_and_dates():
    assert [videos.num_es(n) for n in (0, 8, 21, 31, 100, 101, 1000, 2026)] == [
        "cero", "ocho", "veintiuno", "treinta y uno", "cien", "ciento uno", "mil", "dos mil veintiséis"]
    assert videos._count_es(21) == "veintiún" and videos._count_es(1) == "un" and videos._count_es(41) == "cuarenta y un"
    when = videos._when({"date": "2026-12-06"}, datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc))
    assert when["spoken"] == "domingo seis de diciembre de dos mil veintiséis"
    assert videos._when({"date": "2026-12-01"})["spoken"].startswith("martes primero de diciembre")


def test_script_with_everything():
    s = videos.build_script("Ana y Luis", "domingo seis de diciembre de dos mil veintiséis", 8, "Casa Blanca", 3)
    assert s["cover"] == "Ana y Luis. Te invitamos a celebrar con nosotros, el domingo seis de diciembre de dos mil veintiséis."
    assert len(s["photo"]) == 3 and all(s["photo"])
    assert s["date"] == "Faltan ocho días. Te esperamos en Casa Blanca."
    assert "Confirma tu asistencia" in s["closing"]
    assert videos.build_script("A", "x", 1, "", 0)["date"] == "Falta un día."
    assert videos.build_script("A", "x", 0, "", 0)["date"].startswith("¡Hoy")


def test_script_without_date_or_venue():
    s = videos.build_script("", "", None, "", 0)
    assert s["cover"] == "Te invitamos a celebrar con nosotros."
    assert s["date"] == "" and s["photo"] == []
    s = videos.build_script("Ana", "", None, "Casa", 2)
    assert s["cover"] == "Ana. Te invitamos a celebrar con nosotros." and s["date"] == "Te esperamos en Casa."
    assert not any(ch.isdigit() for ch in videos.build_script("Ana", "lunes uno de enero", 5, "Casa", 2)["date"])


def test_spec_script_uses_real_event_data():
    c, ev = make("pro")
    cfg = ev["config"]
    cfg["event"] = {"tz": "-05:00", "date": "2026-12-06", "time": "15:30", "venue": "", "address": ""}
    cfg["sections"]["header"]["names"] = "Ana y Luis"
    store.save(ev["id"], config=cfg)
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    spec = videos.build_spec(store.get(ev["id"]), plans.get("pro"), now, audio={"voice": True})
    assert spec["script"]["cover"].startswith("Ana y Luis. Te invitamos") and "dos mil veintiséis" in spec["script"]["cover"]
    assert spec["script"]["date"] == "Faltan ocho días."          # no venue: no place phrase
    assert spec["audio"] == {"voice": True, "music": False, "music_style": spec["audio"]["music_style"]}
    assert "script" not in videos.build_spec(store.get(ev["id"]), plans.get("pro"), now, audio={"music": True})
    assert "audio" not in videos.build_spec(store.get(ev["id"]), plans.get("pro"), now)
