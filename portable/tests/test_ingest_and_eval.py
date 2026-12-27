import math
import random

import pandas as pd

from movie_rag.evaluation import evaluate
from movie_rag.ingest import iter_records, row_to_records
from movie_rag.retriever import PgHybridRetriever, build_query, dedupe_by_title
from tests.fakes import FakeConn, HashEmbedder, fake_conn_factory


def test_row_to_records_matches_notebook_text_and_cleans_nan():
    row = {
        "title": "Up",
        "genres": "Animation",
        "adult": "False",
        "overview": math.nan,
        "spoken_languages": "English",
    }
    records = row_to_records(row, "movies.csv")
    assert len(records) == 1
    title, genre, genres, adult, languages, text, file_name, votes = records[0]
    assert votes == 0.0  # no vote_count column
    assert (title, genres, adult, languages, file_name) == ("Up", "Animation", False, "English", "movies.csv")
    # the text splitter strips the trailing space after "Overview:"
    assert text == "Title: Up. Genre: . Genres: Animation. Adult: False. Languages: English. Overview:"
    assert "nan" not in text


def test_row_without_title_is_skipped():
    assert row_to_records({"title": math.nan, "overview": "x"}, "f.csv") == []


def test_long_overview_is_chunked_with_overlap():
    records = row_to_records({"title": "Long", "overview": "word " * 600}, "f.csv")
    assert len(records) > 1
    assert all(len(r[5]) <= 1000 for r in records)


def test_iter_records_applies_min_votes_and_limit(tmp_path):
    csv = tmp_path / "movies.csv"
    pd.DataFrame({"title": ["A", "B", "C"], "vote_count": [5, 500, 900], "overview": ["a", "b", "c"]}).to_csv(
        csv, index=False
    )
    assert [r[0] for r in iter_records(csv, min_votes=100)] == ["B", "C"]
    assert [r[0] for r in iter_records(csv, min_votes=100, limit=1)] == ["B"]


def test_evaluate_metrics():
    golden = [("q1", ["A"], "x"), ("q2", ["B", "B2"], "x"), ("q3", ["C"], "x")]
    answers = {"q1": ["A", "Z", "Y"], "q2": ["Z", "b2", "Y"], "q3": ["Z", "Y", "X", "C"]}
    result = evaluate(lambda q: answers[q], k=3, golden_set=golden)
    assert result["hit_rate_at_k"] == 2 / 3  # q3's match is outside the top 3
    assert math.isclose(result["precision_at_k"], (1 / 3 + 1 / 3 + 0) / 3)


def test_dedupe_and_query_helpers():
    rows = [{"title": "A"}, {"title": "a "}, {"title": ""}, {"title": "B"}, {"title": "C"}]
    assert [d["title"] for d in dedupe_by_title(rows, 2)] == ["A", "B"]
    assert build_query("q", "Horror") == "q (prefer Horror movies)"
    assert build_query("q", None) == "q"


def test_pg_retriever_dedupes_then_samples():
    rows = [(t, "g", "g", "text", False, "en", 1.0) for t in ["A", "A", "B", "C", "D", "E"]]
    conn = FakeConn(rows)
    retriever = PgHybridRetriever(
        fake_conn_factory(conn), HashEmbedder(), candidate_pool=4, final_k=2, rng=random.Random(0)
    )
    assert [d["title"] for d in retriever.search("q")] == ["A", "B", "C", "D"]
    sampled = retriever.retrieve("q", family_friendly=True, genre="Drama")
    assert len(sampled) == 2 and {d["title"] for d in sampled} <= {"A", "B", "C", "D"}

    sql, params = conn.queries[-1]
    assert params["family_friendly"] is True
    assert params["q"] == "q (prefer Drama movies)"
    assert params["n"] == 12


def test_vote_count_is_kept_for_the_popularity_boost():
    rec = row_to_records({"title": "Up", "overview": "Balloons.", "vote_count": "1234"}, "f.csv")[0]
    assert rec[7] == 1234.0
    assert row_to_records({"title": "Up", "vote_count": "n/a"}, "f.csv")[0][7] == 0.0


def test_retrieve_always_keeps_the_best_match_and_still_varies():
    rows = [(t, "", "", "text", False, "", 1.0) for t in "ABCDEFGHIJ"]
    retriever = PgHybridRetriever(
        fake_conn_factory(FakeConn(rows)), HashEmbedder(), candidate_pool=10, final_k=3, rng=random.Random(1)
    )
    picks = [[d["title"] for d in retriever.retrieve("q")] for _ in range(20)]
    assert all(p[0] == "A" and len(p) == 3 and len(set(p)) == 3 for p in picks)
    assert len({tuple(p[1:]) for p in picks}) > 1  # the other two picks vary
