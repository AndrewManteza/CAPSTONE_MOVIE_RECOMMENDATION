"""Load movie CSVs into Postgres: chunk, embed, and bulk-copy.

Replaces RAG_CATALOG_CAPSTONE.ipynb (Spark + Unity Catalog volume + Delta Sync
index). Column handling and chunking match the notebook so results stay
comparable; NaN values become empty strings instead of the text "nan".
"""

import logging
import math
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
from langchain_text_splitters import RecursiveCharacterTextSplitter

from .embeddings import Embedder, to_pgvector

log = logging.getLogger(__name__)

SPLITTER = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", " ", ""], chunk_size=1000, chunk_overlap=200, length_function=len
)


def _field(row: dict, *names: str, default="") -> object:
    for name in names:
        value = row.get(name)
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        return value
    return default


def _as_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _as_votes(value: object) -> float:
    try:
        votes = float(value)
    except (TypeError, ValueError):
        return 0.0
    return votes if votes > 0 and not math.isnan(votes) else 0.0


def row_to_records(row: dict, file_name: str) -> list[tuple]:
    """One CSV row -> one record per text chunk:
    (title, genre, genres, adult, languages, text, file_name, votes)."""
    title = str(_field(row, "title", "Title")).strip()
    if not title:
        return []
    genre = str(_field(row, "genre", "Genre"))
    genres = str(_field(row, "genres", "Genres"))
    adult = _as_bool(_field(row, "adult", "Adult", default=False))
    languages = str(_field(row, "languages", "Languages", "spoken_languages"))
    overview = str(_field(row, "overview", "description", "Description", "synopsis"))
    votes = _as_votes(_field(row, "vote_count", "votes", default=0))

    combined = (
        f"Title: {title}. Genre: {genre}. Genres: {genres}. Adult: {adult}. "
        f"Languages: {languages}. Overview: {overview}"
    )
    return [
        (title, genre, genres, adult, languages, chunk, file_name, votes)
        for chunk in SPLITTER.split_text(combined)
    ]


def iter_records(
    csv_path: Path, min_votes: int = 0, limit: int | None = None, chunksize: int = 5000
) -> Iterator[tuple]:
    rows_seen = 0
    for frame in pd.read_csv(csv_path, chunksize=chunksize, low_memory=False):
        if min_votes and "vote_count" in frame.columns:
            frame = frame[pd.to_numeric(frame["vote_count"], errors="coerce").fillna(0) >= min_votes]
        for row in frame.to_dict(orient="records"):
            if limit is not None and rows_seen >= limit:
                return
            rows_seen += 1
            yield from row_to_records(row, csv_path.name)


def load_csv(
    conn,
    embedder: Embedder,
    csv_path: Path,
    min_votes: int = 0,
    limit: int | None = None,
    batch_size: int = 512,
) -> int:
    """Embed and COPY one CSV into movie_chunks. Skips files already loaded."""
    already = conn.execute("SELECT 1 FROM ingested_files WHERE file_name = %s", (csv_path.name,)).fetchone()
    if already:
        log.info("skipping %s (already ingested)", csv_path.name)
        return 0

    total, batch = 0, []

    def flush():
        nonlocal total
        vectors = embedder.embed_documents([r[5] for r in batch])
        with conn.cursor().copy(
            "COPY movie_chunks (title, genre, genres, adult, languages, text, file_name, votes, embedding) "
            "FROM STDIN"
        ) as copy:
            for record, vec in zip(batch, vectors, strict=True):
                copy.write_row((*record, to_pgvector(vec)))
        total += len(batch)
        log.info("%s: %d chunks loaded", csv_path.name, total)
        batch.clear()

    for record in iter_records(csv_path, min_votes=min_votes, limit=limit):
        batch.append(record)
        if len(batch) >= batch_size:
            flush()
    if batch:
        flush()

    conn.execute(
        "INSERT INTO ingested_files (file_name, rows_loaded) VALUES (%s, %s)",
        (csv_path.name, total),
    )
    conn.commit()
    return total
