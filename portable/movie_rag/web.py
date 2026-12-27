"""DuckDuckGo web search, used when the catalog answer is unhelpful."""


def duckduckgo_search(question: str, max_results: int = 3) -> list[dict]:
    from ddgs import DDGS

    results = DDGS().text(question, max_results=max_results) or []
    return [
        {
            "title": r.get("title", ""),
            "genre": "",
            "genres": "",
            "adult": "",
            "languages": "",
            "text": (r.get("body") or "")[:400],
        }
        for r in results
    ]
