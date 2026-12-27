"""Postgres schema and connections.

Replaces the Delta tables from the Databricks version:
  rag_docs_text               -> movie_chunks (with an embedding column + full-text column)
  rag_docs_track              -> ingested_files
  movie_conversation_history  -> conversation_log
"""

import json
from contextlib import contextmanager

import psycopg

from .quota import QUOTA_SQL

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS movie_chunks (
    id         BIGSERIAL PRIMARY KEY,
    title      TEXT NOT NULL,
    genre      TEXT,
    genres     TEXT,
    adult      BOOLEAN NOT NULL DEFAULT FALSE,
    languages  TEXT,
    text       TEXT NOT NULL,
    file_name  TEXT,
    votes      REAL NOT NULL DEFAULT 0,  -- vote_count, for the popularity boost
    embedding  vector({dim}) NOT NULL,
    -- keyword side of hybrid search; the title is weighted highest
    tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(genres, '') || ' ' || coalesce(genre, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(text, '')), 'C')
    ) STORED
);

-- tables created before the popularity boost existed
ALTER TABLE movie_chunks ADD COLUMN IF NOT EXISTS votes REAL NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS movie_chunks_embedding_hnsw
    ON movie_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS movie_chunks_tsv_gin ON movie_chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS movie_chunks_adult ON movie_chunks (adult);

CREATE TABLE IF NOT EXISTS ingested_files (
    file_name   TEXT PRIMARY KEY,
    rows_loaded INTEGER NOT NULL,
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversation_log (
    id          BIGSERIAL PRIMARY KEY,
    session_id  TEXT,
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    source      TEXT,
    movies      JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


@contextmanager
def connect(database_url: str):
    with psycopg.connect(database_url) as conn:
        yield conn


def init_schema(conn: psycopg.Connection, dim: int) -> None:
    conn.execute(SCHEMA_SQL.format(dim=int(dim)))
    conn.execute(QUOTA_SQL)
    conn.commit()


def log_conversation(conn: psycopg.Connection, session_id: str | None, question: str, payload: dict) -> None:
    conn.execute(
        "INSERT INTO conversation_log (session_id, question, answer, source, movies) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            session_id,
            question,
            payload.get("answer", ""),
            payload.get("source"),
            json.dumps(payload.get("movies", [])),
        ),
    )
    conn.commit()
