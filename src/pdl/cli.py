"""pdl: personal data layer CLI.

`scan`, `ingest`, `status` and the extractor commands print aggregates only
(counts, durations, extensions), never filenames or metadata values, so their
output is safe to paste into a cloud assistant.
`search` prints YOUR data (paths, captions, speech). Don't paste its output.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from pdl import catalog
from pdl.config import get_paths
from pdl.connectors import folder
from pdl.extractors import base


def _progress(label):
    def f(n, total):
        if n == total or n % 10 == 0:
            print(f"\r  {label}: {n}/{total}", end="" if n < total else "\n", file=sys.stderr, flush=True)
    return f


def _extractors(args):
    from pdl.extractors.captions import Captions
    from pdl.extractors.embeddings import Embeddings
    from pdl.extractors.segments import Segments
    from pdl.extractors.shots import Shots
    from pdl.extractors.transcripts import Transcripts

    exs = [Segments()]
    if not getattr(args, "skip_transcripts", False):
        exs.append(Transcripts())
    exs += [Embeddings(), Shots()]
    if not getattr(args, "skip_captions", False):
        exs.append(Captions())
    only = getattr(args, "only", None)
    return [e for e in exs if not only or e.name == only]


def cmd_scan(args, con, paths):
    rep = folder.scan(con, [Path(r) for r in args.roots])
    print(f"scan: seen={rep.seen} new_items={rep.new_items} unchanged={rep.unchanged} "
          f"duplicate_or_moved={rep.new_paths_existing_item} errors={rep.errors}")
    if rep.skipped_ext:
        top = ", ".join(f"{e}:{c}" for e, c in rep.skipped_ext.most_common(10))
        print(f"skipped (unsupported extensions): {top}")


def cmd_extract(args, con, paths):
    for ex in _extractors(args):
        s = base.run(con, paths, ex, limit=args.limit, progress=_progress(ex.name))
        print(f"{ex.name}: items_ok={s['ok']} items_error={s['error']} rows_written={s['rows']}")


def cmd_ingest(args, con, paths):
    cmd_scan(args, con, paths)
    cmd_extract(args, con, paths)


def cmd_status(args, con, paths):
    q = lambda sql: con.execute(sql).fetchall()  # noqa: E731
    for kind, n, gb, hrs in q("SELECT kind, count(*), round(sum(size_bytes)/1e9,2), "
                              "round(coalesce(sum(duration_s),0)/3600,2) FROM items GROUP BY kind ORDER BY kind"):
        print(f"  {kind:6} items={n} size_gb={gb}" + (f" hours={hrs}" if kind == "video" else ""))
    print("  capture-time source:", ", ".join(f"{s}={n}" for s, n in q(
        "SELECT captured_at_source, count(*) FROM items GROUP BY 1 ORDER BY 2 DESC")) or "-")
    (gps,) = con.execute("SELECT round(100.0*avg((gps_lat IS NOT NULL)::INT),1) FROM items").fetchone()
    print(f"  with GPS: {gps}%")
    for ex, ver, st, n, secs in q("SELECT extractor, version, status, count(*), round(sum(seconds),1) "
                                  "FROM extractor_runs GROUP BY ALL ORDER BY ALL"):
        print(f"  extractor {ex} v{ver}: {st}={n} ({secs}s)")
    for err, n in q("SELECT regexp_extract(error, '^[A-Za-z]+'), count(*) FROM extractor_runs "
                    "WHERE status='error' GROUP BY 1 ORDER BY 2 DESC LIMIT 5"):
        print(f"  error type {err}: {n}")
    (segs,) = con.execute("SELECT count(*) FROM segments").fetchone()
    (vecs,) = con.execute("SELECT count(*) FROM segment_vectors").fetchone()
    print(f"  segments={segs} embedded={vecs}")
    (shots, avg_len, med_len, long_n) = con.execute(
        """SELECT count(*), round(avg(end_s - start_s), 1), round(median(end_s - start_s), 1),
                  count(*) FILTER (WHERE end_s - start_s >= 59)
           FROM shots JOIN items USING (item_id) WHERE kind = 'video'""").fetchone()
    print(f"  video shots={shots} avg_len_s={avg_len} median_len_s={med_len} capped_at_60s={long_n}")
    (caps, empty_caps, lm) = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE coalesce(caption,'') = ''), count(landmark) FROM shot_captions"
    ).fetchone()
    print(f"  captioned shots={caps} (empty={empty_caps}, with_landmark={lm})")
    (spans, vids_speech) = con.execute(
        "SELECT count(*), count(DISTINCT item_id) FROM transcript_spans").fetchone()
    langs = ", ".join(f"{l}={n}" for l, n in q(
        "SELECT coalesce(lang,'?'), count(DISTINCT item_id) FROM transcript_spans GROUP BY 1 ORDER BY 2 DESC LIMIT 5"))
    print(f"  transcript spans={spans} videos_with_speech={vids_speech}" + (f" languages: {langs}" if langs else ""))


def _fmt_t(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def cmd_search(args, con, paths):
    import time

    from pdl import models, search

    t0 = time.monotonic()
    emb = models.embedder()
    t1 = time.monotonic()
    hits = search.search(con, " ".join(args.query), embedder=emb, limit=args.limit)
    t2 = time.monotonic()
    print("(contains your data; don't paste this output anywhere)\n")
    for i, h in enumerate(hits, 1):
        where = "" if h.kind == "photo" else f" @ {_fmt_t(h.start_s)}-{_fmt_t(h.end_s)}"
        if h.kind == "video" and h.best_s is not None:
            where += f" (best moment {_fmt_t(h.best_s)})"
        print(f"{i:2}. {h.path}{where}")
        if h.more:
            print(f"    also at: {', '.join(_fmt_t(t) for t in sorted(h.more))}")
        print(f"    matched: {', '.join(f'{k}#{v}' for k, v in h.signals.items())}")
        if h.caption:
            print(f"    seen: {h.caption}")
        if h.said:
            print(f"    said: {h.said[:160]}")
    if not hits:
        print("no results")
    print(f"\n[{len(hits)} results; model load {t1 - t0:.1f}s, query {(t2 - t1) * 1000:.0f}ms]", file=sys.stderr)


def cmd_models_pull(args, con, paths):
    if os.environ.get("PDL_ALLOW_DOWNLOAD") != "1":
        # Re-run with downloads allowed. The offline lock is set at import time.
        con.close()
        env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")}
        env["PDL_ALLOW_DOWNLOAD"] = "1"
        os.execvpe(sys.executable, [sys.executable, "-m", "pdl.cli", *sys.argv[1:]], env)

    from huggingface_hub import snapshot_download

    from pdl import models

    print("downloading embedding model ...")
    models.embedder()
    print("downloading whisper model ...")
    snapshot_download(models.WHISPER_MODEL)
    c = models.Captioner()
    try:
        ok = c.available()
    except OSError:
        ok = None
    if ok:
        print(f"caption model {models.VLM_MODEL}: present in ollama")
    elif ok is None:
        print("ollama isn't running: start the Ollama app, then re-run this")
    else:
        print(f"caption model missing: run  ollama pull {models.VLM_MODEL}")
    print("done. From now on pdl runs offline.")


def main(argv=None):
    p = argparse.ArgumentParser(prog="pdl")
    p.add_argument("--home", help="data dir (default $PDL_HOME or ~/pdl-home)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_extract_flags(s):
        s.add_argument("--limit", type=int, help="max items per extractor (for trial runs)")
        s.add_argument("--skip-captions", action="store_true", help="skip the slow vision-LLM step")
        s.add_argument("--skip-transcripts", action="store_true")
        s.add_argument("--only", choices=["segments", "transcripts", "embeddings", "shots", "captions"])

    s = sub.add_parser("scan", help="register photos/videos from folders")
    s.add_argument("roots", nargs="+")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("extract", help="run pending extractors on the catalog")
    add_extract_flags(s)
    s.set_defaults(fn=cmd_extract)

    s = sub.add_parser("ingest", help="scan + all extractors")
    s.add_argument("roots", nargs="+")
    add_extract_flags(s)
    s.set_defaults(fn=cmd_ingest)

    s = sub.add_parser("status", help="aggregate catalog stats (safe to share)")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("search", help="search your media (output contains your data)")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(fn=cmd_search)

    s = sub.add_parser("models", help="model management")
    msub = s.add_subparsers(dest="mcmd", required=True)
    m = msub.add_parser("pull", help="one-time download of all models (needs internet)")
    m.set_defaults(fn=cmd_models_pull)

    args = p.parse_args(argv)
    paths = get_paths(args.home)
    con = catalog.connect(paths.catalog)
    try:
        args.fn(args, con, paths)
    finally:
        con.close()


if __name__ == "__main__":
    main()
