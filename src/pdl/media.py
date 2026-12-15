"""Thin wrappers over local tools (exiftool, ffmpeg, sips). No network."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".webp", ".dng"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".3gp", ".mts", ".m2ts"}


def kind_of(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in PHOTO_EXT:
        return "photo"
    if ext in VIDEO_EXT:
        return "video"
    return None


def sha256_file(path: Path, chunk: int = 8 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def exiftool_batch(paths: list[Path]) -> dict[str, dict]:
    """Return {path: metadata}. -n gives numeric values (signed GPS, seconds)."""
    if not paths:
        return {}
    out = subprocess.run(
        ["exiftool", "-json", "-n", "-api", "largefilesupport=1", "-charset", "filename=utf8",
         *map(str, paths)],
        capture_output=True, text=True,
    )
    # exiftool exits 1 if any file has a minor error but still prints JSON for the rest.
    if not out.stdout.strip():
        return {}
    return {d["SourceFile"]: d for d in json.loads(out.stdout)}


_TS = re.compile(
    r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?"
    r"(Z|[+\-]\d{2}:?\d{2})?$"
)


def _norm_offset(off: str | None) -> str | None:
    if not off:
        return None
    if off == "Z":
        return "+00:00"
    off = off.replace(":", "")
    return f"{off[:3]}:{off[3:]}"


def parse_exif_ts(value) -> tuple[datetime, str | None] | None:
    """'2024:03:05 14:22:10-03:00' -> (naive local datetime, '-03:00'). Rejects 0000:00:00."""
    if not isinstance(value, str):
        return None
    m = _TS.match(value.strip())
    if not m:
        return None
    y, mo, d, h, mi, s, off = m.groups()
    if y == "0000":
        return None
    try:
        return datetime(int(y), int(mo), int(d), int(h), int(mi), int(s)), _norm_offset(off)
    except ValueError:
        return None


def pick_capture_time(meta: dict, kind: str) -> tuple[datetime | None, str | None, str | None]:
    """Choose the most trustworthy capture time. Returns (local time, tz offset, source tag).

    Order matters, and getting it wrong is a classic 'subtly wrong' bug:
    - Photos: DateTimeOriginal is local wall-clock; OffsetTimeOriginal gives the zone.
    - Videos: Apple's CreationDate carries the local zone. QuickTime CreateDate is
      UTC by spec, so it's flagged with source 'CreateDate(UTC)' and offset +00:00.
    """
    if kind == "photo":
        r = parse_exif_ts(meta.get("DateTimeOriginal"))
        if r:
            off = r[1] or _norm_offset(meta.get("OffsetTimeOriginal"))
            return r[0], off, "DateTimeOriginal"
    else:
        r = parse_exif_ts(meta.get("CreationDate"))
        if r:
            return r[0], r[1], "CreationDate"
        r = parse_exif_ts(meta.get("CreateDate"))
        if r:
            return r[0], "+00:00", "CreateDate(UTC)"
    r = parse_exif_ts(meta.get("CreateDate"))
    if r:
        return r[0], r[1], "CreateDate"
    return None, None, None


def video_scene_cuts(path: Path, threshold: float = 0.3) -> list[float]:
    """Timestamps (s) where the picture changes sharply. Runs on a downscaled stream."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an",
         "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    return sorted({float(t) for t in re.findall(r"pts_time:([0-9.]+)", out.stderr)})


def video_duration(path: Path) -> float | None:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        return None


def has_audio(path: Path) -> bool:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    return bool(out.stdout.strip())


def video_frame(path: Path, t: float, out: Path, max_side: int = 512) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path),
         "-frames:v", "1",
         "-vf", f"scale='if(gt(iw,ih),{max_side},-2)':'if(gt(iw,ih),-2,{max_side})'",
         str(out)],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and out.exists()


def photo_thumbnail(path: Path, out: Path, max_side: int = 512) -> bool:
    """macOS sips handles HEIC/DNG natively and offline."""
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["sips", "-s", "format", "jpeg", "-Z", str(max_side), str(path), "--out", str(out)],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and out.exists()
