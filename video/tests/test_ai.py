import subprocess
from pathlib import Path

import pytest

import ai


def make_photo(path: Path) -> Path:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=320x240", "-frames:v", "1", str(path)], check=True)
    return path


def fake_download(url, dest, timeout):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=96x128:r=25:d=1", "-pix_fmt", "yuv420p", str(dest.with_suffix(".mp4"))], check=True)
    dest.with_suffix(".mp4").replace(dest)


def test_model_default_and_env(monkeypatch):
    monkeypatch.delenv("FAL_VIDEO_MODEL", raising=False)
    assert ai.model() == ai.DEFAULT_MODEL
    monkeypatch.setenv("FAL_VIDEO_MODEL", "fal-ai/ltx-video/image-to-video")
    assert ai.model() == "fal-ai/ltx-video/image-to-video"
    monkeypatch.setenv("FAL_VIDEO_MODEL", "https://evil.example/x?y")
    assert ai.model() == ai.DEFAULT_MODEL


def test_request_body_duration_only_kling():
    assert ai.request_body(ai.DEFAULT_MODEL, b"x")["duration"] == "5"
    assert "duration" not in ai.request_body("fal-ai/ltx-video/image-to-video", b"x")
    assert ai.request_body("a/b", b"x")["image_url"].startswith("data:image/jpeg;base64,")


def test_cache_key_changes_with_model_and_image():
    assert ai.cache_key("a/b", b"1") != ai.cache_key("a/c", b"1")
    assert ai.cache_key("a/b", b"1") != ai.cache_key("a/b", b"2")
    assert ai.cache_key("a/b", b"1") == ai.cache_key("a/b", b"1")


def test_animate_caches(tmp_path):
    photo = make_photo(tmp_path / "p.png")
    calls = []

    def post(endpoint, body, timeout):
        calls.append(endpoint)
        return {"video": {"url": "https://v3.fal.media/files/x.mp4"}}

    a = ai.animate(photo, tmp_path, post=post, download=fake_download)
    b = ai.animate(photo, tmp_path, post=post, download=fake_download)
    assert a == b and a.is_file() and len(calls) == 1


def test_download_rejects_foreign_host(tmp_path):
    for url in ("https://evil.example/x.mp4", "http://v3.fal.media/x.mp4", "https://fal.media.evil.com/x.mp4"):
        with pytest.raises(ai.AiError):
            ai._download(url, tmp_path / "o.mp4", 5)


def test_animate_bad_response_and_post_failure(tmp_path):
    photo = make_photo(tmp_path / "p.png")
    with pytest.raises(ai.AiError):
        ai.animate(photo, tmp_path, post=lambda *a: {"nope": 1}, download=fake_download)

    def boom(*a):
        raise OSError("red")
    with pytest.raises(ai.AiError):
        ai.animate(photo, tmp_path, post=boom, download=fake_download)


def test_prepare_falls_back_with_warning(tmp_path):
    good, bad = make_photo(tmp_path / "g.png"), make_photo(tmp_path / "b.png")
    # distinta imagen para que no compartan caché
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=320x240", "-frames:v", "1", str(bad)], check=True)
    seen = []

    def post(endpoint, body, timeout):
        seen.append(1)
        if len(seen) == 2:
            raise OSError("falla")
        return {"video": {"url": "https://v3.fal.media/files/x.mp4"}}

    progress = []
    clips, failed = ai.prepare([good, bad], tmp_path, tmp_path / "frames", progress.append, post=post, download=fake_download)
    assert failed == 1 and clips[0]["frames"] >= 2 and clips[1] is None
    assert (tmp_path / "frames" / "0" / "00001.jpg").is_file()
    assert progress[-1] == 1
    assert "1 de 2" in ai.warning_text(failed, 2)
    assert ai.warning_text(0, 2) == ""
    assert "no pudo animar las fotos" in ai.warning_text(2, 2)


def test_prepare_caps_at_six(tmp_path):
    photo = make_photo(tmp_path / "p.png")
    clips, failed = ai.prepare([photo] * 8, tmp_path, tmp_path / "f", post=lambda *a: {"video": {"url": "https://x.fal.media/a.mp4"}}, download=fake_download)
    assert len(clips) == 6 and failed == 0
