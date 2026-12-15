# Phase 1: Photo & video ingest, queryable end to end

**Status:** in progress (started 2026-12-14)
**Goal:** ask real questions of real local media and get the right items/clips
back in under a second. Everything runs offline. Models are downloaded once at
setup, and there's no network at runtime.

**Constraints**
- Source: local folders (v1). NAS and other sources come later.
- Hardware: Apple Silicon laptop, 16 GB RAM class. Models must fit in that budget.
- Privacy: the cloud assistant writes code and tests it only on synthetic
  media. The owner runs it on real media and reports issues in plain terms.
  The assistant never reads real files, catalog contents, or query results.
- Originals are never modified or moved. The catalog references them by path +
  content hash.

## Tasks
| # | Task | Output | Status |
|---|---|---|---|
| 1.1 | Scaffold repo (uv, DuckDB, CLI, synthetic fixture generator, tests) | `pdl` CLI | done (synthetic tests pass) |
| 1.2 | Manifest connector: walk folders, hash, EXIF/ffprobe metadata | `items` table | built; awaiting first real run |
| 1.3 | Owner writes ~20 real questions + expected answers **before** results | private eval file (never shared) | todo (owner) |
| 1.4 | Segment extractor: scene cuts + keyframe every N s; photos = 1 segment | `segments` + keyframe JPEGs | done; 1 real file OK (v2 adds cut flags) |
| 1.5 | Transcription extractor (local Whisper large-v3-turbo, mlx) | `transcript_spans` | built; synthetic OK |
| 1.6 | Embedding extractor (SigLIP ViT-B-16, per keyframe) | `segment_vectors` | built; synthetic OK |
| 1.6b | Shot extractor: merge segments into semantic shots (hard cut OR embedding drift, max 60 s) | `shots` | built; DRIFT_SIM needs real-data calibration |
| 1.7 | Caption extractor: ONE call per shot, 3 frames (qwen3-vl:4b-instruct via ollama) | `shot_captions` | built; synthetic OK |
| 1.8 | Query CLI: text → ranked shots (visual + caption + transcript, RRF) | `pdl search "..."` | built; synthetic OK |
| 1.9 | Eval runner: scores the owner's question file locally, prints only pass/fail counts | `pdl eval` | todo |
| 1.10 | Throughput report: media-hours processed per compute-hour, per extractor | `pdl stats` | todo |

**Exit criterion:** most eval questions return the right item in the top 5,
in under 1 s. A written list of misses and why.

## Phase 2 (one level only)
- Plugin contract + versioned, idempotent extractor runs
- Canonical entities: face clustering + naming, places (GPS + landmarks)
- Overnight batch scheduler + full-library backfill
- Storage decision informed by 1.10 numbers
- Query surface for the local LLM (CLI/MCP)

## Findings from real runs (logged, not yet acted on)
Owner asked to keep these in mind without solving them now.

| # | Date | Finding | Notes |
|---|---|---|---|
| F1 | 2026-12-14 | First keyframe isn't at 0:00 | By design: v1 takes keyframes at segment **midpoints** to avoid fades and blur at cuts. Owner expects the first frame at 0:00. Revisit when clipping/preview needs land (e.g. also store a start frame per segment). |
| F2 | 2026-12-14 | Keyframes are lower quality | By design: 512px JPEGs for indexing and sanity checks. Principle: **production clips are always cut from the original source** with ffmpeg, never from derived keyframes. Segments store start/end times for exactly this. |
| F3 | 2026-12-14 | Apple Photos sidecar/metadata (GPS etc.) not used | The test file was exported without it. Apple data can live in the Photos library DB / iCloud originals / XMP or AAE sidecars, not only in the file. Future connector: read the Photos library or sidecars and merge GPS, places, people, and favorites. |
| F4 | 2026-12-14 | No descriptions or objects yet | Expected: tasks 1.5–1.7 (transcript, embeddings, captions). |
| F5 | 2026-12-14 | Captions were per 8 s frame, ~49 s each (≈6 h per footage-hour) | Owner: caption per clip, not per frame. Fixed: shots + one call per shot. Cause of slowness: qwen3-vl:8b is a *thinking* model (~700 hidden tokens/call, ignores think=false). Switched to qwen3-vl:4b-instruct. Now ~12 s per shot; whole pipeline ≈25 s per footage-minute. |
| F6 | 2026-12-14 | Image size doesn't change VLM cost | qwen3-vl resizes every image to ~1.1k tokens. Cost lever = frames per shot (1≈4 s, 2≈6 s, 4≈11 s). Using 3. Default ollama context (4096) is too small for 4 frames; set num_ctx=8192. |
| F7 | 2026-12-14 | Embedding drift alone merged a red→blue hard cut into one shot | Semantic embeddings see 'plain red' ≈ 'plain blue'. Fix: hard cuts always split; drift only splits continuous footage. DRIFT_SIM=0.80 is a guess; calibrate on real footage via `pdl status` shot-length stats. |
| F8 | 2026-12-14 | `pdl search` cold start ≈20 s (model load), then ≈0.6 s/query | Violates the 'no waits' principle. Future: keep the embedding model resident (small local daemon). |
| F9 | 2026-12-14 | Upstream re-runs left downstream outputs stale | Fixed: extractors declare `downstream`; a successful re-run invalidates dependants for that item. |
| F10 | 2026-12-14 | First real run: search for "city" found the right cityscape clip. Landmark field was NULL | Owner: search feels right. Landmark naming parked ("ignore for now"). Options when revisited: GPS place lookup (needs F3), visible-text signs, a larger model for a landmark-only pass. |
**Status 2026-12-14:** paused by owner after first successful real search.
