# Movie RAG — portable version (FastAPI + Postgres/pgvector + LangGraph + Groq)

A port of the Databricks capstone (tag `v1-databricks`, notebooks in the repo root) to an
open stack that runs anywhere Docker runs. The pipeline behaves the same as the deployed
capstone model (MovieRAGModel v5): hybrid retrieval with filters, one result per title,
varied picks, JSON answers checked against the retrieved movies, and a DuckDuckGo web
fallback. On top of that it rewrites follow-up questions, skips movies already shown, always
keeps the best match, and limits free questions. Answers come from gpt-oss-120b on Groq (the
capstone used Llama 3.3 70B, which Groq has since retired; set `LLM_MODEL` to use another Groq
model).

Live: https://capstonemovierecommendation.vercel.app, with this API on Render and the catalog
in Neon.

```mermaid
flowchart LR
    UI[Next.js chat UI<br/>Vercel] -->|POST /chat| API[FastAPI]
    API --> G{{LangGraph}}
    G -->|1. rewrite follow-up| LLM[gpt-oss-120b<br/>Groq]
    G -->|2. retrieve| PG[(Postgres<br/>pgvector + full-text)]
    G -->|3. generate| LLM
    G -->|4. unhelpful?| WEB[DuckDuckGo]
    API -->|log turn, count quota| PG
```

Full design write-up with diagrams: [docs/SYSTEM_DESIGN.md](../docs/SYSTEM_DESIGN.md).

## What changed from the Databricks version

| Capstone (Databricks) | Portable version |
|---|---|
| Spark + Unity Catalog volume + Delta tables (`RAG_CATALOG_CAPSTONE.ipynb`) | `scripts/ingest.py`: pandas, same chunking, bulk `COPY` into Postgres |
| Databricks Vector Search, `query_type="HYBRID"` | pgvector cosine search + Postgres full-text search, merged with reciprocal rank fusion (`movie_rag/retriever.py`) |
| `databricks-gte-large-en` embedding endpoint | `BAAI/bge-small-en-v1.5` via fastembed, running locally on CPU (no API key) |
| `ChatDatabricks` (Llama 3.3 70B) | `ChatGroq` (gpt-oss-120b; `LLM_MODEL` to change) |
| MLflow pyfunc on Model Serving + keep-alive job | FastAPI in Docker (`movie_rag/api.py`) |
| Plain-Python retrieve → generate → grade → fallback | The same flow as a LangGraph state graph, plus a follow-up rewrite step (`movie_rag/graph.py`) |
| 3 picks sampled at random from the top 10 | Best match kept, 2 sampled from the rest; titles already shown are skipped |
| No usage limit | Free questions per visitor and per day, counted in Postgres (`movie_rag/quota.py`) |
| Delta table chat logging | `conversation_log` table in Postgres |
| Evaluation notebook | `scripts/evaluate.py`: same 38 questions and metrics, plus tests in CI |

## Run it locally

