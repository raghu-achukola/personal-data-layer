from pdl.connectors import folder


def _items(con):
    cur = con.execute(
        "SELECT p.path, i.* FROM items i JOIN item_paths p USING (item_id) ORDER BY p.path"
    )
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return {r["path"].split("/")[-1]: r for r in rows}


def test_scan_registers_media_and_dedupes(env, media_dir):
    con, _ = env
    rep = folder.scan(con, [media_dir])
    assert rep.seen == 5
    assert rep.new_items == 4            # photo and its copy are one item
    assert rep.new_paths_existing_item == 1
    assert rep.skipped_ext == {".txt": 1}  # hidden files ignored entirely
    assert con.execute("SELECT count(*) FROM item_paths").fetchone()[0] == 5


def test_rescan_is_noop(env, media_dir):
    con, _ = env
    folder.scan(con, [media_dir])
    rep = folder.scan(con, [media_dir])
    assert rep.unchanged == 5 and rep.new_items == 0


def test_photo_metadata(env, media_dir):
    con, _ = env
    folder.scan(con, [media_dir])
    p = _items(con)["photo.jpg"]
    assert p["kind"] == "photo"
    assert str(p["captured_at"]) == "2024-03-05 14:22:10"
    assert p["tz_offset"] == "-03:00"
    assert p["captured_at_source"] == "DateTimeOriginal"
    assert round(p["gps_lat"], 3) == -12.346 and round(p["gps_lon"], 3) == -65.432  # signs respected
    assert (p["width"], p["height"]) == (1600, 1200)
    assert p["camera_make"] == "SynthCam"


def test_null_island_gps_is_missing(env, media_dir):
    con, _ = env
    folder.scan(con, [media_dir])
    n = _items(con)["nullgps.jpg"]
    assert n["gps_lat"] is None and n["gps_lon"] is None


def test_video_capture_time_sources(env, media_dir):
    con, _ = env
    folder.scan(con, [media_dir])
    it = _items(con)
    cut = it["cut.mov"]
    assert cut["captured_at_source"] == "CreateDate(UTC)"
    assert str(cut["captured_at"]) == "2024-03-05 17:22:10" and cut["tz_offset"] == "+00:00"
    assert abs(cut["duration_s"] - 10) < 0.2

    static = it["static.mp4"]
    assert static["captured_at_source"] == "CreationDate"
    assert str(static["captured_at"]) == "2024-03-06 09:00:00" and static["tz_offset"] == "-03:00"
