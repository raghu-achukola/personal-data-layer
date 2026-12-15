"""Shot extractor: merge consecutive segments into semantic shots.

Segments are dense and cheap (a keyframe every <= 8 s, embedded for visual search).
Shots are the semantic unit: a run of segments where the picture doesn't really
change. Expensive work (captions) happens once per shot, not once per frame.

A new shot starts when the keyframe embedding drifts from the current shot's
first frame (catches hard cuts AND handheld pans with no cut), or when the shot
would exceed MAX_SHOT_S. A photo is always one shot.

DRIFT_SIM needs calibrating on real footage; `pdl status` reports average
shot length so it can be tuned without inspecting any media.
"""

from __future__ import annotations

from pdl.catalog import insert_many
from pdl.extractors.base import Extractor
from pdl.extractors.embeddings import Embeddings
from pdl.extractors.segments import NAME as SEG_NAME, VERSION as SEG_VERSION

NAME, VERSION = "shots", "2"   # v2: hard cuts always split
DRIFT_SIM = 0.80      # cosine sim vs shot's first frame below this -> new shot
MAX_SHOT_S = 60.0


def _cos(a, b) -> float:
    return sum(x * y for x, y in zip(a, b)) / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5) or 1)


def group(segs: list[tuple]) -> list[list[int]]:
    """Pure function. segs = [(segment_id, start, end, vec, cut_before)] in order -> index groups.

    A hard cut ALWAYS starts a new shot. Embedding drift only decides splits inside
    continuous footage (pans, walking), where there's no cut to detect.
    """
    shots: list[list[int]] = []
    anchor = None
    for i, (_, start, end, vec, cut) in enumerate(segs):
        new = (
            not shots
            or cut
            or vec is None or anchor is None
            or _cos(vec, anchor) < DRIFT_SIM
            or end - segs[shots[-1][0]][1] > MAX_SHOT_S
        )
        if new:
            shots.append([i])
            anchor = vec
        else:
            shots[-1].append(i)
    return shots


class Shots(Extractor):
    name, version = NAME, VERSION
    requires = ((SEG_NAME, SEG_VERSION), (Embeddings.name, Embeddings.version))
    downstream = ("captions",)

    def __init__(self, embed_model: str | None = None):
        self.embed_model = embed_model

    def setup(self):
        if self.embed_model is None:
            from pdl.models import EMBED_MODEL
            self.embed_model = EMBED_MODEL

    def compute(self, con, paths, item_id, kind):
        segs = con.execute(
            """SELECT s.segment_id, s.start_s, s.end_s, v.vec, s.cut_before FROM segments s
               LEFT JOIN segment_vectors v ON v.segment_id = s.segment_id AND v.model = ?
               WHERE s.item_id = ? AND s.version = ? ORDER BY s.idx""",
            [self.embed_model, item_id, SEG_VERSION],
        ).fetchall()
        rows = []
        for idx, g in enumerate(group(segs)):
            ids = [segs[i][0] for i in g]
            rows.append((f"{item_id}:s{idx}", item_id, idx, segs[g[0]][1], segs[g[-1]][2], ids, VERSION))
        return rows

    def write(self, con, item_id, rows):
        con.execute("DELETE FROM shots WHERE item_id = ?", [item_id])
        return insert_many(con, "INSERT INTO shots VALUES (?,?,?,?,?,?,?)", rows)
