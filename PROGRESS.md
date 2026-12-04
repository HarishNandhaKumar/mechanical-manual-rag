# Build Progress: Engineering Manuals Copilot

> Single source of truth for where we are. Claude reads this at the start of every session
> and updates it after each step. Full design: `docs/System_Design_and_Build_Plan.pdf`.

## ▶ Current position
- **Phase:** 2: Chunking + DB + ingestion (Phase 1 ✅ done 2026-12-04)
- **Last done:** Chunker + its tests pushed (`018104e`, `210d070`). Full suite 46 passed; ruff/mypy clean. Session paused 2026-12-05 with a clean tree.
- **Next step:** `app/db.py` + `app/models.py` (Claude writes + tests fully; keep the Why/Concepts/How explanation).
  - `db.py`: SQLAlchemy 2.0 engine + `sessionmaker` from `get_settings().database_url` (psycopg 3); a `get_session()` context manager / FastAPI dependency.
  - `models.py`: `documents` (id, filename, sha256 unique, title, manufacturer, machine_model, equipment_type, doc_type, source_url, page_count, created_at), `chunks` (id, document_id FK cascade, chunk_index, page_number, chunk_type, section, text, token_count, `embedding Vector(EMBEDDING_DIM=384)` via `pgvector.sqlalchemy`, `tsv` tsvector for keyword search), `query_logs` (id, question, filters, top chunk ids/scores, answer, refused, latency_ms, created_at). Fields map 1:1 to `manifest.csv` and `chunker.Chunk`.
  - Then: Alembic setup + first migration (`CREATE EXTENSION vector`, HNSW index on embedding, GIN on tsv).
  - Before starting: `docker compose up -d` (DB on **localhost:5433**), confirm `(healthy)`.
- **Notes (chunker done; keep for eval):**
  - Heading over-flagging (bold labels) is **handled** by the font-size heading stack (labels nest under the real heading). Tiny chunks (<30 tok, mostly figure captions) are kept; revisit only if eval shows noise.
  - Full-corpus parse takes ~26 min (two table detectors; Trane Precedent ~4 s/page). Cache parsed output in `data/processed/` (git-ignored) in `pipeline.py` so re-runs don't re-parse.
  - Use `import pymupdf` (the `fitz` alias is deprecated). Page numbers are 1-based PDF indices (used in citations).
- **Blockers / open questions:** none. Ingest code + manifest pushed in `2607917`; `.env.example` restored in `ea594c2`. Notes: `gh` CLI not installed; pushes use Git Credential Manager; local DB is on port 5433)

Status legend: `[ ]` todo · `[~]` in progress / waiting on user check · `[x]` done and verified

---

## Phase 0: Project setup
Concepts: virtual envs, dependency locking, git hygiene, 12-factor config, Docker basics.
- [x] 1. `.gitignore`: created, repo initialized, committed in `2f6d3b1`
- [x] 2. `pyproject.toml` + `uv.lock`: `uv init --bare`, pinned 3.12, runtime + dev deps added; import check passed
- [x] 3. `.env.example`: config template (no real secrets); `.env` verified ignored
- [x] 4. `app/config.py`: pydantic-settings reads `.env`; required secrets, bounds, overlap<size and DB-driver validators; `get_settings()` cached
- [x] 5. `docker-compose.yml`: `pgvector/pgvector:pg16` db service only; healthcheck, `pgdata` volume, bound to 127.0.0.1
- [x] 6. `.pre-commit-config.yaml`: ruff-check (--fix) + ruff-format v0.17.6, pre-commit-hooks v6.0.0 hygiene; rules E,F,I,UP,B,SIM, line-length 100
- [x] 7. `README.md` stub: pitch, features, stack, quickstart (incl. 5433 tip), layout
- [x] Phase 0 commits pushed: lint config → config → db → docs (`7294971`) ✅ **Phase 0 done**
- **Done when:** `uv run python -c "import fitz, fastembed, anthropic"` works, DB container healthy, first commit pushed.

