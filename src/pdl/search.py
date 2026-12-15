"""Search: text query -> ranked shots. Reads only catalog indexes, never raw media.

The unit of results is the SHOT (a semantic clip). Three independent signals,
fused with reciprocal-rank fusion (RRF) so their raw scores never need
calibrating against each other:
  visual     - query text embedding vs per-frame image embeddings; a shot ranks by its
               best frame, which also gives the 'best moment' timestamp inside the shot
  caption    - query words in the shot's caption / objects / landmark / visible text
  transcript - query words in speech overlapping the shot
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import duckdb

RRF_K = 60
POOL = 300
STOPWORDS = set("""a an the of in on at to for with and or me my show find all any some videos video
photos photo pictures picture clips clip of where when i im me we us our from that this is are""".split())


def terms(query: str) -> list[str]:
    toks = re.findall(r"[a-z0-9áéíóúñü]+", query.lower())
    return list(dict.fromkeys(t for t in toks if t not in STOPWORDS and len(t) > 1))


def rrf(rankings: dict[str, list[str]], k: int = RRF_K) -> list[tuple[str, float, dict]]:
    """{signal: [ids best-first]} -> [(id, score, {signal: rank})] best-first."""
    scores: dict[str, float] = {}
    hits: dict[str, dict] = {}
    for sig, ids in rankings.items():
        for r, sid in enumerate(ids, 1):
            scores[sid] = scores.get(sid, 0.0) + 1.0 / (k + r)
            hits.setdefault(sid, {})[sig] = r
    return sorted(((s, scores[s], hits[s]) for s in scores), key=lambda x: -x[1])


def _keyword_rank(con, doc_sql: str, ts: list[str]) -> list[str]:
    if not ts:
        return []
    # Word-prefix match: 'hik' matches 'hiking', 'red' doesn't match 'centered'.
    match = " + ".join("regexp_matches(doc, ?)::INT" for _ in ts)
    rows = con.execute(
        f"SELECT shot_id, ({match}) AS m FROM ({doc_sql}) WHERE m > 0 ORDER BY m DESC, shot_id LIMIT {POOL}",
        [rf"\b{t}" for t in ts],
    ).fetchall()
    return [r[0] for r in rows]


CAPTION_DOC = """
    SELECT shot_id, lower(concat_ws(' ', caption, array_to_string(objects, ' '), landmark, visible_text)) AS doc
    FROM shot_captions
"""

TRANSCRIPT_DOC = """
    SELECT sh.shot_id, lower(string_agg(t.text, ' ')) AS doc
    FROM shots sh JOIN transcript_spans t
      ON t.item_id = sh.item_id AND t.start_s < sh.end_s AND t.end_s > sh.start_s
    GROUP BY sh.shot_id
"""


@dataclass
class Hit:
    shot_id: str
    item_id: str
    score: float
    signals: dict
    start_s: float
    end_s: float
    best_s: float | None      # best-matching moment inside the shot (from visual), if any
    kind: str
    path: str | None
    caption: str | None
    said: str | None
    more: list[float] = field(default_factory=list)   # other matching shots in the same item (start times)


def _visual(con, model_id: str, qvec: list[float]) -> tuple[list[str], dict[str, float]]:
    rows = con.execute(
        f"""WITH top AS (
                SELECT segment_id, list_cosine_similarity(vec, ?::FLOAT[]) AS sim
                FROM segment_vectors WHERE model = ? ORDER BY sim DESC LIMIT {POOL})
            SELECT sh.shot_id, max(top.sim) AS sim, arg_max(sg.keyframe_s, top.sim) AS best_s
            FROM top
            JOIN segments sg ON sg.segment_id = top.segment_id
            JOIN (SELECT shot_id, unnest(segment_ids) AS segment_id FROM shots) sh
              ON sh.segment_id = top.segment_id
            GROUP BY sh.shot_id ORDER BY sim DESC""",
        [qvec, model_id]).fetchall()
    return [r[0] for r in rows], {r[0]: r[2] for r in rows}


def search(con: duckdb.DuckDBPyConnection, query: str, embedder=None, limit: int = 10) -> list[Hit]:
    rankings: dict[str, list[str]] = {}
    best: dict[str, float] = {}
    ts = terms(query)

    if embedder is not None and con.execute("SELECT count(*) FROM segment_vectors").fetchone()[0]:
        rankings["visual"], best = _visual(con, embedder.model_id, embedder.text(query))
    rankings["caption"] = _keyword_rank(con, CAPTION_DOC, ts)
    rankings["transcript"] = _keyword_rank(con, TRANSCRIPT_DOC, ts)

    by_item: dict[str, Hit] = {}
    for shot_id, score, sig in rrf({k: v for k, v in rankings.items() if v}):
        item_id = shot_id.rsplit(":", 1)[0]
        if item_id in by_item:
            if len(by_item[item_id].more) < 5:
                (st,) = con.execute("SELECT start_s FROM shots WHERE shot_id = ?", [shot_id]).fetchone()
                by_item[item_id].more.append(st)
            continue
        if len(by_item) < limit:
            by_item[item_id] = _hydrate(con, shot_id, item_id, score, sig, best.get(shot_id))
    return list(by_item.values())


def _hydrate(con, shot_id, item_id, score, sig, best_s) -> Hit:
    start, end, kind = con.execute(
        "SELECT sh.start_s, sh.end_s, i.kind FROM shots sh JOIN items i USING (item_id) WHERE shot_id = ?",
        [shot_id]).fetchone()
    path = con.execute("SELECT min(path) FROM item_paths WHERE item_id = ?", [item_id]).fetchone()[0]
    cap = con.execute("SELECT caption FROM shot_captions WHERE shot_id = ?", [shot_id]).fetchone()
    said = con.execute(
        "SELECT string_agg(text, ' ' ORDER BY start_s) FROM transcript_spans "
        "WHERE item_id = ? AND start_s < ? AND end_s > ?", [item_id, end, start]).fetchone()[0]
    return Hit(shot_id, item_id, score, sig, start, end, best_s, kind, path, cap[0] if cap else None, said)
