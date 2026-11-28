import io
import time
import zipfile

import pytest

from app import album, auth, plans, store
from test_plans import admin_client, client, new_event, register, save

JPG = b"\xff\xd8\xff\xe0" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@pytest.fixture(autouse=True)
def _reset():
    auth._hits.clear()
    auth._fails.clear()


def make(plan="evento", enabled=True, challenges=None):
    c = client()
    register(c)
    ev = new_event(c)
    if plan != "gratis":
        store.apply_plan(ev["id"], plan)
    if enabled:
        cfg = store.get(ev["id"])["config"]
        cfg["album"] = {"enabled": True, **({"challenges": challenges} if challenges is not None else {})}
        store.save(ev["id"], config=cfg)
    return c, store.get(ev["id"])


def up(c, ev, data=JPG, **params):
    return c.post(f"/api/i/{ev['slug']}/album", params=params, content=data)


def test_plans_have_album():
    assert plans.get("gratis")["album"] is False and plans.get("gratis")["album_max"] == 0
    assert plans.get("evento")["album_max"] == 150 and plans.get("pro")["album_max"] == 600
    assert plans.limits(plans.get("pro"))["album_max"] == 600


def test_upload_list_file_delete():
    c, ev = make(challenges=["Selfie con los novios"])
    r = up(client(), ev, name="Luis", challenge="Selfie con los novios")
    assert r.status_code == 200, r.text
    pid, url = r.json()["id"], r.json()["url"]
    pub = client().get(f"/api/i/{ev['slug']}/album").json()
    assert len(pub) == 1 and pub[0]["name"] == "Luis" and pub[0]["challenge"] == "Selfie con los novios"
    f = client().get(url)
    assert f.status_code == 200 and f.headers["content-type"] == "image/jpeg"
    assert f.headers["x-content-type-options"] == "nosniff" and "604800" in f.headers["cache-control"]
    assert client().get(f"/album/{ev['id']}/../x.jpg").status_code in (404, 405)
    assert client().get(f"/album/{ev['id']}/index.json").status_code == 404
    panel = c.get(f"/api/events/{ev['id']}/album").json()
    assert panel["count"] == 1 and panel["max"] == 150
    assert c.delete(f"/api/events/{ev['id']}/album/{pid}").status_code == 200
    assert c.delete(f"/api/events/{ev['id']}/album/{pid}").status_code == 404
    assert client().get(url).status_code == 404
    assert c.get(f"/api/events/{ev['id']}/album").json()["count"] == 0


def test_png_ok_and_svg_rejected():
    _, ev = make()
    assert up(client(), ev, PNG).status_code == 200
    assert up(client(), ev, SVG).status_code == 415
    assert up(client(), ev, b"GIF89a" + b"0" * 20).status_code == 415


def test_too_big():
    _, ev = make()
    assert up(client(), ev, JPG + b"0" * (4 * 1024 * 1024)).status_code == 413


def test_album_max(monkeypatch):
    _, ev = make()
    monkeypatch.setitem(plans.get("evento"), "album_max", 2)
    assert up(client(), ev).status_code == 200
    assert up(client(), ev).status_code == 200
    r = up(client(), ev)
    assert r.status_code == 409 and r.json()["code"] == "album_full"


def test_free_plan_and_disabled_403():
    _, ev = make("gratis")
    assert up(client(), ev).status_code == 403
    assert client().get(f"/api/i/{ev['slug']}/album").json() == []
    _, ev2 = make("evento", enabled=False)
    assert up(client(), ev2).status_code == 403


def test_rate_limit():
    _, ev = make()
    for _ in range(30):
        assert up(client(), ev).status_code == 200
    assert up(client(), ev).status_code == 429


def test_expired_410():
    _, ev = make()
    ev["expires_at"] = time.time() - 10
    store._write(ev)
    assert up(client(), ev).status_code == 410
    assert client().get(f"/api/i/{ev['slug']}/album").status_code == 410


def test_zip_even_if_expired():
    c, ev = make()
    up(client(), ev)
    up(client(), ev, PNG)
    ev = store.get(ev["id"])
    ev["expires_at"] = time.time() - 10
    store._write(ev)
    r = c.get(f"/api/events/{ev['id']}/album.zip")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    names = sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert names == ["foto-001.jpg", "foto-002.png"]


def test_panel_permissions():
    c, ev = make()
    pid = up(client(), ev).json()["id"]
    other = client()
    register(other)
    assert other.get(f"/api/events/{ev['id']}/album").status_code == 404
    assert other.get(f"/api/events/{ev['id']}/album.zip").status_code == 404
    assert other.delete(f"/api/events/{ev['id']}/album/{pid}").status_code == 404
    assert client().get(f"/api/events/{ev['id']}/album").status_code in (401, 403)
    assert admin_client().get(f"/api/events/{ev['id']}/album").status_code == 200


def test_public_config_effective_flag_and_delete_cleanup():
    c, ev = make()
    assert client().get(f"/api/i/{ev['slug']}").json()["album"]["enabled"] is True
    up(client(), ev)
    assert album.count(ev["id"]) == 1
    dup = c.post(f"/api/events/{ev['id']}/duplicate").json()
    assert album.count(dup["id"]) == 0
    assert c.delete(f"/api/events/{ev['id']}").status_code == 200
    assert album.count(ev["id"]) == 0 and not (album.ALBUM_DIR / ev["id"]).exists()


def test_challenges_sanitized_on_save():
    long = "x" * 120
    ch = ["  Selfie  con los novios ", "", "Selfie con los novios", long, 7] + [f"Reto {i}" for i in range(30)]
    c, ev = make(challenges=ch)
    got = store.get(ev["id"])["config"]["album"]["challenges"]
    assert got[0] == "Selfie con los novios" and got[1] == "x" * 80 and got[2] == "7"
    assert len(got) == 20 and len(set(got)) == 20 and all(0 < len(x) <= 80 for x in got)
    assert store.clean_challenges("nope") == []


def test_challenge_valid_saved_invented_dropped():
    c, ev = make(challenges=["Brindis con tres personas"])
    ok = up(client(), ev, challenge="Brindis con tres personas")
    assert ok.status_code == 200 and ok.json()["challenge"] == "Brindis con tres personas"
    bad = up(client(), ev, challenge="Reto inventado")
    assert bad.status_code == 200 and bad.json()["challenge"] == ""
    none = up(client(), ev)
    assert none.json()["challenge"] == ""


def test_challenge_dropped_without_event_challenges():
    c, ev = make()
    assert up(client(), ev, challenge="Lo que sea").json()["challenge"] == ""


def test_panel_summary_by_challenge():
    c, ev = make(challenges=["A", "B"])
    for ch in ("A", "A", "B", "", "zzz"):
        assert up(client(), ev, challenge=ch).status_code == 200
    d = c.get(f"/api/events/{ev['id']}/album").json()
    assert d["by_challenge"] == {"A": 2, "B": 1} and d["count"] == 5
