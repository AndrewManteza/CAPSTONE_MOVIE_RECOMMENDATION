"""Hybrid retrieval over Postgres: pgvector similarity + full-text search.

Replaces Databricks Vector Search's `query_type="HYBRID"`. The two ranked lists
are merged with reciprocal rank fusion (RRF) plus a popularity boost, then, as in
the capstone:
  1. keep one chunk per movie title,
  2. keep the top `candidate_pool` titles,
  3. keep the best match, and randomly sample the other `final_k - 1` picks from
     the rest of the pool, so repeated asks vary but the best match is never lost.
     (The capstone sampled all `final_k` at random, which dropped the right film
     for an obvious question about 2 times in 3.)
"""

import random
from typing import Protocol

from .embeddings import Embedder, to_pgvector

RRF_K = 60  # standard RRF damping constant

# Tuned on the 38-question golden set (scripts/evaluate.py, 26,338 movies with >= 50 votes):
#   RRF alone, title-weighted keywords, depth 30         hit rate@3 0.158, precision@3 0.053
#   + flat keyword weights + popularity boost, depth 200  hit rate@3 0.684, precision@3 0.228
SEARCH_DEPTH = 200  # chunks taken from each of the vector and keyword searches
POPULARITY_WEIGHT = 8.0  # added score = weight * ln(1 + votes) / 1000
KEYWORD_WEIGHT = 1.0
# ts_rank_cd weights for {D, C, B, A}. The title (A) counts no more than genres (B)
# or overview (C): with the default {0.1, 0.2, 0.4, 1.0}, any title containing one
# word of the question ("Inside", "Ice Princess") outranked the film it describes.
TS_WEIGHTS = "{0.1, 0.4, 0.4, 0.4}"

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
    SELECT id, 1.0 AS w, row_number() OVER (ORDER BY embedding <=> %(qvec)s::vector) AS rnk
    FROM movie_chunks
    WHERE NOT (%(family_friendly)s AND adult)
    ORDER BY embedding <=> %(qvec)s::vector
    LIMIT %(depth)s
),
kw AS (
    SELECT c.id, %(kw_weight)s::float AS w,
           row_number() OVER (ORDER BY ts_rank_cd(%(ts_weights)s::float4[], c.tsv, q.tsq) DESC) AS rnk
    FROM movie_chunks c, q
    WHERE c.tsv @@ q.tsq AND NOT (%(family_friendly)s AND c.adult)
    ORDER BY ts_rank_cd(%(ts_weights)s::float4[], c.tsv, q.tsq) DESC
    LIMIT %(depth)s
),
fused AS (
    SELECT id, sum(w / (%(rrf_k)s + rnk)) AS score
    FROM (SELECT * FROM vec UNION ALL SELECT * FROM kw) u
    GROUP BY id
)
-- well-known films beat obscure ones with similar descriptions
SELECT c.title, c.genre, c.genres, c.text, c.adult, c.languages,
       f.score + %(pop_weight)s * ln(1 + c.votes) / 1000 AS score
FROM fused f JOIN movie_chunks c ON c.id = f.id
ORDER BY score DESC
LIMIT %(n)s
"""

COLUMNS = ["title", "genre", "genres", "text", "adult", "languages", "score"]


class Retriever(Protocol):
    def search(
        self,
        question: str,
        family_friendly: bool = False,
        genre: str | None = None,
        exclude: set[str] | list[str] | None = None,
    ) -> list[dict]: ...

    def retrieve(
        self,
        question: str,
        family_friendly: bool = False,
        genre: str | None = None,
        exclude: set[str] | list[str] | None = None,
    ) -> list[dict]: ...


def build_query(question: str, genre: str | None) -> str:
    """Same genre hint the capstone used."""
    return f"{question} (prefer {genre} movies)" if genre else question


def dedupe_by_title(rows: list[dict], limit: int, exclude=None) -> list[dict]:
    """One row per title, best first; titles in `exclude` (already recommended) are skipped."""
    docs, seen = [], {t.strip().lower() for t in exclude or []}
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
        popularity_weight: float = POPULARITY_WEIGHT,
    ):
        self._conn_factory = conn_factory
        self._embedder = embedder
        self.candidate_pool = candidate_pool
        self.final_k = final_k
        self._rng = rng or random.Random()
        self.popularity_weight = popularity_weight

    def search(
        self,
        question: str,
        family_friendly: bool = False,
        genre: str | None = None,
        exclude: set[str] | list[str] | None = None,
    ) -> list[dict]:
        """Ranked, deduplicated candidates (deterministic; used by the evaluation)."""
        exclude = list(exclude or [])
        query = build_query(question, genre)
        # over-fetch chunks so that deduping by title (and skipping excluded titles)
        # still leaves a full pool
        n = (self.candidate_pool + len(exclude)) * 3
        params = {
            "q": query,
            "qvec": to_pgvector(self._embedder.embed_query(query)),
            "family_friendly": bool(family_friendly),
            "n": n,
            "depth": max(SEARCH_DEPTH, n),
            "rrf_k": RRF_K,
            "kw_weight": KEYWORD_WEIGHT,
            "ts_weights": TS_WEIGHTS,
            "pop_weight": self.popularity_weight,
        }
        with self._conn_factory() as conn:
            rows = conn.execute(HYBRID_SQL, params).fetchall()
        return dedupe_by_title(
            [dict(zip(COLUMNS, r, strict=True)) for r in rows], self.candidate_pool, exclude
        )

    def retrieve(
        self,
        question: str,
        family_friendly: bool = False,
        genre: str | None = None,
        exclude: set[str] | list[str] | None = None,
    ) -> list[dict]:
        """The best match plus a random sample of the rest of the pool, final_k in all."""
        docs = self.search(question, family_friendly, genre, exclude)
        if self.final_k < 1:
            return []
        if len(docs) <= self.final_k:
            return docs
        return [docs[0], *self._rng.sample(docs[1:], self.final_k - 1)]
