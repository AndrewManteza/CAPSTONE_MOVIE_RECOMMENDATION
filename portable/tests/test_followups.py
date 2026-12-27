import json

import pytest
from fastapi.testclient import TestClient

from movie_rag.api import create_app
from movie_rag.config import Settings
from movie_rag.generation import clean_rewrite
from movie_rag.graph import answer_question, build_graph
from movie_rag.retriever import dedupe_by_title
from tests.fakes import FakeRetriever, FakeWeb, RecordingLLM

DOCS = [
    {"title": "Inception", "genre": "Sci-Fi", "genres": "Sci-Fi", "text": "Dream heist.", "adult": False},
    {"title": "Galaxy Quest", "genre": "Comedy", "genres": "Comedy", "text": "Funny space.", "adult": False},
]
ANSWER = json.dumps({"answer": "Try Galaxy Quest.", "movies": [{"title": "Galaxy Quest"}]})
EMPTY = json.dumps({"answer": "I could not find a match.", "movies": []})
HISTORY = [
    {"role": "user", "content": "Recommend a sci-fi movie"},
    {"role": "assistant", "content": "Try Interstellar."},
]


def test_first_question_is_searched_as_is_without_a_rewrite_call():
    retriever, llm = FakeRetriever(DOCS), RecordingLLM([ANSWER])
    answer_question(build_graph(retriever, llm), "A funny space movie")
    assert retriever.calls[0][0] == "A funny space movie"
    assert len(llm.prompts) == 1  # only the answer


def test_follow_up_is_rewritten_for_search_but_answered_in_context():
    retriever = FakeRetriever(DOCS)
    llm = RecordingLLM(["A funny sci-fi movie similar to Interstellar", ANSWER])
    payload = answer_question(build_graph(retriever, llm), "Something like that but funnier", HISTORY)
    assert retriever.calls[0][0] == "A funny sci-fi movie similar to Interstellar"
    rewrite_prompt, answer_prompt = llm.prompts
    assert "Try Interstellar." in rewrite_prompt and "Something like that but funnier" in rewrite_prompt
    # the answer still sees the user's own words and the conversation
    assert "Question: Something like that but funnier" in answer_prompt
    assert "Try Interstellar." in answer_prompt
    assert [m["title"] for m in payload["movies"]] == ["Galaxy Quest"]


def test_failed_rewrite_falls_back_to_the_original_question():
    retriever = FakeRetriever(DOCS)
    llm = RecordingLLM([ANSWER], error_on=0)
    payload = answer_question(build_graph(retriever, llm), "funnier?", HISTORY)
    assert retriever.calls[0][0] == "funnier?"
    assert payload["answer"] == "Try Galaxy Quest."


def test_web_fallback_searches_with_the_rewritten_query():
    web = FakeWeb([{"title": "Web Movie", "text": "x", "genre": "", "genres": "", "adult": ""}])
    llm = RecordingLLM(["funny sci-fi like Interstellar", EMPTY, EMPTY])
    answer_question(build_graph(FakeRetriever(DOCS), llm, web), "funnier?", HISTORY)
    assert web.calls == ["funny sci-fi like Interstellar"]


def test_already_recommended_titles_are_excluded():
    retriever = FakeRetriever(DOCS)
    llm = RecordingLLM(["something else", ANSWER])
    answer_question(
        build_graph(retriever, llm), "Something else?", HISTORY, exclude_titles=[" Inception ", ""]
    )
    assert retriever.excluded == [["Inception"]]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("A funny sci-fi movie", "A funny sci-fi movie"),
        ('"A funny sci-fi movie"\n', "A funny sci-fi movie"),
        ("\n\nStandalone query: classic horror before 1990\nextra", "classic horror before 1990"),
        ("", "original"),
        ('{"answer": "oops"}', "original"),
        ("x" * 500, "x" * 300),
    ],
)
def test_clean_rewrite(raw, expected):
    assert clean_rewrite(raw, "original") == expected


def test_dedupe_skips_excluded_titles_case_insensitively():
    rows = [{"title": "Inception"}, {"title": "Inception"}, {"title": "Up"}, {"title": "Heat"}]
    assert [d["title"] for d in dedupe_by_title(rows, 5, exclude=["inception"])] == ["Up", "Heat"]


def test_api_passes_seen_titles_and_validates_them():
    retriever = FakeRetriever(DOCS)
    graph = build_graph(retriever, RecordingLLM([ANSWER]))
    client = TestClient(create_app(graph=graph, settings=Settings(_env_file=None)))
    res = client.post("/chat", json={"question": "space movies", "seen_titles": ["Inception"]})
    assert res.status_code == 200
    assert retriever.excluded == [["Inception"]]
    assert client.post("/chat", json={"question": "x", "seen_titles": ["t"] * 101}).status_code == 422
    assert client.post("/chat", json={"question": "x", "seen_titles": ["t" * 201]}).status_code == 422
