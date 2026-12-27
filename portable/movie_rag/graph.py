"""The RAG pipeline as a LangGraph state graph.

    START -> rewrite -> retrieve -> generate --(helpful)--> END
                                             \\-(unhelpful)--> web_fallback -> END

Same flow as the capstone's deployed MovieRAGModel v5, written as a graph, plus:
- rewrite: a follow-up ("like that but funnier") becomes a standalone search query
  using the conversation. Skipped, with no LLM call, when there is no history.
- titles already recommended in the conversation are left out of the search.
Conversation history comes from the client (the last few turns), so the API
stays stateless and any number of instances can serve it.
"""

import logging
from collections.abc import Callable
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from .generation import build_prompt, build_rewrite_prompt, clean_rewrite, is_unhelpful, parse_answer
from .retriever import Retriever

log = logging.getLogger(__name__)


class RAGState(TypedDict, total=False):
    question: str
    history: list[dict]
    family_friendly: bool
    genre: str | None
    exclude_titles: list[str]
    search_query: str
    docs: list[dict]
    payload: dict


def build_graph(
    retriever: Retriever,
    llm: BaseChatModel,
    web_search: Callable[[str], list[dict]] | None = None,
    history_turns: int = 6,
):
    def _answer(state: RAGState, docs: list[dict], source: str) -> dict:
        prompt = build_prompt(state["question"], docs, state.get("history"), source, history_turns)
        raw = llm.invoke(prompt).content
        return parse_answer(raw if isinstance(raw, str) else str(raw), docs, source)

    def rewrite(state: RAGState) -> dict:
        question = state["question"]
        if not state.get("history"):
            return {"search_query": question}
        try:
            raw = llm.invoke(build_rewrite_prompt(question, state["history"], history_turns)).content
        except Exception:  # a failed rewrite should not cost the user an answer
            log.warning("query rewrite failed; searching with the original question", exc_info=True)
            return {"search_query": question}
        query = clean_rewrite(raw if isinstance(raw, str) else str(raw), question)
        log.info("rewrote follow-up %r -> %r", question, query)
        return {"search_query": query}

    def retrieve(state: RAGState) -> dict:
        docs = retriever.retrieve(
            state.get("search_query") or state["question"],
            state.get("family_friendly", False),
            state.get("genre"),
            exclude=state.get("exclude_titles") or None,
        )
        return {"docs": docs}

    def generate(state: RAGState) -> dict:
        return {"payload": _answer(state, state.get("docs", []), "catalog")}

    def grade(state: RAGState) -> str:
        if web_search is not None and is_unhelpful(state["payload"], state.get("docs", [])):
            return "web_fallback"
        return "end"

    def web_fallback(state: RAGState) -> dict:
        try:
            web_docs = web_search(state.get("search_query") or state["question"])
        except Exception:  # network errors, rate limits: keep the catalog answer
            log.warning("web search failed; keeping catalog answer", exc_info=True)
            return {}
        if not web_docs:
            return {}
        return {"docs": web_docs, "payload": _answer(state, web_docs, "web")}

    g = StateGraph(RAGState)
    g.add_node("rewrite", rewrite)
    g.add_node("retrieve", retrieve)
    g.add_node("generate", generate)
    g.add_node("web_fallback", web_fallback)
    g.add_edge(START, "rewrite")
    g.add_edge("rewrite", "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_conditional_edges("generate", grade, {"web_fallback": "web_fallback", "end": END})
    g.add_edge("web_fallback", END)
    return g.compile()


def answer_question(
    graph,
    question: str,
    history: list[dict] | None = None,
    family_friendly: bool = False,
    genre: str | None = None,
    exclude_titles: list[str] | None = None,
) -> dict:
    state = graph.invoke(
        {
            "question": question,
            "history": history or [],
            "family_friendly": family_friendly,
            "genre": (genre or "").strip() or None,
            "exclude_titles": [t.strip() for t in exclude_titles or [] if t and t.strip()],
        }
    )
    return state["payload"]