Requires Docker and a [Groq API key](https://console.groq.com/keys).

```bash
cd portable
cp .env.example .env              # add GROQ_API_KEY
docker compose up -d --build      # Postgres+pgvector on :5433, API on :8000

# load the movie CSV used in the capstone (put it in portable/data/)
docker compose exec api python scripts/ingest.py data/movies.csv --min-votes 50
```

`--min-votes` keeps movies with at least that many votes (needs a `vote_count` column).
The capstone indexed all ~1.06M rows; most are obscure titles, which makes retrieval
harder and needs about 1.5 GB for the vectors. Leave it at 0 to index everything.

Ask a question:

```bash
curl -s localhost:8000/chat -H 'Content-Type: application/json' -d '{
  "question": "A heist movie that takes place inside dreams",
  "history": [],
  "seen_titles": [],
  "filters": {"family_friendly": true, "genre": ""}
}'
# -> {"answer": "...", "movies": [{"title": "...", "genre": "...", "why": "..."}], "source": "catalog"}
```

Interactive API docs: http://localhost:8000/docs

## Free-question limit

Each visitor gets `FREE_QUESTIONS_PER_DAY` questions (default 10) per UTC day, and all
visitors together get `GLOBAL_DAILY_LIMIT` (default 500), which caps Groq spend. Counts live in
the `usage_quota` table, so they survive restarts. A failed answer is refunded.

- `GET /usage` returns `{limit, used, remaining, resets_at}` for the caller.
- `/chat` replies include the same `usage` object and `X-RateLimit-*` headers.
- Over the limit, `/chat` returns **429** with `error` set to `quota_exceeded` (this visitor) or
  `service_busy` (the global cap), plus `Retry-After`.

The chat UI shows the remaining count in the top bar and opens a pop-up when it runs out.

When `API_KEY` is set, `/chat` and `/usage` need the `X-API-Key` header, and the Next.js route
identifies each visitor with `X-Client-Id` (a keyed hash of their IP, so raw IPs are never stored).
Without `API_KEY`, the limit is per caller IP and `X-Client-Id` is ignored, so it can't be
used to dodge the limit.

## Evaluate retrieval

```bash
docker compose exec api python scripts/evaluate.py --out eval_results.json
```

| Setup | Corpus | precision@3 | hit rate@3 |
|---|---|---|---|
| Databricks Vector Search, gte-large (capstone, MLflow run `rag-retrieval-eval`) | ~1.06M movies | 0.018 | 0.053 |
| pgvector + full-text RRF, bge-small (first port) | 26,338 movies with ≥ 50 votes | 0.053 | 0.158 |
| + flat title weight, popularity boost, deeper search (current) | 26,338 movies with ≥ 50 votes | **0.228** | **0.684** |

What moved the score, each measured on the same 38 questions:

| Change | hit rate@3 |
|---|---|
| Vector search only / keyword search only | 0.132 / 0.053 |
| Title weighted no higher than genres and overview in keyword search | 0.158 (hit rate@10: 0.184 → 0.263) |
| Popularity boost, `POPULARITY_WEIGHT * ln(1 + votes)` | 0.632 |
| 200 candidates from each search instead of 30 | **0.684** |

The popularity boost (`POPULARITY_WEIGHT`, 0 turns it off) does most of the work: without it,
obscure films with similar descriptions outrank the well-known film a question describes. The
weights were tuned on the same 38 questions they are scored on, so treat the number as
optimistic until it is checked on new questions. Some misses are strict labels: the hobbit
question expects the 1978 animated *The Lord of the Rings*, and *The Fellowship of the Ring*
counts as a miss.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q          # unit tests: graph routing, parsing, API, ingestion, metrics
ruff check . && ruff format --check .
```

The pgvector integration tests (`tests/test_pgvector_integration.py`) run the real SQL and
need a database with the `vector` extension. They are skipped unless `TEST_DATABASE_URL` is
set, and they drop and recreate the tables in that database:

```bash
docker compose up -d db
TEST_DATABASE_URL=postgresql://movie_rag:movie_rag@localhost:5433/movie_rag pytest -q
```

GitHub Actions (`.github/workflows/portable-ci.yml`) runs lint, all tests against a pgvector
service container, and a Docker build on every push that touches `portable/`.

## Deploy

- **Database:** any Postgres with pgvector (Neon and Supabase both support it). Set `DATABASE_URL`.
- **API:** deploy the Docker image (Render, Railway, Fly.io). Set `GROQ_API_KEY`, `DATABASE_URL`,
  `API_KEY` and `CORS_ORIGINS`. The embedding model is baked into the image, so cold starts don't download it.
- **Front end:** in `vercel-movie-rag`, set `RAG_API_URL` to the API's URL and `RAG_API_KEY` to
  the same value as the API's `API_KEY`. Without it, the
  front end keeps calling the Databricks endpoint.

The live demo uses Vercel, Render (Docker build with root directory `portable`, redeploys on
push) and Neon (use the pooled `-pooler` connection string for the API). Free tiers change
often; check current limits before you pick a host.

Useful settings beyond the required ones (see `.env.example`):

| Setting | Default | Why |
|---|---|---|
| `LLM_MODEL` | `openai/gpt-oss-120b` | Change when Groq retires a model |
| `LLM_REASONING_EFFORT` | `low` | gpt-oss's reasoning counts toward `LLM_MAX_TOKENS`; at the default effort, answers were cut off mid-JSON. Leave empty for non-reasoning models |
| `LLM_MAX_TOKENS` | `1000` | Headroom for reasoning plus the JSON answer |
| `FREE_QUESTIONS_PER_DAY`, `GLOBAL_DAILY_LIMIT` | `10`, `500` | Free-question limits |

## Follow-up questions

Search only sees one query, so before searching, a follow-up is rewritten by the LLM into a
standalone query using the last 6 turns (skipped when there is no history):

| Conversation | Follow-up | Searched as |
|---|---|---|
| "Recommend a sci-fi movie" → Starship Troopers | "Something like that but funnier" | "funny sci-fi movies similar to Starship Troopers…" → Spaceballs |
| "A heist movie inside dreams" → Inception | "Anything similar?" | "heist movies set in dreams similar to Inception" → Now You See Me |

The chat UI also sends `seen_titles` (movies already shown), which the search skips, so
"something else?" returns new films.

## Varied picks that keep the best match

The capstone sampled all 3 picks at random from the top 10, which often dropped the film an
obvious question describes. Now the best-ranked title is always one of the 3, and the other two
are sampled from the rest. Live, "a heist movie inside dreams" went from Inception 1 time in 3
to 4 of 4.

## Known limitations

- Conversation history comes from the client (last 6 turns), as in the deployed capstone.
  The API itself is stateless.
- Each request opens a new database connection. Add a connection pool (`psycopg_pool`)
  before serving real traffic.
- The web fallback depends on DuckDuckGo, which rate-limits; on failure the catalog
  answer is kept. Web results never become movie cards, because the grounding check only
  allows catalog titles.
- Render's free plan sleeps when idle, so the first question after a pause takes 30–60 s.
- Ranking can prefer a sequel: "a farm boy joins a rebellion" usually ranks *The Empire Strikes
  Back* above *Star Wars*.
- The chunk text keeps the capstone's format (`Title: … Adult: … Languages: …`) so results are
  comparable. Embedding only the title, genres and overview is an obvious next experiment.
