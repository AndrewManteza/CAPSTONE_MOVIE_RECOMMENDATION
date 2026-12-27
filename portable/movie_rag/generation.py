"""Prompt building and answer parsing, ported from the capstone's MovieRAGModel v5."""

import json
import re

UNHELPFUL_MARKERS = [
    "i don't know",
    "i do not know",
    "couldn't find",
    "could not find",
    "no information",
    "don't have any",
    "not able to find",
    "no movies",
]


def context_text(docs: list[dict]) -> str:
    blocks = []
    for d in docs:
        blocks.append(
            f"Title: {d.get('title') or ''}\n"
            f"Genre: {d.get('genre') or ''}\n"
            f"Genres: {d.get('genres') or ''}\n"
            f"Adult: {d.get('adult')}\n"
            f"Languages: {d.get('languages') or ''}\n"
            f"Overview: {(d.get('text') or '')[:400]}"
        )
    return "\n\n---\n\n".join(blocks)


def history_text(history: list[dict] | None, turns: int = 6) -> str:
    if not history:
        return "(no previous conversation)"
    return "\n".join(
        ("User: " if h.get("role") == "user" else "Assistant: ") + str(h.get("content", ""))
        for h in history[-turns:]
    )


def build_rewrite_prompt(question: str, history: list[dict] | None, turns: int = 6) -> str:
    return (
        "You turn a follow-up message in a movie chat into a standalone search query.\n"
        "Use the conversation to fill in what the message refers to: titles, genres, mood,\n"
        "era, audience. Keep every preference the user stated. If the message already makes\n"
        "sense on its own, return it unchanged. Reply with ONLY the query, one line, no quotes.\n\n"
        f"Conversation so far:\n{history_text(history, turns)}\n\n"
        f"Follow-up message: {question}\n\nStandalone query:"
    )


def clean_rewrite(raw: str, fallback: str, max_len: int = 300) -> str:
    """First non-empty line of the model's reply, unquoted; the original question if unusable."""
    for line in (raw or "").splitlines():
        line = line.strip().strip('"').strip("'").strip()
        if line.lower().startswith("standalone query:"):
            line = line.split(":", 1)[1].strip()
        if line:
            return line[:max_len] if not line.startswith("{") else fallback
    return fallback


def build_prompt(
    question: str, docs: list[dict], history: list[dict] | None, source: str, turns: int = 6
) -> str:
    return (
        "You are a helpful movie recommendation assistant.\n"
        "Answer the user's question using ONLY the context below. Vary the movies you\n"
        "highlight across requests. Respond with ONLY a JSON object, no markdown fences:\n\n"
        '{"answer": "<2-4 sentence recommendation answer>", '
        '"movies": [{"title": "<movie title>", "genre": "<genre>", '
        '"why": "<one sentence why it matches>"}]}\n\n'
        'If the context cannot answer the question, set "movies" to [] and say what you\n'
        'could not find in "answer".\n\n'
        f"Conversation so far:\n{history_text(history, turns)}\n\n"
        f"Context from {'web search' if source == 'web' else 'vector search'}:\n"
        f"{context_text(docs)}\n\n"
        f"Question: {question}\n\nJSON:"
    )


def parse_answer(raw: str, docs: list[dict], source: str) -> dict:
    """Parse the model's JSON. Only keep movies that appear in the retrieved context."""
    payload = None
    match = re.search(r"\{.*\}", raw or "", re.DOTALL)
    if match:
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            payload = None

    if not isinstance(payload, dict) or not payload.get("answer"):
        # graceful fallback: plain answer, movies taken straight from retrieval
        return {
            "answer": (raw or "").strip(),
            "movies": [
                {"title": d["title"], "genre": d.get("genres") or d.get("genre") or "", "why": ""}
                for d in docs
                if d.get("title")
            ],
            "source": source,
        }

    # grounding guard: drop any movie the model named that was not retrieved
    titles = {(d.get("title") or "").strip().lower() for d in docs}
    payload["movies"] = [
        mv
        for mv in (payload.get("movies") or [])
        if isinstance(mv, dict) and (mv.get("title") or "").strip().lower() in titles
    ]
    payload["source"] = source
    return payload


def is_unhelpful(payload: dict, docs: list[dict]) -> bool:
    if not docs:
        return True
    answer = (payload.get("answer") or "").lower()
    return (not payload.get("movies")) or any(m in answer for m in UNHELPFUL_MARKERS)
