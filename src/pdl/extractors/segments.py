"""Segment extractor: split each item into time ranges and save one keyframe per range.

Videos: scene cuts, then any segment longer than MAX_SEG_S is split evenly, so a
long static shot still gets a keyframe every few seconds. The keyframe is at the
middle of the segment (avoids fade/blur at cut boundaries; see finding F1).
Photos: one segment at t=0 whose keyframe is a downscaled JPEG.

Keyframes feed every later visual extractor (embeddings, captions, faces),
which then never decode the original video again. Keyframes are for indexing
only; production clips are cut from the original (finding F2).
"""

from __future__ import annotations

import math
import shutil

from pdl import media
from pdl.catalog import insert_many
from pdl.extractors.base import Extractor, source_path

NAME = "segments"
VERSION = "2"   # v2: records cut_before
MAX_SEG_S = 8.0
SCENE_THRESHOLD = 0.3
MIN_SEG_S = 0.5


def plan_segments(duration: float, cuts: list[float]) -> list[tuple[float, float, bool]]:
    """Pure function: duration + cut times -> [(start, end, cut_before)]. Unit-tested directly."""
    if duration <= 0:
        return [(0.0, 0.0, True)]
    bounds = [0.0] + [c for c in cuts if MIN_SEG_S <= c <= duration - MIN_SEG_S] + [duration]
    clean = [bounds[0]]
    for b in bounds[1:]:
        if b - clean[-1] >= MIN_SEG_S or b == duration:
            clean.append(b)
    if len(clean) >= 3 and clean[-1] - clean[-2] < MIN_SEG_S:
        clean.pop(-2)
    out = []
    for a, b in zip(clean, clean[1:]):
        n = max(1, math.ceil((b - a) / MAX_SEG_S))
        step = (b - a) / n
        # Only the first piece after a real boundary is a cut; even splits of a long shot aren't.
        out.extend((a + i * step, a + (i + 1) * step, i == 0) for i in range(n))
    return out


class Segments(Extractor):
    name, version = NAME, VERSION
    downstream = ("embeddings", "shots", "captions")

    def compute(self, con, paths, item_id, kind):
        src = source_path(con, item_id)
        kdir = paths.keyframe_dir(item_id)
        if kdir.exists():
            shutil.rmtree(kdir)

        if kind == "photo":
            kf = kdir / "0000.jpg"
            if not media.photo_thumbnail(src, kf):
                raise RuntimeError("thumbnail failed")
            return [(f"{item_id}:0", item_id, 0, 0.0, 0.0, 0.0, str(kf), VERSION, True)]

        duration = media.video_duration(src)
        if not duration:
            raise RuntimeError("could not read duration")
        plan = plan_segments(duration, media.video_scene_cuts(src, SCENE_THRESHOLD))
        rows = []
        for idx, (a, b, cut) in enumerate(plan):
            mid = (a + b) / 2
            kf = kdir / f"{idx:04d}.jpg"
            ok = media.video_frame(src, mid, kf)
            rows.append((f"{item_id}:{idx}", item_id, idx, a, b, mid, str(kf) if ok else None, VERSION, cut))
        if not any(r[6] for r in rows):
            raise RuntimeError("no keyframes decoded")
        return rows

    def write(self, con, item_id, rows):
        con.execute("DELETE FROM segments WHERE item_id = ?", [item_id])   # older versions are obsolete
        insert_many(con, "INSERT INTO segments (segment_id, item_id, idx, start_s, end_s, keyframe_s, "
                         "keyframe_path, version, cut_before) VALUES (?,?,?,?,?,?,?,?,?)", rows)
        return len(rows)
