"""Shared extractor runner: the plugin contract every extractor follows.

An extractor turns one catalog item into rows. The runner handles:
- picking pending items (right kind, prerequisites done, not already done at this version)
- timing, error capture (one bad file never kills a batch), and the idempotency ledger
- writing outputs atomically together with the ledger entry
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import duckdb

from pdl.catalog import transaction
from pdl.config import Paths


class Extractor:
    name: str
    version: str
    kinds: tuple[str, ...] = ("photo", "video")
    requires: tuple[tuple[str, str], ...] = ()   # (extractor, version) that must be 'ok' first
    downstream: tuple[str, ...] = ()             # extractors whose outputs go stale when this one re-runs

    def setup(self) -> None:
        """Load models etc. Called once, only if there's work to do."""

    def compute(self, con: duckdb.DuckDBPyConnection, paths: Paths, item_id: str, kind: str) -> Any:
        raise NotImplementedError

    def write(self, con: duckdb.DuckDBPyConnection, item_id: str, result: Any) -> int:
        """Replace this item's outputs for this version. Return number of rows written."""
        raise NotImplementedError


def source_path(con: duckdb.DuckDBPyConnection, item_id: str) -> Path:
    for (p,) in con.execute("SELECT path FROM item_paths WHERE item_id = ? ORDER BY path", [item_id]).fetchall():
        if Path(p).exists():
            return Path(p)
    raise FileNotFoundError("no existing path for item")


def pending(con: duckdb.DuckDBPyConnection, ex: Extractor) -> list[tuple[str, str]]:
    sql = f"""
        SELECT i.item_id, i.kind FROM items i
        WHERE i.kind IN ({",".join("?" * len(ex.kinds))})
          AND NOT EXISTS (SELECT 1 FROM extractor_runs r WHERE r.item_id = i.item_id
                          AND r.extractor = ? AND r.version = ? AND r.status = 'ok')
    """
    params: list = [*ex.kinds, ex.name, ex.version]
    for req_name, req_ver in ex.requires:
        sql += """ AND EXISTS (SELECT 1 FROM extractor_runs r WHERE r.item_id = i.item_id
                               AND r.extractor = ? AND r.version = ? AND r.status = 'ok')"""
        params += [req_name, req_ver]
    return con.execute(sql + " ORDER BY i.item_id", params).fetchall()


def run(con: duckdb.DuckDBPyConnection, paths: Paths, ex: Extractor,
        limit: int | None = None, progress=None) -> dict:
    todo = pending(con, ex)
    if limit:
        todo = todo[:limit]
    stats = {"ok": 0, "error": 0, "rows": 0}
    if not todo:
        return stats
    ex.setup()
    for n, (item_id, kind) in enumerate(todo, 1):
        t0 = time.monotonic()
        try:
            result, status, err = ex.compute(con, paths, item_id, kind), "ok", None
        except Exception as e:  # noqa: BLE001 - record and continue
            result, status, err = None, "error", f"{type(e).__name__}: {e}"[:500]
        if status == "ok":
            try:
                with transaction(con):
                    stats["rows"] += ex.write(con, item_id, result)
                    _ledger(con, ex, item_id, "ok", None, time.monotonic() - t0)
                    if ex.downstream:   # force dependants to recompute for this item
                        con.execute(
                            f"DELETE FROM extractor_runs WHERE item_id = ? AND extractor IN "
                            f"({','.join('?' * len(ex.downstream))})", [item_id, *ex.downstream])
            except Exception as e:  # noqa: BLE001 - write failed: outputs rolled back, record the error
                status, err = "error", f"{type(e).__name__}: {e}"[:500]
        if status == "error":
            with transaction(con):
                _ledger(con, ex, item_id, status, err, time.monotonic() - t0)
        stats[status] += 1
        if progress:
            progress(n, len(todo))
    return stats


def _ledger(con, ex, item_id, status, err, seconds):
    con.execute(
        "INSERT OR REPLACE INTO extractor_runs (item_id, extractor, version, status, error, seconds)"
        " VALUES (?,?,?,?,?,?)",
        [item_id, ex.name, ex.version, status, err, seconds],
    )
