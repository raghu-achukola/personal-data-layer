"""Transcript extractor: timestamped speech-to-text for every video with an audio track."""

from __future__ import annotations

from pdl import media, models
from pdl.catalog import insert_many
from pdl.extractors.base import Extractor, source_path


class Transcripts(Extractor):
    name, version = "transcripts", "1"
    kinds = ("video",)

    def __init__(self, transcriber=None):
        self._t = transcriber

    def setup(self):
        self._t = self._t or models.transcriber()

    def compute(self, con, paths, item_id, kind):
        src = source_path(con, item_id)
        if not media.has_audio(src):
            return None, []
        return self._t.transcribe(src)

    def write(self, con, item_id, result):
        lang, spans = result
        con.execute("DELETE FROM transcript_spans WHERE item_id = ? AND version = ?", [item_id, self.version])
        insert_many(con, 
            "INSERT INTO transcript_spans VALUES (?,?,?,?,?,?,?)",
            [(item_id, i, s["start"], s["end"], s["text"], lang, self.version) for i, s in enumerate(spans)],
        )
        return len(spans)