## Phase 1: Data collection + PDF parsing
- [x] Download 8–12 public manuals → `data/raw/`: 11 docs (2 pump, 2 compressor, 2 CNC, 2 HVAC, 3 OSHA); quality-checked (82–100% text pages, tables present)
- [x] `data/raw/manifest.csv` (filename, title, manufacturer, machine_model, equipment_type, doc_type, source_url)
- [x] `app/ingest/pdf_parser.py`: per-page text blocks + heading flags + tables; line-level table de-dup; repeated header/footer removal; `python -m` debug CLI
- [x] `app/ingest/tables.py`: table → Markdown; **PyMuPDF primary + pdfplumber fallback** (clean/normalize/≥2×2 filter, external headers, bbox for de-dup); re-verified
- [x] Unit test on a known torque table: `tests/test_tables.py` (12 unit + 6 integration on Blackmer p46; integration skips if PDF absent); pytest config in `pyproject.toml`
- **Done when:** a known page and its table print correctly as Markdown. ✅ **Phase 1 done**

## Phase 2: Chunking + DB + ingestion
- [x] `app/ingest/chunker.py` (typed by user in 4 steps; verified identical behaviour): heading hierarchy by font size (stack), ~350 tokens / 50 overlap (line-level packing), never crosses a page; one chunk per table, big tables split by rows with header repeated; dot-leader normalization; `python -m` debug CLI
- [x] `tests/test_chunker.py`: 28 tests on hand-built pages (no PDF, 0.5 s); mutation-checked: 10 deliberate bugs all caught
- [ ] `app/db.py`, `app/models.py`: SQLAlchemy models (documents, chunks, query_logs)
- [ ] Alembic setup + first migration (vector extension, HNSW + GIN indexes)
- [ ] `app/rag/embedder.py`: fastembed bge-small, batched
- [ ] `app/ingest/pipeline.py`: parse → chunk → embed → upsert, sha256 idempotent
- [ ] `scripts/ingest.py`: CLI
- **Done when:** all PDFs ingested; re-run inserts 0 rows.

## Phase 3: Retrieval (hybrid + re-rank)
- [ ] `app/rag/retriever.py`: `vector_search()` + `keyword_search()` with filters
- [ ] `app/rag/fusion.py`: RRF
- [ ] `app/rag/reranker.py`: cross-encoder
- [ ] Comparison script on 10 questions
- **Done when:** part-number query hits via keyword, paraphrase via vector, right page in top 3 after re-rank.

## Phase 4: Generation, citations, refusal
- [ ] `app/rag/prompts.py`
- [ ] `app/rag/generator.py`: Claude API, timeout, retries, temperature 0
- [ ] `app/rag/citations.py`: parse + validate cites
- [ ] Refusal threshold on top re-rank score
- **Done when:** 5 answerable questions cited correctly; 5 off-topic → "Not found in the manuals."

## Phase 5: FastAPI service
- [ ] `app/schemas.py`, `app/logging.py`, `app/main.py` (lifespan loads models once)
- [ ] `app/api/query.py`, `documents.py`, `health.py`
- [ ] API key auth, rate limiting, CORS, request-ID middleware, `query_logs` writes
- [ ] Unit + integration tests
- **Done when:** Swagger `/docs` works, `pytest` green, JSON logs with latency.

## Phase 6: Streamlit UI
- [ ] `ui/streamlit_app.py`: question box, filters, answer, citation cards, "Not found" state

## Phase 7: Evaluation
- [ ] `eval/golden_set.jsonl` (~80 Qs, ~30% table, ~15% unanswerable)
- [ ] `eval/run_eval.py`: modes vector | keyword | hybrid | hybrid_rerank
- [ ] Tune chunk size, top-k, refusal threshold; ablation table in README

## Phase 8: Dockerize
- [ ] `docker/Dockerfile.api` (multi-stage, non-root, model baked in), `docker/Dockerfile.ui`
- [ ] Full local `docker compose up`

