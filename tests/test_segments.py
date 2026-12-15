from pathlib import Path

import pytest

from pdl.connectors import folder
from pdl.extractors import base
from pdl.extractors.segments import Segments
from pdl.extractors.segments import MAX_SEG_S, plan_segments


@pytest.mark.parametrize("duration,cuts,expected_n", [
    (10, [5.0], 2),
    (20, [], 3),            # ceil(20 / 8)
    (10, [0.1, 9.9], 2),    # cuts at the very edges are ignored -> 10 s / 8 = 2 pieces
    (10, [5.0, 5.2], 2),    # near-duplicate cuts collapse
    (0, [], 1),
])
def test_plan_segments(duration, cuts, expected_n):
    plan = plan_segments(duration, cuts)
    assert len(plan) == expected_n
    if duration:
        assert plan[0][0] == 0 and plan[-1][1] == duration
        assert all(b - a <= MAX_SEG_S + 1e-9 for a, b, _ in plan)
        assert all(p[1] == q[0] for p, q in zip(plan, plan[1:]))  # contiguous, no gaps


def test_cut_flags():
    # Real cut at 5 s is flagged; even splits of a long static shot are not.
    assert [c for _, _, c in plan_segments(10, [5.0])] == [True, True]
    assert [c for _, _, c in plan_segments(20, [])] == [True, False, False]


def _segs(con, name):
    return con.execute(
        """SELECT s.* FROM segments s JOIN item_paths p USING (item_id)
           WHERE p.path LIKE ? ORDER BY idx""", [f"%/{name}"]
    ).fetchall()


def test_segments_end_to_end(env, media_dir):
    con, paths = env
    folder.scan(con, [media_dir])
    stats = base.run(con, paths, Segments())
    assert stats["error"] == 0 and stats["ok"] == 4

    cut = _segs(con, "cut.mov")
    assert len(cut) == 2
    assert abs(cut[0][4] - 5.0) < 0.2           # boundary lands on the real cut

    assert len(_segs(con, "static.mp4")) == 3

    photo = _segs(con, "photo.jpg")
    assert len(photo) == 1 and photo[0][3] == photo[0][4] == 0

    for row in con.execute("SELECT keyframe_path FROM segments").fetchall():
        assert row[0] and Path(row[0]).stat().st_size > 0
        assert str(paths.home) in row[0]        # derived data stays under PDL_HOME


def test_segments_idempotent(env, media_dir):
    con, paths = env
    folder.scan(con, [media_dir])
    base.run(con, paths, Segments())
    n = con.execute("SELECT count(*) FROM segments").fetchone()[0]
    again = base.run(con, paths, Segments())
    assert again["ok"] == 0
    assert con.execute("SELECT count(*) FROM segments").fetchone()[0] == n


def test_missing_source_is_recorded_not_fatal(env, media_dir, tmp_path):
    con, paths = env
    lone = tmp_path / "lone"
    lone.mkdir()
    (lone / "x.jpg").write_bytes((media_dir / "trip" / "nullgps.jpg").read_bytes() + b"\0")
    folder.scan(con, [lone])
    (lone / "x.jpg").unlink()
    stats = base.run(con, paths, Segments())
    assert stats["error"] == 1
    (err,) = con.execute("SELECT error FROM extractor_runs WHERE status='error'").fetchone()
    assert err.startswith("FileNotFoundError")
