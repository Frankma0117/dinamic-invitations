from datetime import datetime, timezone

import pytest

from app import plans, store, video_kinds, videos
from test_plans import client
from test_videos import JPG, make, svc  # noqa: F401  (svc: autouse fixture of the fake render service)

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def test_every_template_maps_to_a_structure():
    for t in store.TEMPLATES:
        k = video_kinds.get(t)
        assert k["scenes"][0]["kind"] == "cover" and k["scenes"][-1]["kind"] == "closing", t
        assert video_kinds.recommended_photos(t) >= 1 and k["tone"] in video_kinds.TONES
        assert video_kinds.print_texts(t)["album_lead"]
    assert video_kinds.kind_key("no-existe") == "default" and video_kinds.kind_key(None) == "default"
    assert video_kinds.photo_titles("boda")[0] == "Los novios"
    assert video_kinds.recommended_photos("blanco") == video_kinds.MAX_PHOTOS


def test_plan_scenes_drops_empty_and_hands_out_photos():
    full = video_kinds.plan_scenes("boda", n_photos=5, countdown=True, details=True, program=True, dress=True)
    kinds = [s["kind"] for s in full]
    assert kinds[0] == "cover" and kinds[-1] == "closing" and kinds.count("photo") == 5
    assert [s["photo"] for s in full if s["kind"] == "photo"] == [0, 1, 2, 3, 4]
    assert {"countdown", "details", "program", "dress"} <= set(kinds)
    bare = video_kinds.plan_scenes("boda", n_photos=0, countdown=False, details=False, program=False, dress=False)
    assert [s["kind"] for s in bare] == ["cover", "closing"]
    many = video_kinds.plan_scenes("boda", n_photos=8, countdown=False, details=False, program=False, dress=False)
    assert [s["photo"] for s in many if s["kind"] == "photo"] == list(range(8))
    dflt = video_kinds.plan_scenes("blanco", n_photos=2, countdown=True, details=False, program=True, dress=True)
    assert [s["kind"] for s in dflt] == ["cover", "photo", "photo", "date", "closing"]


def test_spec_follows_the_structure_and_own_photos():
    c, ev = make()
    cfg = ev["config"]
    cfg["event"] = {"tz": "-05:00", "date": "2026-12-06", "time": "15:30", "venue": "Casa", "address": "Calle 1"}
    cfg["sections"]["itinerary"] = {"enabled": True, "title": "Itinerario", "items": [{"time": "15:30", "title": "Ceremonia"}, {"time": "17:00", "title": "Brindis"}]}
    cfg["sections"]["dresscode"] = {"enabled": True, "title": "Código", "text": "Formal", "colors": ["#112233"]}
    cfg["sections"]["gallery"]["images"] = []
    cfg["meta"]["image"] = ""
    own = videos.DATA_DIR / "media" / ev["id"]
    own.mkdir(parents=True, exist_ok=True)
    (own / "own.jpg").write_bytes(JPG)
    cfg["video"] = {"show": False, "photos": [{"src": f"/media/{ev['id']}/own.jpg", "caption": "Los novios"}]}
    store.save(ev["id"], config=cfg)
    spec = videos.build_spec(store.get(ev["id"]), plans.get("evento"), NOW, {"voice": True})
    kinds = [s["kind"] for s in spec["scenes"]]
    assert spec["kind"] == "boda" and kinds[0] == "cover" and "program" in kinds and "dress" in kinds and "details" in kinds
    assert [p["caption"] for p in spec["photos"]] == ["Los novios"]
    assert spec["program"][0]["time"] and spec["program"][0]["title"] == "Ceremonia" and spec["dress"]["text"] == "Formal"
    assert set(spec["script"]) >= {"cover", "photo", "countdown", "details", "program", "dress", "closing"}
    assert "Ceremonia" in spec["script"]["program"] and "Formal" in spec["script"]["dress"]