## Phase 9: AWS free-tier deployment
- [ ] Billing alarm + budget; confirm free-plan type
- [ ] RDS Postgres 16 db.t4g.micro + `CREATE EXTENSION vector`
- [ ] EC2 t3.micro: Docker, 2 GB swap, security groups
- [ ] Ingest into RDS via SSH tunnel
- [ ] `docker-compose.prod.yml` + `Caddyfile` + DuckDNS → HTTPS live link

## Phase 10: CI/CD + polish
- [ ] `.github/workflows/ci.yml`: ruff, mypy, pytest, docker build
- [ ] `.github/workflows/deploy.yml`: GHCR push + SSH deploy
- [ ] README: architecture, eval table, live link, demo GIF, resume bullets

---

## Decisions log
- 2026-12-04: **Table detection: PyMuPDF `find_tables()` primary, pdfplumber fallback** (plan said pdfplumber only). Blackmer p46 showed pdfplumber's lines strategy dropping the 2 outer columns (Bolt Size, Stainless Steel) of a 4-col torque table; PyMuPDF got all 4 + the external header row. Corpus sample: pdfplumber 246 tables avg 2.7 cols vs PyMuPDF 100 avg 5.4 cols, similar speed. Fallback tables kept only where PyMuPDF found nothing (<30% overlap). Text de-dup against tables done per *line* (centre-in-bbox), not per block, so partially detected tables never delete undetected columns.
- 2026-12-04: Claude downloaded the corpus (user request) instead of user. Added `equipment_type` column to manifest (UI/API filter). Haas mill (404 p) + lathe (460 p) kept despite 300-page guideline (rich CNC content; ingestion cost is small); watch for CNC dominating retrieval in eval. Blackmer + Chicago Pneumatic PDFs are distributor-hosted copies (no manufacturer link found); Quincy (403) and OSHA 3067 (404) unavailable, replaced by CP QRS + OSHA 3157. Use `import pymupdf` (the `fitz` alias is deprecated).
- 2026-12-04: Commit tool config (pyproject `[tool.ruff]`, `.pre-commit-config.yaml`) *before* the code it checks; pre-commit stashes unstaged changes, so uncommitted config is invisible to hooks (ruff fell back to 88 cols).
- 2026-12-04: Local Docker DB published on host port **5433** (native Windows `postgresql-x64-18` service owns 5432). Set via `POSTGRES_PORT` + `DATABASE_URL` in `.env`; container still uses 5432 internally. `vector` extension will be created by the first Alembic migration, not an init script (works on RDS too).
- 2026-12-05: **Claude writes files in full and tests them** (user tried typing chunker from chat, then reverted). Tests are mutation-checked: deliberately break the code on a scratch copy and confirm a test fails.
- 2026-12-05: Chunker: **headings nest by font size** (new heading closes open headings of same/smaller size) instead of "consecutive headings" merge: the latter lost `11.0 FASTENER TORQUE VALUES` on Blackmer p46 when a table sat between headings. Token count approximated as words+punctuation (regex) and injected as a parameter; real tokenizer can replace it later. Dot leaders/underscore runs collapsed (a ToC row was 2,636 tokens). Tiny chunks (<30 tok, mostly figure captions: 17–24% in pump/compressor manuals) kept for now; revisit with eval.
- 2026-12-05: Keep `.env.example` public (placeholders only). Undo pushed changes with `git revert`, never history rewrite/force-push, unless a real secret leaks (then: revoke key first, then purge).
- 2026-12-04: Streamlit deferred to Phase 6 (separate UI image keeps API image small); dev group = ruff, mypy, pytest, pre-commit.
- 2026-12-03: Claude API (haiku dev / sonnet final); local fastembed models (bge-small-en-v1.5, ms-marco-MiniLM-L-6-v2); AWS free tier (EC2 + RDS); guide-and-review teaching, one file at a time.

