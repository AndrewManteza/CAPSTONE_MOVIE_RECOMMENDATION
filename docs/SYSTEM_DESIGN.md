# Movie RAG — System Design

A conversational movie recommender built on retrieval-augmented generation (RAG). A user
describes what they want to watch; the system retrieves matching movies from a catalog of
about 1.06 million titles and has an LLM recommend from them, answering only with movies it
actually retrieved.

The system exists in two versions that share one pipeline design:

| | v1 — Databricks (capstone, tag `v1-databricks`) | v2 — Portable (`portable/`) |
|---|---|---|
| Ingestion | Spark notebook → Delta table | Python script → Postgres `COPY` |
| Vector + keyword search | Databricks Vector Search (hybrid mode) | pgvector + Postgres full-text search, fused with RRF |
| Embeddings | `databricks-gte-large-en` (hosted endpoint) | `BAAI/bge-small-en-v1.5` (local ONNX via fastembed) |
| LLM | Llama 3.3 70B on Databricks | gpt-oss-120b on Groq (`LLM_MODEL`) |
| Serving | MLflow pyfunc on Databricks Model Serving | FastAPI in Docker |
| Orchestration | Plain Python class (`MovieRAGModel` v5) | LangGraph state graph |
| Chat logging | Delta table | Postgres table |
| Front end | Next.js on Vercel | Same app; `RAG_API_URL` switches backends |
| Tests and CI | Evaluation notebook | pytest (unit + pgvector integration), ruff, Docker build in GitHub Actions |

The rest of this document describes **v2**, which is live at
https://capstonemovierecommendation.vercel.app (Vercel → Render → Neon → Groq, section 9).
Section 11 explains why it moved off Databricks.

---

## 1. Requirements

**Functional**

- Answer free-text movie requests ("something like Interstellar but more hopeful") with 1–3
  recommendations, each with a one-sentence reason.
- Filters: family-friendly (exclude adult titles) and a preferred genre.
- Follow-up questions use the last 6 turns of conversation ("like that but funnier" works),
  and movies already recommended in the chat aren't suggested again.
- Repeated identical requests return varied picks, but always include the best match.
- When the catalog can't answer, fall back to a web search and say so (`source: "web"`).

**Non-functional**

- **Grounded answers:** the reply may only name movies present in the retrieved context.
- **Portable:** runs anywhere Docker runs; no vendor platform required.
- **Low cost:** free-tier friendly; embeddings run locally, no paid embedding API.
- **Measurable:** retrieval quality tracked with a fixed 38-question golden set.
- **Fails soft:** a failed web search or failed chat log never breaks a reply.

**Out of scope:** user accounts, personalised history across sessions, streaming responses.

---

## 2. Architecture

```mermaid
flowchart LR
    subgraph Client
        U([User]) --> UI["Next.js chat UI<br/>(Vercel)"]
    end

    UI -->|"POST /api/chat"| RT["Next.js API route<br/>route.js"]
    RT -->|"POST /chat<br/>(RAG_API_URL set)"| API
    RT -.->|"legacy path<br/>(RAG_API_URL unset)"| DBX["Databricks<br/>Model Serving (v1)"]

    subgraph Backend ["API service (Docker)"]
        API["FastAPI<br/>validation, CORS"] --> G{{"LangGraph<br/>pipeline"}}
        G --> R["Hybrid retriever"]
        G --> GEN["Prompt + JSON parser<br/>+ grounding guard"]
        R --> EMB["fastembed<br/>bge-small-en-v1.5"]
    end

    R -->|"SQL: vector + full-text"| PG[("Postgres<br/>+ pgvector")]
    API -->|"conversation_log"| PG
    GEN -->|"chat completion"| LLM["Groq<br/>gpt-oss-120b"]
    G -->|"fallback"| DDG["DuckDuckGo<br/>web search"]

    subgraph Offline ["Offline ingestion"]
        CSV[/"Movie CSV<br/>~1.06M rows"/] --> ING["scripts/ingest.py<br/>chunk + embed"]
    end
    ING -->|"COPY"| PG
```

