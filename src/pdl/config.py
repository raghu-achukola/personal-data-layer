"""Locations. All real data and derived artifacts live under PDL_HOME, outside the repo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    home: Path

    @property
    def catalog(self) -> Path:
        return self.home / "catalog.duckdb"

    @property
    def derived(self) -> Path:
        return self.home / "derived"

    def keyframe_dir(self, item_id: str) -> Path:
        # Shard by hash prefix so no single directory gets huge.
        return self.derived / "keyframes" / item_id[:2] / item_id


def get_paths(home: str | os.PathLike | None = None) -> Paths:
    root = Path(home or os.environ.get("PDL_HOME", Path.home() / "pdl-home")).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return Paths(home=root)
