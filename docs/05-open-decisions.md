# Open decisions (as of 2026-12-13)

Do not resolve these unilaterally. Propose options; the owner decides.

1. ~~**Which ingestor first.**~~ DECIDED 2026-12-14: photos & videos from local folders. See `phases/phase-1-media-ingest.md`.
2. **Phase breakdown.** Not elaborated. Follow `04-working-rules.md` when it is.
3. **Project management tool.** Jira-like, cross-project. Must be usable by a
   local LLM (API), ideally self-hosted for consistency with the privacy goals.
4. **Local LLM / agent stack** that will run point on sensitive work.
5. **Hardware:** storage box, GPU/compute for enrichment, backup target.
6. **Concrete tech choices:** database, vector index, models, orchestration.
7. **Bank data access method** per institution.
8. **Cloud-assistant dev loop** (`06-dev-loop-and-isolation.md`): deferred,
   in-extremis option only. Default is 100% offline. If ever activated, the
   diagnostics-bundle allowlist format is undecided.
