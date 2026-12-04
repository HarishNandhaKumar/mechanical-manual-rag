# Build Progress: Engineering Manuals Copilot

> Single source of truth for where we are. Claude reads this at the start of every session
> and updates it after each step. Full design: `docs/System_Design_and_Build_Plan.pdf`.

## ▶ Current position
- **Phase:** 0: Project setup
- **Last done:** File 6 `.pre-commit-config.yaml` + `[tool.ruff]` (hooks installed; all pass after auto-fix)
- **Next step:** File 7 `README.md` stub, then Phase 0 commit + push
- **Blockers / open questions:** none (note: `gh` CLI not installed; pushes use Git Credential Manager)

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
- [ ] 7. `README.md` stub
- [ ] First commit + push to GitHub
- **Done when:** `uv run python -c "import fitz, fastembed, anthropic"` works, DB container healthy, first commit pushed.

## Phase 1: Data collection + PDF parsing
- [ ] Download 8–12 public manuals (pump, compressor, CNC, HVAC, OSHA safety) → `data/raw/`
- [ ] `data/raw/manifest.csv` (filename, title, manufacturer, machine_model, doc_type, source_url)
- [ ] `app/ingest/pdf_parser.py`: per-page text blocks + tables
- [ ] `app/ingest/tables.py`: pdfplumber table → Markdown
- [ ] Unit test on a known torque table
- **Done when:** a known page and its table print correctly as Markdown.

## Phase 2: Chunking + DB + ingestion
- [ ] `app/ingest/chunker.py`: heading-aware, ~350 tokens / 50 overlap, never crosses a page; table chunks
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
- 2026-12-04: Local Docker DB published on host port **5433** (native Windows `postgresql-x64-18` service owns 5432). Set via `POSTGRES_PORT` + `DATABASE_URL` in `.env`; container still uses 5432 internally. `vector` extension will be created by the first Alembic migration, not an init script (works on RDS too).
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
