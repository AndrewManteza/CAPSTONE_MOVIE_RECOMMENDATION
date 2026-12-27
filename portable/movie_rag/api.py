"""FastAPI service. Replaces the MLflow model on a Databricks serving endpoint.

POST /chat   {question, history, filters} -> {answer, movies, source, usage}
GET  /usage  -> {limit, used, remaining, resets_at}   (this visitor's free questions today)
GET  /health

When API_KEY is set, /chat and /usage need the X-API-Key header, and the caller
(the Next.js route) identifies each visitor with X-Client-Id.
"""

import hashlib
import hmac
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from .config import Settings, get_settings
from .graph import answer_question
from .quota import MemoryQuotaStore, Quota, Usage

log = logging.getLogger(__name__)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class Filters(BaseModel):
    family_friendly: bool = False
    genre: str = Field(default="", max_length=40)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=100)
    history: list[Turn] = Field(default_factory=list, max_length=50)
    filters: Filters = Field(default_factory=Filters)
    # titles already recommended in this conversation; left out of the next search
    seen_titles: list[Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=list, max_length=100
    )


class Movie(BaseModel):
    title: str
    genre: str = ""
    why: str = ""


class UsageOut(BaseModel):
    limit: int
    used: int
    remaining: int
    resets_at: str


class ChatResponse(BaseModel):
    answer: str
    movies: list[Movie]
    source: str
    usage: UsageOut | None = None


QUOTA_MESSAGES = {
    "quota_exceeded": "You've used all of today's free questions.",
    "service_busy": "The demo has reached its daily limit for everyone. Please try again tomorrow.",
}


def _rate_headers(usage: Usage) -> dict[str, str]:
    return {
        "X-RateLimit-Limit": str(usage.limit),
        "X-RateLimit-Remaining": str(usage.remaining),
        "X-RateLimit-Reset": str(int(usage.resets_at.timestamp())),
    }


def build_production_components(settings: Settings):
    """Wire the real embedder, Postgres retriever, Groq LLM and web search."""
    from langchain_groq import ChatGroq

    from .db import connect, log_conversation
    from .embeddings import FastEmbedEmbedder
    from .graph import build_graph
    from .quota import QUOTA_SQL, PgQuotaStore
    from .retriever import PgHybridRetriever
    from .web import duckduckgo_search

    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set")

    def conn_factory():
        return connect(settings.database_url)

    retriever = PgHybridRetriever(
        conn_factory,
        FastEmbedEmbedder(settings.embed_model),
        candidate_pool=settings.candidate_pool,
        final_k=settings.final_k,
        popularity_weight=settings.popularity_weight,
    )
    llm_options = {"reasoning_effort": settings.llm_reasoning_effort} if settings.llm_reasoning_effort else {}
    llm = ChatGroq(
        model=settings.llm_model,
        api_key=settings.groq_api_key,
        max_tokens=settings.llm_max_tokens,
        temperature=settings.llm_temperature,
        **llm_options,
    )
    graph = build_graph(
        retriever,
        llm,
        web_search=duckduckgo_search if settings.web_fallback else None,
        history_turns=settings.history_turns,
    )

    def log_fn(session_id, question, payload):
        with conn_factory() as conn:
            log_conversation(conn, session_id, question, payload)

    quota = None
    if settings.free_questions_per_day > 0:
        with conn_factory() as conn:  # in case the schema predates the quota table
            conn.execute(QUOTA_SQL)
            conn.commit()
        quota = Quota(
            PgQuotaStore(conn_factory), settings.free_questions_per_day, settings.global_daily_limit
        )

    return graph, log_fn, quota


def create_app(
    graph=None,
    log_fn: Callable[[str | None, str, dict], None] | None = None,
    settings: Settings | None = None,
    quota: Quota | None = None,
) -> FastAPI:
    """Pass `graph`/`log_fn`/`quota` to inject fakes (tests); omit them to build the real ones.

    With an injected graph and no quota, an in-memory quota is used.
    """
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.graph is None:
            app.state.graph, app.state.log_fn, app.state.quota = build_production_components(settings)
        yield

    app = FastAPI(title="Movie RAG API", version="2.1.0", lifespan=lifespan)
    app.state.graph = graph
    app.state.log_fn = log_fn
    if quota is None and graph is not None and settings.free_questions_per_day > 0:
        quota = Quota(MemoryQuotaStore(), settings.free_questions_per_day, settings.global_daily_limit)
    app.state.quota = quota
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["POST", "GET"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    def client_id(request: Request) -> str:
        """Authenticate the caller and return a hashed id for the visitor."""
        if settings.api_key:
            sent = request.headers.get("x-api-key", "")
            if not hmac.compare_digest(sent.encode(), settings.api_key.encode()):
                raise HTTPException(status_code=401, detail="Invalid or missing API key.")
            # only a caller holding the key may say which visitor it is acting for
            raw = request.headers.get("x-client-id", "")[:200]
        else:
            raw = ""
        raw = raw or (request.client.host if request.client else "unknown")
        return hashlib.sha256(raw.encode()).hexdigest()[:32]  # never store raw IPs

    @app.get("/usage", response_model=UsageOut | None)
    def usage(request: Request):
        cid = client_id(request)
        if app.state.quota is None:
            return None
        current = app.state.quota.check(cid)
        return JSONResponse(current.as_dict(), headers=_rate_headers(current))

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest, request: Request):
        cid = client_id(request)
        quota: Quota | None = app.state.quota
        current = None
        if quota is not None:
            decision = quota.consume(cid)
            current = decision.usage
            if not decision.allowed:
                retry = max(int((current.resets_at - datetime.now(UTC)).total_seconds()), 1)
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": decision.reason,
                        "message": QUOTA_MESSAGES[decision.reason],
                        "usage": current.as_dict(),
                    },
                    headers={**_rate_headers(current), "Retry-After": str(retry)},
                )
        try:
            payload = answer_question(
                app.state.graph,
                req.question,
                history=[t.model_dump() for t in req.history],
                family_friendly=req.filters.family_friendly,
                genre=req.filters.genre,
                exclude_titles=req.seen_titles,
            )
        except Exception:
            log.exception("chat failed")
            if quota is not None:  # a failed answer doesn't cost the visitor a question
                try:
                    quota.refund(cid)
                except Exception:
                    log.warning("quota refund failed", exc_info=True)
            raise HTTPException(status_code=502, detail="The recommendation service failed.") from None

        payload = {
            "answer": str(payload.get("answer", "")),
            "movies": [
                {
                    "title": str(m.get("title", "")),
                    "genre": str(m.get("genre", "") or ""),
                    "why": str(m.get("why", "") or ""),
                }
                for m in payload.get("movies", [])
                if isinstance(m, dict) and m.get("title")
            ],
            "source": str(payload.get("source", "catalog")),
        }
        if app.state.log_fn is not None:
            try:  # analytics logging must never break a reply
                app.state.log_fn(req.session_id, req.question, payload)
            except Exception:
                log.warning("conversation logging failed", exc_info=True)
        if current is None:
            return payload
        return JSONResponse({**payload, "usage": current.as_dict()}, headers=_rate_headers(current))

    return app
