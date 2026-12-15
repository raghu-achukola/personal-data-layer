"""Caption extractor: ONE local vision-LLM call per shot (not per frame).

Up to FRAMES_PER_SHOT keyframes, spread evenly across the shot, go into a single
call, so the model describes the whole clip: caption, objects, landmark, visible
text. This is the 'play-by-play' the search reads.
"""

from __future__ import annotations

from pathlib import Path

from pdl import models
from pdl.catalog import insert_many
from pdl.extractors.base import Extractor
from pdl.extractors.segments import VERSION as SEG_VERSION
from pdl.extractors.shots import NAME as SHOT_NAME, VERSION as SHOT_VERSION

FRAMES_PER_SHOT = 3   # start/middle/end; ~8 s per shot on M-series w/ qwen3-vl 4b (benchmarked 2026-12-14)


def spread(items: list, k: int) -> list:
    """k items evenly spread across the list, always including first and last."""
    if len(items) <= k:
        return items
    return [items[round(i * (len(items) - 1) / (k - 1))] for i in range(k)]


class Captions(Extractor):
    name, version = "captions", "2"
    requires = ((SHOT_NAME, SHOT_VERSION),)

    def __init__(self, captioner=None):
        self._c = captioner

    def setup(self):
        self._c = self._c or models.captioner()

    def compute(self, con, paths, item_id, kind):
        shots = con.execute(
            "SELECT shot_id, segment_ids FROM shots WHERE item_id = ? AND version = ? ORDER BY idx",
            [item_id, SHOT_VERSION]).fetchall()
        out = []
        for shot_id, seg_ids in shots:
            frames = [Path(p) for (p,) in con.execute(
                "SELECT keyframe_path FROM segments WHERE segment_id IN (SELECT unnest(?)) AND version = ? "
                "AND keyframe_path IS NOT NULL ORDER BY idx", [seg_ids, SEG_VERSION]).fetchall()]
            if frames:
                out.append((shot_id, self._c.caption(spread(frames, FRAMES_PER_SHOT))))
        return out

    def write(self, con, item_id, rows):
        con.execute("DELETE FROM shot_captions WHERE item_id = ?", [item_id])
        return insert_many(
            con, "INSERT INTO shot_captions VALUES (?,?,?,?,?,?,?,?)",
            [(sid, item_id, c["caption"], c["objects"], c["landmark"], c["text"], self._c.model_id, self.version)
             for sid, c in rows],
        )
