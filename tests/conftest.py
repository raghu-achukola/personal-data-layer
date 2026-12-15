"""Synthetic media fixtures. Generated with ffmpeg/exiftool, so no real data is ever used in tests."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from pdl import catalog
from pdl.config import get_paths


def run(*cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def ff(*args):
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args)


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("media")
    (d / "trip").mkdir()
    (d / "backup").mkdir()

    # Video with a hard cut at 5 s (test pattern -> solid red). Only QuickTime CreateDate (UTC).
    ff("-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=5",
       "-f", "lavfi", "-i", "color=c=red:size=640x360:rate=30:duration=5",
       "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
       "-c:v", "libx264", "-pix_fmt", "yuv420p",
       "-metadata", "creation_time=2024-03-05T17:22:10Z",
       str(d / "trip" / "cut.mov"))

    # 20 s static shot: no scene cuts, so it must be split by MAX_SEG_S. Apple-style local-time tag.
    ff("-f", "lavfi", "-i", "color=c=blue:size=640x360:rate=30:duration=20",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "trip" / "static.mp4"))
    run("exiftool", "-overwrite_original", "-api", "QuickTimeUTC",
        "-Keys:CreationDate=2024-03-06 09:00:00-03:00", str(d / "trip" / "static.mp4"))

    # Photo with local time + offset + GPS (southern/western hemisphere, to test signs).
    photo = d / "trip" / "photo.jpg"
    ff("-f", "lavfi", "-i", "testsrc=size=1600x1200:duration=1", "-frames:v", "1", str(photo))
    run("exiftool", "-overwrite_original",
        "-DateTimeOriginal=2024:03:05 14:22:10", "-OffsetTimeOriginal=-03:00",
        "-GPSLatitude=12.3456", "-GPSLatitudeRef=S", "-GPSLongitude=65.4321", "-GPSLongitudeRef=W",
        "-Make=SynthCam", "-Model=T1", str(photo))

    # Exact duplicate in another folder -> same item, second path.
    shutil.copy2(photo, d / "backup" / "photo_copy.jpg")

    # Photo with GPS 0,0 ("null island"), which should be treated as missing.
    nullgps = d / "trip" / "nullgps.jpg"
    ff("-f", "lavfi", "-i", "color=c=green:size=320x240:duration=1", "-frames:v", "1", str(nullgps))
    run("exiftool", "-overwrite_original", "-GPSLatitude=0", "-GPSLongitude=0",
        "-GPSLatitudeRef=N", "-GPSLongitudeRef=E", str(nullgps))

    (d / "trip" / "notes.txt").write_text("not media")
    (d / "trip" / ".DS_Store").write_text("hidden")
    return d


@pytest.fixture
def env(tmp_path):
    paths = get_paths(tmp_path / "home")
    con = catalog.connect(paths.catalog)
    yield con, paths
    con.close()