def test_clean_video_whitelist_and_limits():
    raw = {"show": True, "extra": "x", "photos": [
        {"src": "/media/ab12cd/foto.jpg", "caption": "c" * 100, "x": 1},
        {"src": "/media/ab12cd/foto.jpg", "caption": "duplicada"},
        {"src": "https://evil.example.com/a.jpg"}, {"src": "/media/../secreto.jpg"}, "texto", None,
    ] + [{"src": f"/media/ab12cd/f{i}.jpg"} for i in range(12)]}
    out = store.clean_video(raw)
    assert set(out) == {"show", "photos"} and out["show"] is True
    assert len(out["photos"]) == video_kinds.MAX_PHOTOS
    assert out["photos"][0] == {"src": "/media/ab12cd/foto.jpg", "caption": "c" * 60}
    assert all(p["src"].startswith("/media/ab12cd/") for p in out["photos"])
    assert store.clean_video(None) == {"show": False, "photos": []}
    assert store.clean_video({"photos": {"0": {"src": "/media/ab12cd/a.jpg"}}})["photos"][0]["src"] == "/media/ab12cd/a.jpg"


def test_save_cleans_video_config():
    c, ev = make()
    cfg = ev["config"]
    cfg["video"] = {"show": True, "photos": [{"src": "http://evil/x.jpg"}], "otro": 1}
    saved = store.save(ev["id"], config=cfg)
    assert saved["config"]["video"] == {"show": True, "photos": []}


def test_event_api_exposes_kind_and_template():
    c, ev = make()
    d = c.get(f"/api/events/{ev['id']}").json()
    assert d["template"] == "boda" and d["kind"]["key"] == "boda" and d["kind"]["photo_titles"][0] == "Los novios"
    assert d["kind"]["print"]["album_lead"] and d["kind"]["recommended_photos"] == len(d["kind"]["photo_titles"])


def _publish(ev, show):
    cfg = ev["config"]
    cfg["video"] = {"show": show, "photos": []}
    store.save(ev["id"], config=cfg)
    out = videos.VIDEOS_DIR / ev["id"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "9x16.mp4").write_bytes(bytes(range(100)))
    (out / "poster.jpg").write_bytes(JPG)


def test_public_video_endpoint():
    c, ev = make()
    pub, slug = client(), ev["slug"]
    assert pub.get(f"/api/i/{slug}/video/9x16.mp4").status_code == 404           # no video yet
    _publish(ev, show=False)
    assert pub.get(f"/api/i/{slug}/video/9x16.mp4").status_code == 404           # exists but the owner did not turn it on
    assert "_video" not in pub.get(f"/api/i/{slug}").json()
    _publish(ev, show=True)
    r = pub.get(f"/api/i/{slug}/video/9x16.mp4")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and "max-age" in r.headers["cache-control"]
    part = pub.get(f"/api/i/{slug}/video/9x16.mp4", headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == bytes(range(10, 20))
    assert pub.get(f"/api/i/{slug}/video/16x9.mp4").status_code == 404           # format not rendered
    assert pub.get(f"/api/i/{slug}/video/jobs.json").status_code == 404
    assert pub.get(f"/api/i/{slug}/video/poster.jpg").status_code == 200
    assert pub.get("/api/i/no-existe-xyz/video/9x16.mp4").status_code == 404
    cfg = pub.get(f"/api/i/{slug}").json()
    assert cfg["_video"]["files"] == {"9x16": f"/api/i/{slug}/video/9x16.mp4"} and cfg["video"] == {"show": True}


def test_print_texts_default_keeps_the_old_wording():
    t = video_kinds.print_texts("blanco")
    assert t["album_kicker"] == "Álbum de fotos" and t["card_foot"] == "Súbela al álbum" and t["retos"] == []
    assert t["album_lead"] == "Escanea el código y comparte las fotos de la fiesta" and t["invite_caption"] == "Escanea para ver tu invitación"
