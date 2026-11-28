import pytest

from app import auth, store
from test_plans import client, new_event, register
from test_album import make


@pytest.fixture(autouse=True)
def _reset():
    auth._hits.clear()
    auth._fails.clear()


def test_qr_svg_invite_and_album():
    c, ev = make()
    for target in ("invite", "album"):
        r = c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": target})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("image/svg+xml")
        assert "<svg" in r.text and "#1c1a15" in r.text
    # default target is the invitation
    assert c.get(f"/api/events/{ev['id']}/qr.svg").text == c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": "invite"}).text
    assert c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": "invite"}).text != c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": "album"}).text


def test_qr_svg_download_and_bad_target():
    c, ev = make()
    r = c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": "album", "download": 1})
    assert "attachment" in r.headers["content-disposition"] and ev["slug"] in r.headers["content-disposition"]
    assert c.get(f"/api/events/{ev['id']}/qr.svg", params={"target": "otro"}).status_code == 400


def test_qr_svg_permissions():
    c, ev = make()
    other = client()
    register(other)
    assert other.get(f"/api/events/{ev['id']}/qr.svg").status_code == 404
    assert client().get(f"/api/events/{ev['id']}/qr.svg").status_code == 401


def test_print_page():
    c, ev = make()
    for pieza in ("cartel", "tarjetas", "invitacion"):
        r = c.get(f"/panel/imprimir/{ev['id']}", params={"pieza": pieza})
        assert r.status_code == 200 and "print.js" in r.text
    assert c.get(f"/panel/imprimir/{ev['id']}").status_code == 200          # default piece
    assert c.get(f"/panel/imprimir/{ev['id']}", params={"pieza": "xyz"}).status_code == 404


def test_print_page_needs_session_and_ownership():
    c, ev = make()
    r = client().get(f"/panel/imprimir/{ev['id']}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/panel"
    other = client()
    register(other)
    assert other.get(f"/panel/imprimir/{ev['id']}").status_code == 404
