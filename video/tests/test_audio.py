import shutil
import subprocess
from pathlib import Path

import pytest

import audio

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
SCRIPT = {"cover": "Ana y Luis. Te invitamos a celebrar con nosotros.", "photo": ["Una foto.", "Otra foto."],
          "date": "", "closing": "Confirma tu asistencia. ¡Te esperamos!"}


def tone(path: Path, seconds: float, freq: int = 440):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
                    "-ac", "1", str(path)], check=True)


def test_cache_key_is_stable_and_depends_on_text():
    assert audio.cache_key("hola") == audio.cache_key("hola")
    assert audio.cache_key("hola") != audio.cache_key("hola.")
    assert audio.cache_key("hola") != audio.cache_key("hola", voice="Brian")
    assert len(audio.cache_key("hola")) == 64


def test_script_lines_skip_empty_and_duplicates():
    s = dict(SCRIPT, photo=["Una foto.", "Una foto.", " "])
    assert audio.script_lines(s) == [SCRIPT["cover"], "Una foto.", SCRIPT["closing"]]


def test_scene_needs_adds_lead_and_air():
    durs = {SCRIPT["cover"]: 4.0, "Una foto.": 2.0, "Otra foto.": 3.0, SCRIPT["closing"]: 3.5}
    n = audio.scene_needs(SCRIPT, durs)
    assert n["cover"] == pytest.approx(audio.LEAD["cover"] + 4.0 + audio.AIR)
    assert n["photo"] == [pytest.approx(audio.LEAD_DEFAULT + 2.0 + audio.AIR), pytest.approx(audio.LEAD_DEFAULT + 3.0 + audio.AIR)]
    assert n["date"] == 0.0                                   # no line: the scene keeps its normal length
    assert n["closing"] == pytest.approx(audio.LEAD_DEFAULT + 3.5 + audio.AIR)


def test_placements_follow_stage_scenes():
    scenes = [{"kind": "cover", "idx": 0, "start": 0}, {"kind": "photo", "idx": 0, "start": 7.2}, {"kind": "photo", "idx": 1, "start": 11.4},
              {"kind": "photo", "idx": 2, "start": 15.6}, {"kind": "date", "idx": 0, "start": 19.8}, {"kind": "closing", "idx": 0, "start": 25}]
    p = audio.placements(SCRIPT, scenes)
    assert [t for t, _ in p] == [SCRIPT["cover"], "Una foto.", "Otra foto.", "Una foto.", SCRIPT["closing"]]   # photo 3 cycles, empty date skipped
    assert [round(a, 2) for _, a in p] == [1.5, 8.0, 12.2, 16.4, 25.8]


def test_mix_command_voice_music_ducking_and_loudnorm():
    cmd = audio.mix_command([(Path("a.mp3"), 1.5), (Path("b.mp3"), 8.0)], Path("m.mp3"), 30.0, Path("out.m4a"))
    f = cmd[cmd.index("-filter_complex") + 1]
    assert "adelay=1500|1500" in f and "adelay=8000|8000" in f
    assert "sidechaincompress" in f and "loudnorm=I=-16" in f and "atrim=0:30.00" in f
    assert cmd.count("-stream_loop") == 1 and cmd[-1] == "out.m4a"
    only_music = audio.mix_command([], Path("m.mp3"), 30.0, Path("out.m4a"))
    assert "sidechaincompress" not in only_music[only_music.index("-filter_complex") + 1]
    only_voice = audio.mix_command([(Path("a.mp3"), 1.5)], None, 30.0, Path("out.m4a"))
    assert "-stream_loop" not in only_voice and "[voice]atrim" in only_voice[only_voice.index("-filter_complex") + 1]
    assert audio.mux_command(Path("v.mp4"), Path("a.m4a"), Path("o.mp4"))[-1] == "o.mp4"


def test_missing_key_is_a_safe_error(monkeypatch):
    monkeypatch.delenv("FAL_KEY", raising=False)
    with pytest.raises(audio.AudioError) as e:
        audio._fal_post("x", {}, 1)
    assert "clave" in str(e.value)


def test_download_only_from_fal_hosts(tmp_path):
    for url in ("http://v3.fal.media/a.mp3", "https://evil.example.com/a.mp3", "https://fal.media.evil.com/a.mp3"):
        with pytest.raises(audio.AudioError):
            audio._download(url, tmp_path / "x", 1)


