"""Embedding extractor: one image vector per segment keyframe (SigLIP).

Text queries are embedded into the same space at search time, so
"hiking in mountains" finds matching frames without any labels.
"""

from __future__ import annotations

from pathlib import Path

from pdl import models
from pdl.catalog import insert_many
from pdl.extractors.base import Extractor
from pdl.extractors.segments import NAME as SEG_NAME, VERSION as SEG_VERSION


class Embeddings(Extractor):
    name, version = "embeddings", "1"
    requires = ((SEG_NAME, SEG_VERSION),)
    downstream = ("shots", "captions")

    def __init__(self, embedder=None):
        self._e = embedder

    def setup(self):
        self._e = self._e or models.embedder()

    def compute(self, con, paths, item_id, kind):
        segs = con.execute(
            "SELECT segment_id, keyframe_path FROM segments WHERE item_id = ? AND version = ? "
            "AND keyframe_path IS NOT NULL ORDER BY idx", [item_id, SEG_VERSION],
        ).fetchall()
        if not segs:
            return []
        vecs = self._e.images([Path(p) for _, p in segs])
        return [(sid, v) for (sid, _), v in zip(segs, vecs)]

    def write(self, con, item_id, rows):
        mid = self._e.model_id
        con.execute("DELETE FROM segment_vectors WHERE item_id = ? AND model = ?", [item_id, mid])
        insert_many(con, "INSERT INTO segment_vectors VALUES (?,?,?,?)",
                        [(sid, item_id, mid, v) for sid, v in rows])
        return len(rows)
