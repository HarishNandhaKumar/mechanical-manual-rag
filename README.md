# Engineering Manuals Copilot

A retrieval-augmented (RAG) assistant over equipment manuals (pumps, compressors, CNC, HVAC,
OSHA safety). Ask a technical question and get an answer **cited to the document and page**.
If the manuals don't contain the answer, it says **"Not found in the manuals"** instead of guessing.

> 🚧 **Status:** Phase 0 (project setup) complete. See [`PROGRESS.md`](PROGRESS.md) for the build log.

## Key features (planned)
- **Hybrid retrieval:** pgvector semantic search + Postgres full-text search (for part numbers),
  fused with Reciprocal Rank Fusion, then re-ranked by a cross-encoder.
- **Grounded answers:** every claim carries a `[document, page]` citation that is validated
  against the retrieved chunks.
- **Refusal:** a re-rank score threshold stops the model from answering off-topic questions.
- **Table-aware ingestion:** spec and torque tables are extracted as Markdown, not flattened text.
- **Measured:** golden-set evaluation comparing vector / keyword / hybrid / hybrid + re-rank.

## Tech stack
| Layer | Choice |
|---|---|
| Language / packaging | Python 3.12, [uv](https://docs.astral.sh/uv/) |
| API | FastAPI |
| Database | PostgreSQL 16 + pgvector |
| Embeddings / re-ranking | fastembed (`bge-small-en-v1.5`, `ms-marco-MiniLM-L-6-v2`), run locally |
| LLM | Claude API |
| PDF parsing | PyMuPDF, pdfplumber |
| UI | Streamlit |
| Infra | Docker, AWS free tier (EC2 + RDS), GitHub Actions |

## Local quickstart
Prerequisites: [uv](https://docs.astral.sh/uv/getting-started/installation/), Docker Desktop.

```bash
git clone https://github.com/HarishNandhaKumar/mechanical-manual-rag.git
cd mechanical-manual-rag

uv sync                          # create .venv and install locked dependencies
cp .env.example .env             # then edit .env: API keys, DB password
uv run pre-commit install        # lint/format checks on every commit

docker compose up -d             # start Postgres + pgvector
docker compose ps                # wait for "(healthy)"
```

> **Port 5432 already in use?** If you have a native Postgres installed, set `POSTGRES_PORT=5433`
> in `.env` and use `:5433` in `DATABASE_URL`.

Verify the setup:
```bash
uv run python -c "from app.config import get_settings; print(get_settings().app_env)"
```

## Project layout
```
app/            application code (config, ingestion, RAG pipeline, API)
docs/           system design and build plan
docker-compose.yml   local Postgres + pgvector
.env.example    configuration template (copy to .env)
```

## Design
Full system design and phased build plan: [`docs/System_Design_and_Build_Plan.pdf`](docs/System_Design_and_Build_Plan.pdf).
