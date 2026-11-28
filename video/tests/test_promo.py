"""Spec del reel de publicidad: duración, rótulos y límites de texto (sin navegador ni red)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "promo"))
import spec as promo  # noqa: E402


def test_duracion_total_del_reel():
    s = promo.build_spec()
    assert 35 <= promo.total(s) <= 48


def test_cada_escena_tiene_subtitulo_y_rotulos():
    s = promo.build_spec()
    assert s["scenes"][0]["kind"] == "hook" and s["scenes"][-1]["kind"] == "outro"
    for sc in s["scenes"]:
        assert sc["sub"].strip()
        if sc["kind"] == "phone":
            assert sc["kicker"].strip() and sc["callouts"]
            assert (promo.SHOTS / Path(sc["shot"]).name).is_file()
            for c in sc["callouts"]:
                assert c["label"].strip() and len(c["label"].split()) <= promo.MAX_LABEL_WORDS
                x, y, w, h = c["box"]
                assert 0 <= x and 0 <= y and w > 0 and h > 0 and x + w <= 1.01 and y + h <= 1.01


def test_textos_dentro_del_limite():
    s = promo.build_spec()
    for sc in s["scenes"]:
        assert len(sc["sub"]) <= promo.MAX_SUB
        assert len(sc.get("kicker", "")) <= 28
    assert promo.URL in s["scenes"][-1]["sub"] and promo.URL == s["scenes"][-1]["url"]


def test_con_voz_la_escena_se_alarga():
    s0 = promo.build_spec()
    d = {sc["sub"]: 9.0 for sc in s0["scenes"]}
    s1 = promo.build_spec(d)
    assert promo.total(s1) > promo.total(s0)
    assert all(abs(sc["need"] - (sc["lead"] + 9.0 + promo.AIR)) < 0.01 for sc in s1["scenes"])
