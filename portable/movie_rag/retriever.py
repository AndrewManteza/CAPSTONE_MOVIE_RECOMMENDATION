"""Hybrid retrieval over Postgres: pgvector similarity + full-text search.

Replaces Databricks Vector Search's `query_type="HYBRID"`. The two ranked lists
are merged with reciprocal rank fusion (RRF), then, as in the capstone:
  1. keep one chunk per movie title,
  2. keep the top `candidate_pool` titles,
  3. randomly sample `final_k` of them so repeated asks return varied picks.
"""

import random
from typing import Protocol

from .embeddings import Embedder, to_pgvector

RRF_K = 60  # standard RRF damping constant

HYBRID_SQL = """
WITH q AS (
    -- plainto_tsquery ANDs every word, which rarely matches a natural question;
    -- turn it into an OR query. Its lexemes are already stemmed, so re-parse
    -- them with the 'simple' config to avoid stemming twice.
    SELECT to_tsquery('simple',
        replace(plainto_tsquery('english', %(q)s)::text, ' & ', ' | ')
    ) AS tsq
),
vec AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> %(qvec)s::vector) AS rnk
    FROM movie_chunks
    WHERE NOT (%(family_friendly)s AND adult)
    ORDER BY embedding <=> %(qvec)s::vector
    LIMIT %(n)s
),
kw AS (
    SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, q.tsq) DESC) AS rnk
    FROM movie_chunks c, q
    WHERE c.tsv @@ q.tsq AND NOT (%(family_friendly)s AND c.adult)
    ORDER BY ts_rank_cd(c.tsv, q.tsq) DESC
    LIMIT %(n)s
),
fused AS (
    SELECT id, sum(1.0 / (%(rrf_k)s + rnk)) AS score
    FROM (SELECT * FROM vec UNION ALL SELECT * FROM kw) u
    GROUP BY id
)
SELECT c.title, c.genre, c.genres, c.text, c.adult, c.languages, f.score
FROM fused f JOIN movie_chunks c ON c.id = f.id
ORDER BY f.score DESC
LIMIT %(n)s
"""

COLUMNS = ["title", "genre", "genres", "text", "adult", "languages", "score"]


class Retriever(Protocol):
    def search(
        self, question: str, family_friendly: bool = False, genre: str | None = None
    ) -> list[dict]: ...

    def retrieve(
        self, question: str, family_friendly: bool = False, genre: str | None = None
    ) -> list[dict]: ...


def build_query(question: str, genre: str | None) -> str:
    """Same genre hint the capstone used."""
    return f"{question} (prefer {genre} movies)" if genre else question


def dedupe_by_title(rows: list[dict], limit: int) -> list[dict]:
    docs, seen = [], set()
    for d in rows:
        title = (d.get("title") or "").strip()
        if not title or title.lower() in seen:
            continue
        seen.add(title.lower())
        docs.append(d)
        if len(docs) >= limit:
            break
    return docs


class PgHybridRetriever:
    def __init__(
        self,
        conn_factory,
        embedder: Embedder,
        candidate_pool: int = 10,
        final_k: int = 3,
        rng: random.Random | None = None,
    ):
        self._conn_factory = conn_factory
        self._embedder = embedder
        self.candidate_pool = candidate_pool
        self.final_k = final_k
        self._rng = rng or random.Random()

    def search(self, question: str, family_friendly: bool = False, genre: str | None = None) -> list[dict]:
        """Ranked, deduplicated candidates (deterministic; used by the evaluation)."""
        query = build_query(question, genre)
        params = {
            "q": query,
            "qvec": to_pgvector(self._embedder.embed_query(query)),
            "family_friendly": bool(family_friendly),
            # over-fetch chunks so that deduping by title still leaves a full pool
            "n": self.candidate_pool * 3,
            "rrf_k": RRF_K,
        }
        with self._conn_factory() as conn:
            rows = conn.execute(HYBRID_SQL, params).fetchall()
        return dedupe_by_title([dict(zip(COLUMNS, r, strict=True)) for r in rows], self.candidate_pool)

    def retrieve(self, question: str, family_friendly: bool = False, genre: str | None = None) -> list[dict]:
        """Candidates sampled down to final_k, so repeated asks vary."""
        docs = self.search(question, family_friendly, genre)
        if len(docs) > self.final_k:
            docs = self._rng.sample(docs, self.final_k)
        return docs