def test_prepare_failure_keeps_going_with_spanish_warning(tmp_path):
    def boom(endpoint, body, timeout):
        raise OSError("sin red")
    spec = {"script": SCRIPT, "audio": {"music_style": "calido"}}
    ctx = audio.prepare(spec, True, True, tmp_path, post=boom)
    assert ctx["voice"] == {} and ctx["music"] is None and "timing" not in spec
    assert audio.warning_text(ctx) == "No se pudo generar la voz narrada ni la música; el video se entregó sin ese audio."
    assert "FAL" not in audio.warning_text(ctx)


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_prepare_caches_and_stretches_timing(tmp_path, monkeypatch):
    calls = []

    def post(endpoint, body, timeout):
        calls.append(endpoint)
        return {"audio": {"url": "https://v3.fal.media/x.mp3"}, "audio_file": {"url": "https://v3.fal.media/x.mp3"}}

    def fake_download(url, dest, timeout):
        tone(dest.with_suffix(".wav"), 3.0)
        dest.with_suffix(".wav").replace(dest)

    monkeypatch.setattr(audio, "_download", fake_download)
    spec = {"script": SCRIPT, "audio": {"music_style": "elegante"}}
    ctx = audio.prepare(spec, True, True, tmp_path, post=post)
    assert ctx["warnings"] == [] and ctx["music"].name == "music-elegante.mp3"
    n_calls = len(calls)
    assert n_calls == 4 + 1                                   # cover, 2 photo lines, closing + music
    # atempo 0.93 stretches a 3 s tone to ~3.2 s; each scene needs lead + that + air
    assert spec["timing"]["cover"] == pytest.approx(audio.LEAD["cover"] + 3 / audio.SLOW + audio.AIR, abs=0.15)
    assert spec["timing"]["date"] == 0.0 and len(spec["timing"]["photo"]) == 2
    audio.prepare({"script": SCRIPT, "audio": {"music_style": "elegante"}}, True, True, tmp_path, post=post)
    assert len(calls) == n_calls                              # second run: everything comes from the cache


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_real_mix_and_mux_with_synthetic_tones(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=160x90:r=10:d=6",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    voice, music = tmp_path / "voice.mp3", tmp_path / "music.mp3"
    tone(voice, 2.0, 300)
    tone(music, 4.0, 220)
    ctx = {"voice": {SCRIPT["cover"]: voice, SCRIPT["closing"]: voice}, "music": music, "script": SCRIPT, "warnings": []}
    scenes = [{"kind": "cover", "idx": 0, "start": 0}, {"kind": "closing", "idx": 0, "start": 3}]
    out = tmp_path / "out.mp4"
    audio.add_audio(ctx, scenes, 6.0, video, out)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True, check=True).stdout.split()
    assert sorted(probe) == ["audio", "video"]
    assert audio.duration(out) == pytest.approx(6.0, abs=0.4)
    assert not list(tmp_path.glob("*.track.m4a"))
    only_music = tmp_path / "m.mp4"
    audio.add_audio(dict(ctx, voice={}), scenes, 6.0, video, only_music)
    assert only_music.stat().st_size > 0
    with pytest.raises(audio.AudioError):
        audio.add_audio(dict(ctx, voice={}, music=None), scenes, 6.0, video, tmp_path / "x.mp4")


def test_script_lines_and_needs_cover_new_scenes():
    s = dict(SCRIPT, countdown="Faltan 10 días.", details="Te esperamos en el salón.", program="El programa del día: misa.", dress="Código de vestimenta: formal.")
    lines = audio.script_lines(s)
    assert lines[-1] == SCRIPT["closing"] and lines.index("Faltan 10 días.") < lines.index("Te esperamos en el salón.") < lines.index("Código de vestimenta: formal.")
    n = audio.scene_needs(s, {"Faltan 10 días.": 2.0, "Te esperamos en el salón.": 3.0})
    assert n["countdown"] > 0 and n["details"] > 0 and n["program"] == 0.0 and n["dress"] == 0.0
    p = audio.placements(s, [{"kind": "details", "idx": 0, "start": 10}, {"kind": "program", "idx": 0, "start": 20}])
    assert [t for t, _ in p] == ["Te esperamos en el salón.", "El programa del día: misa."]
