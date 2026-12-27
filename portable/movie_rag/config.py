"""Runtime settings, read from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres with the pgvector extension
    database_url: str = "postgresql://movie_rag:movie_rag@localhost:5432/movie_rag"

    # LLM on Groq. The capstone used Llama 3.3 70B, which Groq no longer serves;
    # gpt-oss-120b is the largest model Groq offers and returns clean JSON answers.
    groq_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    # gpt-oss thinks before answering, and that counts toward max_tokens: at 500 with the
    # default effort, 2 of 6 answers were cut off mid-JSON. "low" effort used <= 174 tokens.
    llm_max_tokens: int = 1000
    llm_reasoning_effort: str = "low"  # low | medium | high; empty for non-reasoning models
    llm_temperature: float = 0.3

    # Local embedding model (ONNX, no API key). 384 dimensions.
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_dim: int = 384

    # Retrieval: fetch a wide pool, dedupe to one chunk per title, sample FINAL_K
    candidate_pool: int = 10
    final_k: int = 3
    history_turns: int = 6
    # Boost for well-known films (ln of vote count); 0 turns it off
    popularity_weight: float = 8.0

    # Web fallback (DuckDuckGo) when the catalog answer is unhelpful
    web_fallback: bool = True

    # Comma-separated origins allowed to call the API from a browser
    cors_origins: str = "http://localhost:3000"

    # Shared secret the front end sends as X-API-Key. Empty = no key required (local dev).
    # When set, the API also trusts the X-Client-Id header the front end sends per visitor.
    api_key: str = ""

    # Free questions per visitor per UTC day (0 = unlimited), and a cap across all visitors
    free_questions_per_day: int = 10
    global_daily_limit: int = 500


@lru_cache
def get_settings() -> Settings:
    return Settings()
