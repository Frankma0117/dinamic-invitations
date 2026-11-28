"""Guest photo album: data/album/<event_id>/<hex>.<ext> + index.json (list of {id, file, name, ts, challenge?})."""
import json
import re
import secrets
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from .settings import ALBUM_DIR, TMP_DIR

_lock = threading.Lock()
MAX_BYTES = 4 * 1024 * 1024
FILE_RE = re.compile(r"[a-f0-9]{16}\.(jpg|png|webp)")
MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def sniff(data: bytes) -> str | None:
    """Extension from the magic bytes (JPEG/PNG/WEBP only), or None."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _folder(event_id: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9]{6,20}", event_id or ""):
        return None
    return ALBUM_DIR / event_id


def _read(folder: Path) -> list:
    try:
        return json.loads((folder / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(folder: Path, items: list) -> None:
    p = folder / "index.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def list_items(event_id: str) -> list:
    """Newest first."""
    folder = _folder(event_id)
    if not folder:
        return []
    return sorted(_read(folder), key=lambda i: i["ts"], reverse=True)


def count(event_id: str) -> int:
    folder = _folder(event_id)
    return len(_read(folder)) if folder else 0


def add(event_id: str, data: bytes, ext: str, name: str = "", challenge: str = "", limit: int | None = None) -> dict | None:
    """Stores the photo; None when `limit` photos already exist."""
    folder = _folder(event_id)
    if not folder:
        raise ValueError("event")
    with _lock:
        folder.mkdir(parents=True, exist_ok=True)
        items = _read(folder)
        if limit is not None and len(items) >= limit:
            return None
        pid = secrets.token_hex(8)
        (folder / f"{pid}.{ext}").write_bytes(data)
        item = {"id": pid, "file": f"{pid}.{ext}", "name": name, "ts": time.time()}
        if challenge:
            item["challenge"] = challenge
        items.append(item)
        _write(folder, items)
        return item


def remove(event_id: str, photo_id: str) -> bool:
    folder = _folder(event_id)
    if not folder:
        return False
    with _lock:
        items = _read(folder)
        item = next((i for i in items if i["id"] == photo_id), None)
        if not item:
            return False
        (folder / item["file"]).unlink(missing_ok=True)
        _write(folder, [i for i in items if i["id"] != photo_id])
        return True


def zip_file(event_id: str) -> Path:
    """A temporary ZIP with all the photos (foto-001.ext…). The caller deletes it after sending."""
    folder = _folder(event_id)
    tmp = tempfile.NamedTemporaryFile(dir=TMP_DIR, suffix=".zip", delete=False)
    tmp.close()
    items = sorted(_read(folder), key=lambda i: i["ts"]) if folder else []
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_STORED) as z:
        for n, i in enumerate(items, 1):
            src = folder / i["file"]
            if src.is_file():
                z.write(src, f"foto-{n:03d}.{i['file'].rsplit('.', 1)[1]}")
    return Path(tmp.name)
