"""Folder connector: walk local folders and register every photo/video in the catalog.

Originals are read-only here: never moved, renamed, or written to.
Rescans are cheap: a path whose size and mtime haven't changed isn't re-hashed.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from pdl import media
from pdl.catalog import transaction

BATCH = 200


@dataclass
class ScanReport:
    seen: int = 0
    unchanged: int = 0
    new_items: int = 0
    new_paths_existing_item: int = 0     # duplicates / moved files
    errors: int = 0
    skipped_ext: Counter = field(default_factory=Counter)  # extension -> count (no filenames)


def _walk(roots: list[Path]):
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if not name.startswith("."):
                    yield Path(dirpath) / name


def scan(con: duckdb.DuckDBPyConnection, roots: list[Path], report: ScanReport | None = None) -> ScanReport:
    rep = report or ScanReport()
    pending: list[tuple[Path, str, os.stat_result]] = []

    for path in _walk([r.resolve() for r in roots]):
        kind = media.kind_of(path)
        if kind is None:
            rep.skipped_ext[path.suffix.lower() or "<none>"] += 1
            continue
        rep.seen += 1
        st = path.stat()
        row = con.execute(
            "SELECT size_bytes, mtime_ns FROM item_paths WHERE path = ?", [str(path)]
        ).fetchone()
        if row and row == (st.st_size, st.st_mtime_ns):
            rep.unchanged += 1
            continue
        pending.append((path, kind, st))
        if len(pending) >= BATCH:
            _flush(con, pending, rep)
            pending.clear()
    _flush(con, pending, rep)
    return rep


def _flush(con, pending, rep: ScanReport) -> None:
    if not pending:
        return
    metas = media.exiftool_batch([p for p, _, _ in pending])
    with transaction(con):
        for path, kind, st in pending:
            try:
                item_id = media.sha256_file(path)
            except OSError:
                rep.errors += 1
                continue
            exists = con.execute("SELECT 1 FROM items WHERE item_id = ?", [item_id]).fetchone()
            if exists:
                rep.new_paths_existing_item += 1
            else:
                meta = metas.get(str(path), {})
                _insert_item(con, item_id, kind, st, meta)
                rep.new_items += 1
            con.execute(
                "INSERT OR REPLACE INTO item_paths (path, item_id, size_bytes, mtime_ns) VALUES (?,?,?,?)",
                [str(path), item_id, st.st_size, st.st_mtime_ns],
            )


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _insert_item(con, item_id: str, kind: str, st: os.stat_result, meta: dict) -> None:
    captured, tz, source = media.pick_capture_time(meta, kind)
    if captured is None:
        from datetime import datetime
        captured, tz, source = datetime.fromtimestamp(st.st_mtime), None, "mtime"

    lat, lon = _num(meta.get("GPSLatitude")), _num(meta.get("GPSLongitude"))
    if lat == 0 and lon == 0:  # 'null island' = missing GPS, not the Gulf of Guinea
        lat = lon = None

    w = _num(meta.get("ImageWidth"))
    h = _num(meta.get("ImageHeight"))
    # Phones store portrait video as landscape + a rotation flag.
    if _num(meta.get("Rotation")) in (90, 270) and w and h:
        w, h = h, w

    con.execute(
        """INSERT INTO items (item_id, kind, size_bytes, mime, captured_at, tz_offset,
               captured_at_source, gps_lat, gps_lon, width, height, duration_s,
               camera_make, camera_model, raw_meta)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [item_id, kind, st.st_size, meta.get("MIMEType"), captured, tz, source,
         lat, lon, w, h, _num(meta.get("Duration")) if kind == "video" else None,
         meta.get("Make"), meta.get("Model"), json.dumps(meta, default=str)],
    )