| Component | Responsibility | Code |
|---|---|---|
| Next.js UI | Chat, filter chips, movie cards, quota meter; sends last 6 turns and shown titles | `vercel-movie-rag/app/page.jsx` |
| API route | Keeps secrets server-side; picks the backend; normalises the reply | `vercel-movie-rag/app/api/chat/route.js` |
| FastAPI | Request validation, CORS, error mapping, conversation logging | `portable/movie_rag/api.py` |
| LangGraph pipeline | rewrite follow-up → retrieve → generate → grade → optional web fallback | `portable/movie_rag/graph.py` |
| Hybrid retriever | Vector + keyword search, RRF fusion, popularity boost, dedupe, skip shown titles, pick best + 2 | `portable/movie_rag/retriever.py` |
| Quota | Free questions per visitor and per day, atomic counts in Postgres | `portable/movie_rag/quota.py` |
| Generation | Prompt, JSON parsing, grounding guard, helpfulness check | `portable/movie_rag/generation.py` |
| Embedder | Local ONNX embeddings, query vs passage encoding | `portable/movie_rag/embeddings.py` |
| Ingestion | CSV → chunks → embeddings → `COPY`, idempotent per file | `portable/movie_rag/ingest.py` |
| Evaluation | 38-question golden set, precision@k, hit rate@k | `portable/movie_rag/evaluation.py` |

---

## 3. Request flow

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as Next.js UI
    participant RT as API route
    participant API as FastAPI
    participant G as LangGraph
    participant E as Embedder
    participant PG as Postgres
    participant LLM as Groq (gpt-oss-120b)
    participant W as DuckDuckGo

    User->>UI: "A heist movie inside dreams"
    UI->>RT: question, last 6 turns, shown titles, filters
    RT->>API: POST /chat
    API->>API: check API key, validate (length, roles, filters)
    API->>PG: count 1 free question (429 if none left)
    API->>G: invoke(question, history, filters)
    opt history present
        G->>LLM: rewrite follow-up as a standalone query
        LLM-->>G: "funny sci-fi like Stargate"
    end
    G->>E: embed query
    E-->>G: 384-d vector
    G->>PG: hybrid SQL (vector + full-text, RRF)
    PG-->>G: ranked chunks
    G->>G: dedupe by title, skip already-shown → top 10 → best + 2 random
    G->>LLM: prompt (context + history + question)
    LLM-->>G: JSON {answer, movies}
    G->>G: parse + drop movies not in context
    alt answer unhelpful (no movies / "couldn't find")
        G->>W: search (rewritten) question
        W-->>G: 3 web results
        G->>LLM: prompt with web context
        LLM-->>G: JSON {answer, movies}
    end
    G-->>API: {answer, movies, source}
    API->>PG: INSERT conversation_log (best effort)
    API-->>RT: 200 {answer, movies, source, usage}
    RT-->>UI: normalised reply
    UI-->>User: answer + movie cards + questions left
```

---

## 4. Pipeline (LangGraph)

```mermaid
stateDiagram-v2
    [*] --> rewrite
    rewrite --> retrieve: standalone search query
    retrieve --> generate: docs (≤ 3), already-shown titles excluded
    generate --> grade
    state grade <<choice>>
    grade --> [*]: helpful
    grade --> web_fallback: unhelpful and web search enabled
    web_fallback --> [*]: web answer, or keep catalog answer on error
```

**State** (`RAGState`): `question`, `history`, `family_friendly`, `genre`, `exclude_titles`,
`search_query`, `docs`, `payload`.

**Follow-up rewrite** (`rewrite`): search sees only one query, so a follow-up such as "Something
like that but funnier" used to match the word "funnier" and nothing else. When there is history,
the LLM first rewrites the message into a standalone query ("funny sci-fi movies similar to
Starship Troopers") from the last 6 turns. With no history the step is skipped and makes no LLM
call. If the rewrite fails, the original message is searched. The answer prompt still gets the
user's own words and the history, so replies read naturally.

**Already-shown titles**: the UI sends `seen_titles`, every movie shown so far in the chat
(up to 100). The retriever skips them while deduplicating and over-fetches to keep the pool full,
so "something else?" returns new films.

**Grading rule** (`is_unhelpful`): the answer is unhelpful when nothing was retrieved, the
model returned no movies, or the answer contains a "could not find"-style phrase.

**Grounding guard** (`parse_answer`): the model must return JSON. Any movie it names that is
not among the retrieved titles is removed. If the JSON can't be parsed, the raw text is used as
the answer and the retrieved titles become the movie list.

**Conversation memory** is client-side: the UI sends the last 6 turns with each request.
The API keeps no session state, so any number of instances can serve traffic.

---

## 5. Retrieval design

```mermaid
flowchart TB
    Q["Question + optional genre hint<br/>'… (prefer Horror movies)'"] --> EMB["Embed query<br/>(bge-small, query mode)"]
    Q --> TS["plainto_tsquery → OR query"]
    EMB --> V["Vector search<br/>cosine distance, HNSW index<br/>top 200"]
    TS --> K["Full-text search<br/>ts_rank_cd, flat weights, GIN index<br/>top 200"]
    F{{"family_friendly?<br/>WHERE NOT adult"}} -.-> V
    F -.-> K
    V --> RRF["Reciprocal rank fusion<br/>score = Σ 1 / (60 + rank)"]
    K --> RRF
    RRF --> POP["+ popularity boost<br/>8 × ln(1 + votes) / 1000"]
    POP --> D["Dedupe: one chunk per title<br/>keep top 10 titles"]
    D --> S["Best match + 2 random<br/>from the rest of the top 10"]
    D --> EV["Evaluation uses the top 3<br/>(deterministic)"]
    S --> LLM["To the prompt"]
