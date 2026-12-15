# Difficulty map

Owner's view: the hardest piece is a general framework for cataloguing a huge
amount of data, plus the ingest-time-reasoning architecture. Getting this right
is what avoids building countless separate apps and is what makes decisions
fast at scale.

Assistant's view (owner's ratings may be revised as understanding grows):

| Easier than it looks | Medium | Genuinely hard |
|---|---|---|
| Storage & networking | Catalog schema & plugin contract | Bank & event connectors (MFA, brittle scraping, ToS) |
| Semantic media search (embeddings) | Enrichment throughput (GPU, queueing) | Entity resolution across domains |
| Speech transcription | Finance domain models | Scheduler / optimizer |
| Offline language library | | Nudges that stay useful (relevance, timing) |
| | | Choosing what to extract at ingest (under- vs over-extraction) |

Bank data alternatives to scraping (in order of preference): CSV/OFX exports,
email receipt parsing, aggregators (privacy trade-off). Scraping is a last resort.
