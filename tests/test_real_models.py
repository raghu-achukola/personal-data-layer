"""Real local models on synthetic media. Slow; needs `pdl models pull` first.

Run with:  PDL_MODEL_TESTS=1 uv run pytest tests/test_real_models.py -v
"""

import os
import subprocess

import pytest

from pdl import models, search
from pdl.connectors import folder
from pdl.extractors import base
from pdl.extractors.captions import Captions
from pdl.extractors.embeddings import Embeddings
from pdl.extractors.segments import Segments
from pdl.extractors.shots import Shots
from pdl.extractors.transcripts import Transcripts

pytestmark = pytest.mark.skipif(os.environ.get("PDL_MODEL_TESTS") != "1", reason="set PDL_MODEL_TESTS=1")


@pytest.fixture(scope="module")
def spoken_video(tmp_path_factory):
    """Red frames, then a photo-like test pattern, with macOS text-to-speech audio."""
    d = tmp_path_factory.mktemp("real")
    speech = d / "speech.aiff"
    subprocess.run(["say", "-o", str(speech), "We are hiking up to the Eiffel Tower in Paris today."],
                   check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=red:size=640x360:rate=30:duration=6",
                    "-f", "lavfi", "-i", "color=c=blue:size=640x360:rate=30:duration=6",
                    "-i", str(speech),
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-af", "apad", "-t", "12",
                    str(d / "spoken.mp4")], check=True)
    return d


def test_real_pipeline(env, spoken_video):
    con, paths = env
    folder.scan(con, [spoken_video])
    for ex in [Segments(), Transcripts(), Embeddings(), Shots(), Captions()]:
        s = base.run(con, paths, ex)
        assert s["error"] == 0, (ex.name, con.execute("SELECT error FROM extractor_runs").fetchall())

    text = " ".join(r[0] for r in con.execute("SELECT text FROM transcript_spans").fetchall()).lower()
    assert "eiffel" in text and "paris" in text

    caps = [r[0].lower() for r in con.execute("SELECT caption FROM shot_captions ORDER BY shot_id").fetchall()]
    assert len(caps) == 2, caps                                  # red shot + blue shot, not 1 per frame
    assert "red" in caps[0] and "blue" in caps[1]

    emb = models.embedder()
    red = search.search(con, "a plain red image", embedder=emb)[0]
    assert red.start_s < 6
    assert search.search(con, "eiffel", embedder=emb)[0].said
