# Concepts & intuitions

A running notebook of the architecture ideas behind this project, written for
someone new to search, ML, and data pipelines. Each entry: the idea, why it
matters, and where it showed up here. Add to it as new intuitions land.

---

## Search & retrieval

### Tags vs embeddings vs query-time LLM: who handles which meaning
There are two bad extremes: "tag every possible word at ingest" (endless, goes
stale) and "have an LLM figure everything out at search time" (slow, scans
data). The middle splits the job three ways:

| Layer | Handles | Test | Example |
|---|---|---|---|
| **Tags at ingest** | Facts about the media | Would I *filter, count, or group* by it? | where (GPS→place), when, who, visible text, concrete objects (bridge, river) |
| **Embeddings** | Synonyms, broader concepts, compositions, vibes | Is it *another way of describing* what's visible? | "skyline", "urban", "golden hour", "cozy" |
| **Query-time LLM** | World knowledge needed to *interpret the query* | Does the query mention something the media can't know about itself? | "Eiffel Tower" → GPS filter near its coordinates + visual "iron lattice tower" |

The query-time LLM reads only the few words of the query, never the media or
the whole catalog, so it costs ~1 s and keeps "reasoning at ingest" intact.

*Showed up:* a cityscape tagged [river, bridge, buildings, sky] should still be
found by "skyline". Embeddings do that; nobody needs to add a "skyline" tag.

### Embeddings
A model turns an image (or text) into a list of numbers, a point in a
"meaning space". Similar things land close together. SigLIP is trained so that
a photo of a skyline and the *text* "a city skyline" land near each other, which
is why you can search images with words nobody typed as tags.
- Strength: open vocabulary, with no labels needed.
- Weakness: fuzzy. "Plain red screen" ≈ "plain blue screen" (both are "a solid
  color"), so they're bad at exact facts. Use tags or deterministic signals for those.

### Keyword vs semantic matching
Keyword matching finds the exact word ("buildings" matches only "buildings").
Semantic matching compares embeddings, so "skyline" matches "buildings and sky".
Good search uses both: keywords for precision, semantics for recall.

### Rank fusion (RRF)
With several signals (visual, caption, transcript) whose scores live on
different scales, don't add raw scores. Rank each list, then score each item by
how high it ranks in each: `Σ 1/(60 + rank)`. Robust, needs no tuning, and an
item that shows up in several lists rises.

---

## Pipeline design

### Reasoning at ingest, lookups at query time
Expensive understanding (watching video, transcribing, captioning) happens once,
overnight, when data arrives. Queries only read small precomputed indexes, so
they take milliseconds. The query side never touches raw video.

### Dense and cheap vs sparse and expensive
Do cheap work densely and expensive work once per *meaningful unit*.
- Frames (every ≤8 s): embeddings at ~0.3 s each. Precise "best moment".
- Shots (semantic clips): one vision-LLM call each, with several frames at once.
*Showed up:* per-frame captions were ~6 h per hour of footage. Per-shot brought
it to ~25 min.

### Deterministic signals beat model judgment for structure
A hard cut is detectable exactly with plain code (ffmpeg). Embedding similarity
is a fuzzy proxy. Use the exact signal where it exists and the fuzzy one only
where nothing exact is available (e.g. a slow pan with no cut).
*Showed up:* embeddings merged a red→blue hard cut into one shot.

### Versioned, idempotent extractors
Each processing step records "(item, step, version) done". Re-running skips
finished work. Bumping a version reprocesses only that step. When an upstream
step re-runs, it marks its downstream steps stale, so outputs never silently
mismatch.

### Get hands dirty early
Data pipelines are often *subtly* wrong (timezones, GPS sign, duplicates) in
ways unit tests miss. Run on real data early and keep an eval set of real
questions with expected answers, written before seeing results.

### Capture time is a trap
Different devices store time differently: photo EXIF is local wall-clock time,
QuickTime video is UTC, and Apple adds its own local-time tag. Always record
*which* source a timestamp came from.

---

## Local models

### Tokens and context windows
Models read and write in tokens. For vision models, **images become tokens
too**: qwen3-vl turns every image into ~1,100 tokens regardless of the pixel
size you send. The *context window* is how many tokens one call can hold
(input + output). ollama defaults to 4,096, a setting rather than a hardware
limit, so 4 frames (~4.1k tokens of input) overflowed it until it was raised.
*Lesson:* cost and speed scale with input tokens, so the lever is how many
frames per call, not image size.

### Thinking vs instruct models
"Thinking" variants write hidden reasoning before answering, which is great for
hard problems and wasteful for "describe this frame". The 8b thinking model
spent ~700 hidden tokens (~40 s) per caption. The 4b *instruct* model answers
directly in ~4 s. Pick the variant that matches the task.

### Offline by construction
Download models once, then lock the download library into offline mode and
only allow model endpoints on localhost. Privacy is enforced by the code, not
by good intentions.
