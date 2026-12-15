"""Catalog schema and connection.

Tiers (see docs/02-architecture-principles.md):
- raw: the owner's original files, never modified. Referenced by content hash.
- catalog: the tables below.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import duckdb

SCHEMA = """
-- One row per unique content (sha256). The same bytes in two folders are one item.
CREATE TABLE IF NOT EXISTS items (
    item_id            VARCHAR PRIMARY KEY,      -- sha256 of file bytes
    kind               VARCHAR NOT NULL,         -- 'photo' | 'video'
    size_bytes         BIGINT NOT NULL,
    mime               VARCHAR,
    captured_at        TIMESTAMP,                -- local wall-clock time where known
    tz_offset          VARCHAR,                  -- e.g. '-03:00'; NULL if unknown
    captured_at_source VARCHAR,                  -- which tag captured_at came from (or 'mtime')
    gps_lat            DOUBLE,
    gps_lon            DOUBLE,
    width              INTEGER,
    height             INTEGER,
    duration_s         DOUBLE,
    camera_make        VARCHAR,
    camera_model       VARCHAR,
    raw_meta           JSON,                     -- full exiftool output, for later extractors
    first_seen         TIMESTAMP DEFAULT current_timestamp
);

-- Every path where an item was seen. Lets rescans skip unchanged files without re-hashing.
CREATE TABLE IF NOT EXISTS item_paths (
    path        VARCHAR PRIMARY KEY,
    item_id     VARCHAR NOT NULL,
    size_bytes  BIGINT NOT NULL,
    mtime_ns    BIGINT NOT NULL,
    last_seen   TIMESTAMP DEFAULT current_timestamp
);

-- Idempotency ledger: (item, extractor, version) runs exactly once unless forced.
CREATE TABLE IF NOT EXISTS extractor_runs (
    item_id    VARCHAR NOT NULL,
    extractor  VARCHAR NOT NULL,
    version    VARCHAR NOT NULL,
    status     VARCHAR NOT NULL,                 -- 'ok' | 'error'
    error      VARCHAR,
    seconds    DOUBLE,                           -- wall time, for throughput stats
    finished   TIMESTAMP DEFAULT current_timestamp,
    PRIMARY KEY (item_id, extractor, version)
);

-- Time ranges within an item. A photo is one segment at t=0.
CREATE TABLE IF NOT EXISTS segments (
    segment_id     VARCHAR PRIMARY KEY,          -- '{item_id}:{idx}'
    item_id        VARCHAR NOT NULL,
    idx            INTEGER NOT NULL,
    start_s        DOUBLE NOT NULL,
    end_s          DOUBLE NOT NULL,
    keyframe_s     DOUBLE NOT NULL,
    keyframe_path  VARCHAR,
    version        VARCHAR NOT NULL,
    cut_before     BOOLEAN DEFAULT false         -- a hard scene cut starts this segment
);

-- Speech, with timestamps. Joined to segments by time overlap.
CREATE TABLE IF NOT EXISTS transcript_spans (
    item_id   VARCHAR NOT NULL,
    idx       INTEGER NOT NULL,
    start_s   DOUBLE NOT NULL,
    end_s     DOUBLE NOT NULL,
    text      VARCHAR NOT NULL,
    lang      VARCHAR,
    version   VARCHAR NOT NULL
);

-- One vector per segment keyframe, per embedding model.
CREATE TABLE IF NOT EXISTS segment_vectors (
    segment_id VARCHAR NOT NULL,
    item_id    VARCHAR NOT NULL,
    model      VARCHAR NOT NULL,
    vec        FLOAT[] NOT NULL
);

-- Semantic units: consecutive segments where the picture doesn't really change.
CREATE TABLE IF NOT EXISTS shots (
    shot_id     VARCHAR PRIMARY KEY,             -- '{item_id}:s{idx}'
    item_id     VARCHAR NOT NULL,
    idx         INTEGER NOT NULL,
    start_s     DOUBLE NOT NULL,
    end_s       DOUBLE NOT NULL,
    segment_ids VARCHAR[] NOT NULL,
    version     VARCHAR NOT NULL
);

-- The play-by-play: what's in each shot, per the local vision model (one call per shot).
CREATE TABLE IF NOT EXISTS shot_captions (
    shot_id      VARCHAR NOT NULL,
    item_id      VARCHAR NOT NULL,
    caption      VARCHAR,
    objects      VARCHAR[],
    landmark     VARCHAR,
    visible_text VARCHAR,
    model        VARCHAR NOT NULL,
    version      VARCHAR NOT NULL
);
"""


# Additive changes for catalogs created by earlier code.
MIGRATIONS = [
    "ALTER TABLE segments ADD COLUMN IF NOT EXISTS cut_before BOOLEAN DEFAULT false",
]


def connect(db_path: Path | str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    for m in MIGRATIONS:
        con.execute(m)
    return con


def insert_many(con: duckdb.DuckDBPyConnection, sql: str, rows: list) -> int:
    if rows:
        con.executemany(sql, rows)
    return len(rows)


@contextmanager
def transaction(con: duckdb.DuckDBPyConnection):
    con.execute("BEGIN")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")
