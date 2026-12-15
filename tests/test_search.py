"""Pipeline + search plumbing with deterministic fake models (fast, no downloads)."""

import os
import subprocess
import sys

import pytest
from PIL import Image, ImageStat

from pdl import models, search
from pdl.connectors import folder
from pdl.extractors import base
from pdl.extractors.captions import Captions
from pdl.extractors.embeddings import Embeddings
from pdl.extractors.segments import Segments
from pdl.extractors.shots import Shots, group
from pdl.extractors.captions import spread
from pdl.extractors.transcripts import Transcripts

COLORS = {"red": [1.0, 0.0, 0.0], "green": [0.0, 1.0, 0.0], "blue": [0.0, 0.0, 1.0]}


def dominant(path):
    r, g, b = ImageStat.Stat(Image.open(path).convert("RGB")).mean
    if max(r, g, b) - min(r, g, b) < 40:
        return "pattern"
    return ["red", "green", "blue"][[r, g, b].index(max(r, g, b))]


class FakeEmbedder:
    model_id = "fake-color"

    def images(self, paths):
        return [COLORS.get(dominant(p), [0.33, 0.33, 0.33]) for p in paths]

    def text(self, q):
        return next((v for c, v in COLORS.items() if c in q.lower()), [0.33, 0.33, 0.34])


class FakeCaptioner:
    model_id = "fake-vlm"

    def __init__(self):
        self.calls = []

    def caption(self, frames):
        self.calls.append(len(frames))
        cs = sorted({dominant(f) for f in frames})
        return {"caption": f"a {' and '.join(cs)} scene", "objects": cs, "landmark": None, "text": None}


class FakeTranscriber:
    def transcribe(self, path):
        return "en", [{"start": 0.5, "end": 3.0, "text": "Welcome to the Eiffel Tower"}]


@pytest.fixture
def cap():
    return FakeCaptioner()


@pytest.fixture
def indexed(env, media_dir, monkeypatch, cap):
    con, paths = env
    monkeypatch.setattr("pdl.media.has_audio", lambda p: p.name == "cut.mov")
    folder.scan(con, [media_dir])
    for ex in [Segments(), Transcripts(FakeTranscriber()), Embeddings(FakeEmbedder()),
               Shots(embed_model="fake-color"), Captions(cap)]:
        s = base.run(con, paths, ex)
        assert s["error"] == 0, ex.name
    return con


def test_extractors_respect_prereqs_and_kinds(env, media_dir):
    con, paths = env
    folder.scan(con, [media_dir])
    # Embeddings need segments first: nothing is pending until segments ran.
    assert base.pending(con, Embeddings(FakeEmbedder())) == []
    base.run(con, paths, Segments())
    assert len(base.pending(con, Embeddings(FakeEmbedder()))) == 4
    # Shots need embeddings too.
    assert base.pending(con, Shots(embed_model="fake-color")) == []
    # Transcripts only apply to videos.
    assert {k for _, k in base.pending(con, Transcripts(FakeTranscriber()))} == {"video"}


def test_search_transcript(indexed):
    hits = search.search(indexed, "eiffel tower", embedder=FakeEmbedder())
    assert hits[0].path.endswith("cut.mov") and hits[0].start_s == 0
    assert "Eiffel" in hits[0].said and "transcript" in hits[0].signals


def test_search_visual_and_caption(indexed):
    top = search.search(indexed, "red", embedder=FakeEmbedder())[0]
    assert top.path.endswith("cut.mov") and abs(top.start_s - 5.0) < 0.2   # second half is red
    assert {"visual", "caption"} <= set(top.signals)

    top = search.search(indexed, "blue", embedder=FakeEmbedder())[0]
    assert top.path.endswith("static.mp4")
    assert (top.start_s, round(top.end_s)) == (0, 20) and top.best_s is not None   # 3 segments -> 1 shot


def test_one_caption_call_per_shot(indexed, cap):
    shots = dict(indexed.execute(
        "SELECT p.path, count(*) FROM shots JOIN item_paths p USING (item_id) GROUP BY 1").fetchall())
    by_name = {k.split("/")[-1]: v for k, v in shots.items()}
    assert by_name["static.mp4"] == 1 and by_name["cut.mov"] == 2 and by_name["photo.jpg"] == 1
    n_shots = indexed.execute("SELECT count(*) FROM shots").fetchone()[0]
    assert len(cap.calls) == n_shots                  # not one per segment
    assert cap.calls.count(3) == 1                     # static shot: all 3 frames in one call


def test_group_and_spread():
    v = lambda x: [x, 1 - x]  # noqa: E731
    segs = [("a", 0, 8, v(1), True), ("b", 8, 16, v(1), False), ("c", 16, 24, v(0), False), ("d", 24, 32, v(0), False)]
    assert group(segs) == [[0, 1], [2, 3]]                                # drift splits without a cut
    same = [("a", 0, 5, v(1), True), ("b", 5, 10, v(1), True)]
    assert group(same) == [[0], [1]]                                      # hard cut always splits
    long = [(str(i), i * 8.0, (i + 1) * 8.0, v(1), i == 0) for i in range(10)]   # 80 s identical
    assert [len(g) for g in group(long)] == [7, 3]                        # capped at 60 s
    assert spread(list(range(10)), 4) == [0, 3, 6, 9]


def test_search_groups_by_item(indexed):
    hits = search.search(indexed, "blue", embedder=FakeEmbedder())
    assert len({h.item_id for h in hits}) == len(hits)


def test_terms_and_rrf():
    assert search.terms("Show me all videos of Hiking in Paris") == ["hiking", "paris"]
    fused = search.rrf({"a": ["x", "y"], "b": ["y"]})
    assert fused[0][0] == "y" and fused[0][2] == {"a": 2, "b": 1}


def test_captioner_refuses_remote_hosts():
    with pytest.raises(RuntimeError, match="non-local"):
        models.Captioner(url="https://api.example.com")
    models.assert_local("http://127.0.0.1:11434")


def test_offline_lock_is_on_by_default():
    env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_OFFLINE", "PDL_ALLOW_DOWNLOAD")}
    out = subprocess.run([sys.executable, "-c", "import pdl, os; print(os.environ.get('HF_HUB_OFFLINE'))"],
                         env=env, capture_output=True, text=True)
    assert out.stdout.strip() == "1"
