import json

from movie_rag.generation import build_prompt, history_text, is_unhelpful, parse_answer

DOCS = [
    {"title": "Inception", "genre": "Sci-Fi", "genres": "Action, Sci-Fi", "text": "Dream heist."},
    {"title": "Heat", "genre": "Crime", "genres": "Crime", "text": "LA heist."},
]


def test_parse_answer_keeps_only_retrieved_movies():
    raw = json.dumps(
        {
            "answer": "Try these heist films.",
            "movies": [
                {"title": "Inception", "genre": "Sci-Fi", "why": "Dream heist"},
                {"title": "Ocean's Eleven", "genre": "Crime", "why": "Not in context"},
            ],
        }
    )
    payload = parse_answer(raw, DOCS, "catalog")
    assert [m["title"] for m in payload["movies"]] == ["Inception"]
    assert payload["source"] == "catalog"


def test_parse_answer_handles_markdown_fences_and_case():
    raw = '```json\n{"answer": "Sure.", "movies": [{"title": "heat"}]}\n```'
    payload = parse_answer(raw, DOCS, "catalog")
    assert payload["answer"] == "Sure."
    assert [m["title"] for m in payload["movies"]] == ["heat"]


def test_parse_answer_falls_back_to_retrieved_titles_on_bad_json():
    payload = parse_answer("Here are some movies you might like.", DOCS, "web")
    assert payload["answer"] == "Here are some movies you might like."
    assert [m["title"] for m in payload["movies"]] == ["Inception", "Heat"]
    assert payload["source"] == "web"


def test_is_unhelpful():
    assert is_unhelpful({"answer": "x", "movies": [{"title": "Heat"}]}, []) is True
    assert is_unhelpful({"answer": "Great picks", "movies": []}, DOCS) is True
    assert is_unhelpful({"answer": "I don't know any", "movies": [{"title": "Heat"}]}, DOCS) is True
    assert is_unhelpful({"answer": "Watch Heat", "movies": [{"title": "Heat"}]}, DOCS) is False


def test_history_text_keeps_last_turns():
    history = [{"role": "user", "content": f"q{i}"} for i in range(10)]
    text = history_text(history, turns=3)
    assert text.splitlines() == ["User: q7", "User: q8", "User: q9"]
    assert history_text([]) == "(no previous conversation)"


def test_build_prompt_includes_context_and_question():
    prompt = build_prompt("Any heist movies?", DOCS, None, "catalog")
    assert "Title: Inception" in prompt
    assert "Context from vector search" in prompt
    assert prompt.rstrip().endswith("Question: Any heist movies?\n\nJSON:".rstrip())
