"""Runs the real SQL against Postgres + pgvector.

Skipped unless TEST_DATABASE_URL points at a database with the `vector`
extension available (CI provides one; locally: `docker compose up db`).
The tables in that database are dropped and recreated.
"""

import os

import pandas as pd
import pytest

from movie_rag.db import connect, init_schema, log_conversation
from movie_rag.ingest import load_csv
from movie_rag.quota import PgQuotaStore, Quota
from movie_rag.retriever import PgHybridRetriever
from tests.fakes import HashEmbedder

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL not set")

MOVIES = pd.DataFrame(
    {
        "title": ["Inception", "Toy Story", "Jurassic Park", "Late Night Thriller", "Inception"],
        "genres": ["Science Fiction", "Animation", "Adventure", "Thriller", "Science Fiction"],
        "adult": [False, False, False, True, False],
        "overview": [
            "A thief steals secrets by entering dreams in a heist.",
            "Toys come to life when their owner leaves the room.",
            "Dinosaurs are cloned for a theme park that goes wrong.",
            "A heist in a city of dreams for adults only.",
            "Duplicate row to check one-result-per-title.",
        ],
        "vote_count": [30000, 18000, 15000, 3, 30000],
    }
)


@pytest.fixture()
def conn(tmp_path):
    with connect(DB_URL) as c:
        c.execute("DROP TABLE IF EXISTS movie_chunks, ingested_files, conversation_log, usage_quota")
        c.commit()
        init_schema(c, 384)
        csv = tmp_path / "movies.csv"
        MOVIES.to_csv(csv, index=False)
        assert load_csv(c, HashEmbedder(), csv) == 5
        assert load_csv(c, HashEmbedder(), csv) == 0  # same file again is skipped
        yield c


def make_retriever():
    return PgHybridRetriever(lambda: connect(DB_URL), HashEmbedder(), candidate_pool=10, final_k=3)


def test_keyword_side_finds_the_right_movie(conn):
    titles = [d["title"] for d in make_retriever().search("movie about dreams and a heist")]
    assert titles[0] in {"Inception", "Late Night Thriller"}
    assert titles.count("Inception") == 1  # deduplicated by title
    assert "Inception" in titles[:2]


def test_family_friendly_excludes_adult_titles(conn):
    titles = [d["title"] for d in make_retriever().search("heist in dreams", family_friendly=True)]
    assert "Late Night Thriller" not in titles
    assert "Inception" in titles


def test_retrieve_samples_final_k(conn):
    assert len(make_retriever().retrieve("movie")) <= 3


def test_conversation_log(conn):
    log_conversation(conn, "s1", "q", {"answer": "a", "source": "catalog", "movies": [{"title": "Up"}]})
    row = conn.execute("SELECT session_id, answer, movies FROM conversation_log").fetchone()
    assert row[0] == "s1" and row[1] == "a" and row[2] == [{"title": "Up"}]


def test_pg_quota_stops_at_limit_and_refunds(conn):
    quota = Quota(PgQuotaStore(lambda: connect(DB_URL)), per_client=2, global_limit=3)
    assert [quota.consume("a").allowed for _ in range(3)] == [True, True, False]
    assert quota.check("a").used == 2
    assert quota.consume("b").allowed  # global: 3 of 3
    decision = quota.consume("c")
    assert (decision.allowed, decision.reason) == (False, "service_busy")
    assert quota.check("c").used == 0
    assert quota.refund("a").used == 1


def test_votes_are_stored_and_boost_well_known_titles(conn):
    votes = dict(conn.execute("SELECT title, max(votes) FROM movie_chunks GROUP BY title").fetchall())
    assert votes["Inception"] == 30000 and votes["Late Night Thriller"] == 3
    # both overviews mention a heist and dreams; the far better-known film should rank first
    titles = [d["title"] for d in make_retriever().search("a heist in dreams")]
    assert titles.index("Inception") < titles.index("Late Night Thriller")


def test_excluded_titles_are_left_out_of_search(conn):
    titles = [d["title"] for d in make_retriever().search("a heist in dreams", exclude=["inception"])]
    assert "Inception" not in titles and titles
