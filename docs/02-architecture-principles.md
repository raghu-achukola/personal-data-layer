# Architecture principles (agreed)

These were settled in the design conversation. Implementation details
(specific tools, models, hardware) are NOT decided.

## Product principles
- **Local and private by default.** No sending data to many third parties.
- **Offline-capable** wherever possible.
- **Nudges, not dashboards.** Proactive, relevant, well-timed.
- **The system makes decisions and the owner can override them.**
- **Low friction**: retrieval and decisions come to the owner. Waits
  are a failure mode.

## The core: ingestion + cataloguing layer
The single reusable, hard component. Gather data from sources, store raw data,
run enrichment programs to build a catalog. With the catalog exposed, an LLM
can answer questions and drive nudges and decisions.

### Reasoning happens at INGEST, not at query time (owner's key insight)
- Don't make an LLM scan 20 minutes of video to answer a question. That's the
  compute waste.
- When raw data lands, run a "play-by-play" extraction into structured form,
  e.g. `0:05–0:06 | face: X | objects: Y | description: ...`.
- Retrieval then becomes a fast indexed query, e.g.
  `SELECT ... FROM play_by_play p JOIN objects o ... WHERE o.name = 'Eiffel Tower'`.
- Ingestion is a **batch job**. Taking 8 hours overnight is fine. Data almost
  never needs to be second- or minute-fresh.
- For things that need freshness, separate **live decisions** from
  **historical context**. Keep a precomputed summary (e.g. of finances) as
  context and run intraday checks over the summary, not the full DB.

### Tiers
| Tier | Contents | Built | Queried by |
|---|---|---|---|
| Raw | Original video, statements, scrapes | On landing; immutable | Almost never (reprocessing only) |
| Catalog | Annotations, transactions, events, canonical entities | Nightly batch | SQL / vector / full-text indexes, milliseconds |
| Rollups | e.g. "dining is 80% of food spend for 60d", "last book club 7 weeks ago" | Nightly, from catalog | Nudges, planner |
| Live context | Today's summary + small intraday deltas | Incremental | Real-time decisions, LLM context |

Each tier reads only the tier below.

**Design rule:** at query time, never touch raw data, and touch the catalog
only through indexes. Anything expensive is precomputed or becomes a backfill
job.

### Catalog shape (proposed pattern, not final)
- Raw data is immutable (content-hash addressed).
- Everything is an **item** (video, photo, transaction, event, calendar entry)
  with **annotations** attached to the item or a time range:
  `{item, range, type, value, extractor, version, confidence}`.
- Three plugin kinds: **connectors** (source → raw), **extractors**
  (raw → annotations), **indexes/views** (annotations → queryable).
  A new source is a plugin, not a new app.
- Enrichment jobs are idempotent and versioned, keyed by
  (item, extractor, version), so a better model means re-running one extractor.
- Index types: relational (exact facts), vector (semantic), full-text.
- No universal ontology up front. Schemas grow per domain.

### Handling unknown future questions
Ingest-time extraction has to anticipate questions. Mitigations:
1. Per segment, store **structured facets** (faces, objects, places,
   transcript) AND a **catch-all embedding + dense caption**, so unanticipated
   semantic queries work without a rescan.
2. **Versioned extractors + background backfills.** A new question type becomes
   a new extractor run over old data across several nights.
3. **Canonical entities at ingest.** "Eiffel Tower", "Tour Eiffel",
   and a GPS pin must all resolve to one `place_id`. Same for people across
   photos/contacts/calendar/payments, and merchants across banks.

## Code vs models vs agents
Owner's open question: where does deterministic code end and agent-driven
extraction begin? Working rule of thumb proposed:
- **Models as functions inside deterministic pipelines. Agents only at the
  edges.**
- Example, video: deterministic scene detection/keyframe sampling → models per
  keyframe (embedding, caption/landmarks), speech-to-text with timestamps,
  face detection + clustering (owner names a cluster once) → write annotations.
  No agent involved.
- Agents earn their place in: writing/repairing connectors (scrapers break),
  one-off exploration of new sources, answering questions over the catalog.
- Many sources (banks, event sites) lack batch APIs, so scraping and image
  processing are likely a cross-cutting dependency, not only for media.

## Domain logic layers (still needed on top of the catalog)
The catalog makes retrieval easy, but each domain needs a thin, real logic layer:
- Finance: normalized transactions, card benefit rules, health-account eligibility. LLMs
  call these and don't do arithmetic over raw rows.
- Scheduling: a constraint-optimization problem. The LLM proposes, a
  solver/heuristic validates.
- Nudges: a trigger/rules layer. The hard part is relevance and timing, so
  nudges don't become ignored noise.

## Storage, network, compute
- Expected to exceed 1 TB quickly. Self-hosted for privacy.
- Owner's initial thought: multiple computers / external drives / networking.
  Assistant's view: 1–20 TB fits on one storage box (NAS/home server), so
  multi-machine is likely premature. Remote access via a private mesh VPN.
  Encrypted offsite backup (client-side encryption preserves privacy).
- The real constraint is **compute for ingest-time enrichment** (GPU time over
  years of video), which is exactly what overnight batch absorbs.

## Media pipeline as built (Phase 1, 2026-12-14)
```
scan -> segments (scene cuts + <=8 s pieces, 1 keyframe each, cut flags)
     -> transcripts (Whisper, per video)
     -> embeddings (SigLIP, per keyframe: cheap, dense, "best moment" search)
     -> shots (merge segments: hard cut OR embedding drift; max 60 s)
     -> captions (local VLM, ONE call per shot with 3 frames: the play-by-play)
search = RRF(visual per frame -> shot, caption keywords per shot, transcript keywords per shot)
```
Principle: **dense + cheap at the frame level, expensive work once per semantic unit (shot).**