## Session log
- 2026-12-03: System design approved; plan PDF generated in `docs/`; `.gitignore` created.
- 2026-12-03: First commit `2f6d3b1`; remote `origin` = github.com/HarishNandhaKumar/mechanical-manual-rag; pushed `main`.
- 2026-12-04: Installed uv; created `pyproject.toml`, `uv.lock`, `.python-version`; `import fitz, fastembed, anthropic, fastapi` OK.
- 2026-12-04: Created `.env.example` (app, DB, Claude, models, retrieval, API sections); user copied to `.env`.
- 2026-12-04: Created `app/config.py` (+ `app/__init__.py`); mypy clean; user verified masked key + validation error on bad override.
- 2026-12-04: Created `docker-compose.yml`; resolved port clash with native Postgres 18 by moving to 5433; container healthy, `vector` extension available.
- 2026-12-04: Added pre-commit + ruff config; hook auto-wrapped an over-long line in `app/config.py`; second run all green.
- 2026-12-04: `.env.example` found missing (likely renamed to `.env`), restored. README stub added. Hit pre-commit stash/config ordering issue; fixed by committing lint config first. Phase 0 pushed; **Phase 0 complete**.
- 2026-12-04: Phase 1 started: searched official sources, downloaded 11 PDFs, ran quality report (pages, text coverage, English ratio, sampled tables), drafted `manifest.csv`.
- 2026-12-04: Manifest verified by user (committed later in `2607917`).
- 2026-12-04: Created `app/ingest/tables.py` (+ `app/ingest/__init__.py`); mypy/ruff clean; Blackmer p47 renders correctly.
- 2026-12-04: `tables.py` verified by user (2 tables on Blackmer p46, edge cases OK).
- 2026-12-04: Built `pdf_parser.py`; testing on Blackmer p46 exposed missing table columns → switched to PyMuPDF-primary tables and line-level de-dup; p46 now has the full 28×4 torque table with header and no lost text.
- 2026-12-04: Full-corpus parse OK (11 PDFs, 589 tables, ~26 min). User verified p46 output + helper checks. Known: bold column labels of partially detected tables get flagged as headings (revisit in chunker).
- 2026-12-04: Added `tests/test_tables.py` + `[tool.pytest.ini_options]`; 18 passed in ~3 s.
- 2026-12-04: Tests verified by user (18 passed; skip path 12/6); pushed. **Phase 1 complete.** Found at pause: ingest code + manifest never committed (only tests pushed) → listed as blocker. Session paused; resume at Phase 2 `chunker.py`.
- 2026-12-05: Verified `2607917` (ingest code + manifest) on origin; blocker cleared. User asked to purge `.env.example` from history; checked that every committed version holds only placeholders; user chose to keep it (template stays public, no history rewrite).
- 2026-12-05: Push rejected: remote had `a0b1b88` ("Delete .env.example", made on GitHub web). User chose restore: `pull --rebase` + `git revert a0b1b88` → `ea594c2`; verified on origin, file identical to original.
- 2026-12-05: Built `chunker.py`; first run lost real heading + had a 2,636-token ToC chunk → switched to font-size heading stack, dot-leader normalization, oversized-row splitting. Blackmer: 182 chunks, max 350 tok; checked on Xylem, OSHA 3120, CP QRS.
- 2026-12-05: User asked to type code themselves: emptied `chunker.py`; giving it in 4 steps in chat (header+types → headings → packing → page logic+CLI).
- 2026-12-05: User finished typing `chunker.py` (caught an unsaved/partial `split_table` via ruff F841; fixed). Review: identical output to reference.
- 2026-12-05: Wrote `tests/test_chunker.py` (28 tests). Mutation check found an untested heading-size tolerance boundary → added boundary test; now 10/10 mutants killed. Full suite 46 passed.
- 2026-12-05: Verified `210d070` on origin; paused. Resume at `app/db.py` + `app/models.py`.