```

**Why hybrid.** Vector search matches meaning ("a cop trapped in a skyscraper"); keyword
search matches exact names and rare words ("DeLorean", "Tarantino"). Either alone misses
cases the other catches.

**Why RRF.** Cosine distances and `ts_rank_cd` scores are on different scales. RRF uses only
each result's rank, so no score normalisation or weight tuning is needed. k = 60 is the
standard constant.

**Keyword query.** `plainto_tsquery` joins every word with AND, which almost never matches a
natural-language question. The query rewrites it to OR and re-parses the already-stemmed
words with the `simple` config so they aren't stemmed twice. Title words are stored as weight A,
genres B and overview text C, but ranking weighs all three equally (`{0.1, 0.4, 0.4, 0.4}`):
with a heavier title weight, any title sharing one word with the question won.

**Popularity boost.** After fusion, each result gets `8 × ln(1 + vote_count) / 1000` added, so a
well-known film beats obscure ones with similar descriptions. This was the largest single gain
in evaluation (section 12). `POPULARITY_WEIGHT=0` turns it off.

**Why sample, and why keep the best match.** The capstone's product decision: asking
"recommend an action movie" twice should not return the same three films, so picks are drawn
from the top 10. v1 sampled all three at random, which dropped the film an obvious question
describes about 2 times in 3 (live, "a heist inside dreams" returned Inception 1 time in 3, and
the model then fell back to the web with no movie cards). The best-ranked title is now always
kept and only the other two are sampled: the same question returned Inception 4 of 4 times.
Evaluation skips the sampling and scores the ranked top 3.

---

## 6. Data model

```mermaid
erDiagram
    movie_chunks {
        bigserial id PK
        text title
        text genre
        text genres
        boolean adult
        text languages
        text text "chunk, ≤1000 chars"
        text file_name
        real votes "vote_count, popularity boost"
        vector embedding "384-d, HNSW cosine"
        tsvector tsv "generated: title A, genres B, text C; GIN"
    }
    ingested_files {
        text file_name PK
        int rows_loaded
        timestamptz loaded_at
    }
    conversation_log {
        bigserial id PK
        text session_id
        text question
        text answer
        text source "catalog | web"
        jsonb movies
        timestamptz created_at
    }
    usage_quota {
        text client_id PK "hashed visitor id, or __global__"
        date day PK "UTC"
        int used
    }
    ingested_files ||--o{ movie_chunks : "file_name"
```

Indexes: HNSW on `embedding` (`vector_cosine_ops`), GIN on `tsv`, B-tree on `adult`.
`tsv` is a generated column, so keyword search needs no separate indexing step.

---

## 7. Ingestion

```mermaid
flowchart LR
    A[/"movies.csv"/] --> B{"file in<br/>ingested_files?"}
    B -->|yes| X["skip"]
    B -->|no| C["read in 5,000-row chunks<br/>(pandas)"]
    C --> D["optional filter<br/>vote_count ≥ --min-votes"]
    D --> E["build text<br/>'Title: … Genres: … Overview: …'"]
    E --> F["split: 1000 chars,<br/>200 overlap"]
    F --> G["embed in batches of 512<br/>(passage mode)"]
    G --> H["COPY into movie_chunks"]
    H --> I["record file in ingested_files,<br/>commit once"]
```

- **Idempotent per file:** a file is recorded only after its rows commit, in the same
  transaction. A failed run leaves nothing half-loaded, and re-running skips finished files.
- **Same text format as v1**, so retrieval scores stay comparable across versions.
- **`--min-votes`** drops obscure titles. It is the main lever on index size, and probably
  on retrieval quality.

---

## 8. Capacity estimates

Rough figures for the full catalog. Measure before relying on them.

| Item | Estimate |
|---|---|
| Rows | ~1.06M movies, ~1 chunk each (most overviews fit in 1,000 chars) |
| Vector storage | 1.06M × 384 × 4 bytes ≈ **1.6 GB**, plus an HNSW index of comparable size |
| Text + full-text index | under 1 GB |
| With `--min-votes 50` | a small fraction of the rows, so it fits free-tier Postgres plans |
| Embedding at ingest | CPU-bound. Run a sample with `--limit` and time it before loading everything |
| Per request | 1 query embedding (local), 1 SQL query, 1 LLM call; +1 LLM call to rewrite a follow-up; +1 LLM call and 1 web search on fallback |
| LLM tokens | gpt-oss reasons before answering; at `reasoning_effort=low` replies used ≤ 174 of the 1,000-token limit |

The LLM call dominates request latency. Retrieval is one indexed SQL query.

---

## 9. Deployment

```mermaid
flowchart LR
    subgraph Vercel
        FE["Next.js app<br/>+ API routes"]
    end
    subgraph Render ["Render (any container host)"]
        API["movie-rag-api<br/>Docker image<br/>(model baked in)"]
    end
    subgraph Neon ["Neon (any Postgres + pgvector)"]
        DB[("pgvector<br/>26,338 movies")]
    end
    FE -->|"HTTPS, RAG_API_URL"| API
    API -->|"DATABASE_URL"| DB
    API -->|"GROQ_API_KEY"| GROQ["Groq API"]
    API --> DDG["DuckDuckGo"]
    GH["GitHub Actions"] -->|"lint, tests vs pgvector,<br/>docker build"| API
```

**Live deployment**

| Piece | Where | Notes |
|---|---|---|
| Front end | Vercel, `capstonemovierecommendation.vercel.app` | `RAG_API_URL`, `RAG_API_KEY` |
| API | Render web service, Docker build from `portable/` | Redeploys on push; `GROQ_API_KEY`, `DATABASE_URL` (Neon pooled), `API_KEY`, `CORS_ORIGINS` |
| Database | Neon Postgres 18 + pgvector | 28,095 chunks for 26,338 titles (`--min-votes 50`), plus `usage_quota` and `conversation_log` |
| LLM | Groq, `openai/gpt-oss-120b` | `LLM_MODEL`, `LLM_REASONING_EFFORT=low` |

- **Local:** `docker compose up` starts Postgres + pgvector (port 5433) and the API (port 8000).
- **Configuration:** environment variables only (`movie_rag/config.py`); secrets never reach the browser.
- **Cold starts:** the embedding model is downloaded at image build time, not at first request.
  Render's free plan still sleeps after about 15 minutes idle, so the first request after a
  pause takes 30–60 seconds.

---

## 10. Reliability, security and operations

| Concern | Design |
|---|---|
| LLM or retrieval failure | API returns 502 with a generic message and refunds the question; details go to server logs |
| Model retired by the provider | The model is a setting (`LLM_MODEL`); Groq retiring Llama 3.3 70B was fixed by changing it, no code change |
| Answer cut off mid-JSON | `reasoning_effort=low` and a 1,000-token limit; an unparsable reply falls back to the retrieved titles |
| Failed follow-up rewrite | The original message is searched instead |
| Web search failure or rate limit | Caught in `web_fallback`; the catalog answer is returned |
| Chat logging failure | Caught and logged; the reply is still returned |
| Hallucinated titles | Grounding guard removes movies not in the retrieved context |
| Cost control | Free-question quota: 10 per visitor per UTC day plus a 500/day cap across everyone (both configurable), counted atomically in Postgres; 429 with `Retry-After` when exceeded; failed answers refunded |
| API access | When `API_KEY` is set, only callers with the `X-API-Key` header (the Next.js route) can use `/chat` and `/usage`; visitors are identified by a keyed hash of their IP |
| Prompt injection via history | Roles limited to `user`/`assistant`; lengths capped (question 1,000, turn 4,000, 50 turns max, 6 used) |
| Secrets | Groq key and DB URL live only on the API server; the Next.js route holds `RAG_API_URL` and `RAG_API_KEY` server-side |
| CORS | Only origins listed in `CORS_ORIGINS` can call the API from a browser |
| Container | Runs as a non-root user |
| Quality regressions | Golden-set evaluation via `scripts/evaluate.py` (optional MLflow logging) |
| Code regressions | CI: ruff, unit tests, pgvector integration tests, Docker build |

---

## 11. Key decisions

| Decision | Chosen | Alternatives | Why |
|---|---|---|---|
| Vector store | Postgres + pgvector | Pinecone, Qdrant, Chroma | One database for vectors, keyword search, filters and logs; runs locally and on every major host |
| Hybrid fusion | RRF | Weighted score sum | No score normalisation or tuning; robust default |
| Embeddings | bge-small-en-v1.5, local ONNX | Hosted embedding APIs, gte-large | No key, no per-call cost, small (384-d) vectors; trade-off: likely below gte-large on quality |
| LLM | gpt-oss-120b on Groq | Claude, Gemini, Qwen on Groq | The port first kept v1's Llama 3.3 70B; Groq retired it, so the model is now a setting (`LLM_MODEL`). gpt-oss-120b is Groq's largest model and returned well-formed JSON answers in testing |
| Orchestration | LangGraph | Plain functions | Explicit, testable graph with a conditional fallback edge |
| Memory | Client sends last 6 turns | Server checkpointer | Stateless API that scales horizontally; matches the deployed v1 |
| Follow-ups | LLM rewrites the follow-up into a standalone query | Embed the whole history; search the raw message | Search sees one query; the raw message ("funnier?") matched unrelated titles, and embedding the history drowns the new request. Skipped when there is no history, so first questions cost no extra call |
| Picks | Best match + 2 random from the top 10 | All 3 random (v1); always the top 3 | Keeps variety without losing the right film for obvious questions |
| Moving off Databricks | Docker + managed Postgres | Stay on Databricks Free Edition | Free Edition endpoints idle out and need keep-alive jobs, and the stack is closer to what most teams run |

---

## 12. Evaluation and current status

The golden set is 38 natural-language questions, each with a known correct movie (for example,
"A teenager travels through time in a DeLorean" → *Back to the Future*). Metrics, computed on the
ranked top 3 after deduplication:

- **precision@3**: expected titles in the top 3 ÷ 3, averaged over questions
- **hit rate@3**: share of questions with at least one expected title in the top 3

| Version | Corpus | precision@3 | hit rate@3 |
|---|---|---|---|
| v1 — Databricks Vector Search, gte-large | ~1.06M movies | 0.018 | 0.053 |
| v2 — pgvector + full-text RRF, bge-small (first port) | 26,338 movies, ≥ 50 votes | 0.053 | 0.158 |
| v2 — + flat title weight, popularity boost, depth 200 (current) | 26,338 movies, ≥ 50 votes | **0.228** | **0.684** |

v1 found the expected movie for 2 of 38 questions; v2 finds it for 26. The diagnosis held: well-known
films were losing to obscure titles with similar descriptions, and keyword search let any title
sharing one word with the question ("Inside", "Ice Princess") outrank the film it describes.
Three changes fixed most of it:

1. **Popularity boost.** Each result's fused score gets `8 × ln(1 + vote_count) / 1000`. This took
   hit rate@3 from 0.158 to 0.632 on its own.
2. **Flat keyword weights.** Title words count no more than genre and overview words
   (`ts_rank_cd` weights `{0.1, 0.4, 0.4, 0.4}`).
3. **Deeper candidate lists.** 200 chunks from each search instead of 30, so the right film
   is in the pool before fusion.

The weights were tuned on the same 38 questions they are scored on, so the 0.684 is optimistic.
The popularity boost also has a cost visible in the results: unrelated blockbusters sometimes
fill the third slot. Next experiments:

1. A held-out set of new questions to check the tuned weights generalise.
2. A cross-encoder reranker on the top candidates, to push unrelated blockbusters down.
3. Embed only title, genres and overview (drop `Adult:` / `Languages:` noise from the chunk text).
4. A larger embedding model (bge-base) vs bge-small.

---

## 13. Future work

- Connection pooling (`psycopg_pool`) before real traffic.
- Streaming responses for faster perceived latency.
- Cache embeddings and answers for frequent questions.
- Answer-quality evaluation (LLM-as-judge for faithfulness) on top of retrieval metrics.
- Tracing (OpenTelemetry or MLflow tracing) for per-step latency.
