# Movie Recommendation RAG

A conversational movie recommender built on retrieval-augmented generation (RAG). Describe what
you want to watch, and it recommends films from a catalog of 26,000+ movies, naming only
movies it actually retrieved.

**Live demo:** https://capstonemovierecommendation.vercel.app (10 free questions per day)

## How it works

- **Hybrid search** in Postgres: pgvector similarity and full-text search, merged with
  reciprocal rank fusion, plus a popularity boost so well-known films beat obscure look-alikes
- **LangGraph pipeline:** rewrite follow-ups → retrieve → generate → grade, with a DuckDuckGo
  web fallback when the catalog can't answer
- **Follow-up questions** ("something like that but funnier") are rewritten into a standalone
  search, and movies already shown aren't suggested again
- **Varied but relevant picks:** the best match is always included; the other two are drawn
  from the top 10
- **Grounded answers:** the reply may only name movies that were retrieved
- **Free-question limits** per visitor and overall, with a counter and an out-of-questions pop-up

| Part | Runs on |
|---|---|
| Chat UI (Next.js) | Vercel |
| API (FastAPI in Docker) | Render |
| Vectors, search, usage counts, chat logs | Neon Postgres + pgvector |
| LLM | gpt-oss-120b on Groq |
| Embeddings | `BAAI/bge-small-en-v1.5`, local on CPU |

Retrieval on a fixed 38-question set: **hit rate@3 0.684** and **precision@3 0.228**, up from
0.053 and 0.018 in the Databricks capstone.

## Repository

| Path | What it is |
|---|---|
| [`portable/`](portable/README.md) | The API, ingestion, evaluation and tests (run it locally with Docker) |
| [`vercel-movie-rag/`](vercel-movie-rag/README.md) | The Next.js chat front end |
| [`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) | Requirements, architecture, request flow, retrieval, data model, deployment, decisions, evaluation, with diagrams |
| `*.ipynb` in the root | The original Databricks capstone notebooks |

## History: the Databricks capstone (v1)

The project started as a Databricks capstone, preserved at tag `v1-databricks`:

- Spark ingestion into Delta tables, indexed with Databricks Vector Search (hybrid mode)
- Llama 3.3 70B on Databricks, served as an MLflow model behind a Model Serving endpoint
- LangGraph MemorySaver for memory, Delta table chat logging, and a keep-alive job every 5 days

It was ported off Databricks because the free-tier endpoints idle out and the stack is closer
to what most teams run. [`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) compares the two
versions.
