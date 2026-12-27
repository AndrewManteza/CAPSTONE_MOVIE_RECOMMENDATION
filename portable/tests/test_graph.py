import json

from langchain_core.language_models.fake_chat_models import FakeListChatModel

from movie_rag.graph import answer_question, build_graph
from tests.fakes import FakeRetriever, FakeWeb

DOCS = [
    {"title": "Inception", "genre": "Sci-Fi", "genres": "Sci-Fi", "text": "Dream heist.", "adult": False},
    {"title": "Gritty Film", "genre": "Crime", "genres": "Crime", "text": "Adult only.", "adult": True},
]
GOOD = json.dumps({"answer": "Watch Inception.", "movies": [{"title": "Inception"}]})
EMPTY = json.dumps({"answer": "I could not find a match.", "movies": []})
WEB_DOCS = [{"title": "Web Movie", "text": "Found online.", "genre": "", "genres": "", "adult": ""}]
WEB_GOOD = json.dumps({"answer": "From the web.", "movies": [{"title": "Web Movie"}]})


def test_helpful_answer_skips_web_fallback():
    web = FakeWeb(WEB_DOCS)
    graph = build_graph(FakeRetriever(DOCS), FakeListChatModel(responses=[GOOD]), web)
    payload = answer_question(graph, "dream heist movie")
    assert payload["source"] == "catalog"
    assert [m["title"] for m in payload["movies"]] == ["Inception"]
    assert web.calls == []


def test_unhelpful_answer_falls_back_to_web():
    web = FakeWeb(WEB_DOCS)
    llm = FakeListChatModel(responses=[EMPTY, WEB_GOOD])
    payload = answer_question(build_graph(FakeRetriever(DOCS), llm, web), "obscure film")
    assert payload["source"] == "web"
    assert [m["title"] for m in payload["movies"]] == ["Web Movie"]
    assert web.calls == ["obscure film"]


def test_web_error_keeps_catalog_answer():
    web = FakeWeb(error=RuntimeError("rate limited"))
    graph = build_graph(FakeRetriever(DOCS), FakeListChatModel(responses=[EMPTY]), web)
    payload = answer_question(graph, "obscure film")
    assert payload["source"] == "catalog"
    assert payload["answer"] == "I could not find a match."


def test_no_web_search_configured():
    graph = build_graph(FakeRetriever(DOCS), FakeListChatModel(responses=[EMPTY]), None)
    assert answer_question(graph, "obscure film")["source"] == "catalog"


def test_filters_are_passed_to_retriever():
    retriever = FakeRetriever(DOCS)
    graph = build_graph(retriever, FakeListChatModel(responses=[GOOD]), None)
    answer_question(graph, "a movie", family_friendly=True, genre="  Sci-Fi ")
    assert retriever.calls == [("a movie", True, "Sci-Fi")]


def test_blank_genre_becomes_none():
    retriever = FakeRetriever(DOCS)
    graph = build_graph(retriever, FakeListChatModel(responses=[GOOD]), None)
    answer_question(graph, "a movie", genre="   ")
    assert retriever.calls == [("a movie", False, None)]
