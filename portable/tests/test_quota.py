import json
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from movie_rag.api import create_app
from movie_rag.config import Settings
from movie_rag.graph import build_graph
from movie_rag.quota import MemoryQuotaStore, Quota
from tests.fakes import FakeRetriever

DOCS = [{"title": "Inception", "genre": "Sci-Fi", "genres": "Sci-Fi", "text": "Dreams.", "adult": False}]
GOOD = json.dumps({"answer": "Watch Inception.", "movies": [{"title": "Inception", "why": "dreams"}]})
Q = {"question": "dream movies?"}


def graph():
    return build_graph(FakeRetriever(DOCS), FakeListChatModel(responses=[GOOD]), None)


def client(quota=None, graph_=None, **settings):
    app = create_app(graph=graph_ or graph(), settings=Settings(_env_file=None, **settings), quota=quota)
    return TestClient(app)


def test_quota_counts_down_then_returns_429():
    c = client(free_questions_per_day=2)
    assert c.get("/usage").json()["remaining"] == 2
    assert c.post("/chat", json=Q).json()["usage"]["remaining"] == 1
    assert c.post("/chat", json=Q).json()["usage"]["remaining"] == 0
    res = c.post("/chat", json=Q)
    assert res.status_code == 429
    body = res.json()
    assert body["error"] == "quota_exceeded"
    assert body["usage"]["remaining"] == 0
    assert int(res.headers["Retry-After"]) > 0
    assert c.get("/usage").json()["used"] == 2


def test_quota_resets_next_utc_day():
    now = [datetime(2026, 12, 26, 23, 59, tzinfo=UTC)]
    quota = Quota(MemoryQuotaStore(), per_client=1, global_limit=0, clock=lambda: now[0])
    assert quota.consume("a").allowed
    assert not quota.consume("a").allowed
    assert quota.check("a").resets_at == datetime(2026, 12, 27, tzinfo=UTC)
    now[0] = datetime(2026, 12, 27, 0, 1, tzinfo=UTC)
    assert quota.consume("a").allowed


def test_global_cap_returns_service_busy_and_does_not_charge_visitor():
    quota = Quota(MemoryQuotaStore(), per_client=5, global_limit=1)
    assert quota.consume("a").allowed
    decision = quota.consume("b")
    assert (decision.allowed, decision.reason) == (False, "service_busy")
    assert quota.check("b").used == 0


def test_failed_answer_is_refunded():
    class Broken:
        def invoke(self, state):
            raise RuntimeError("groq down")

    c = client(graph_=Broken(), free_questions_per_day=3)
    assert c.post("/chat", json=Q).status_code == 502
    assert c.get("/usage").json()["used"] == 0


def test_unlimited_when_quota_is_zero():
    c = client(free_questions_per_day=0)
    res = c.post("/chat", json=Q)
    assert res.status_code == 200 and res.json()["usage"] is None
    assert c.get("/usage").json() is None


def test_api_key_required_when_configured():
    c = client(api_key="s3cret")
    assert c.post("/chat", json=Q).status_code == 401
    assert c.post("/chat", json=Q, headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.get("/usage").status_code == 401
    assert c.get("/health").status_code == 200
    assert c.post("/chat", json=Q, headers={"X-API-Key": "s3cret"}).status_code == 200


def test_visitors_are_counted_separately_by_client_id():
    c = client(api_key="k", free_questions_per_day=1)
    a, b = {"X-API-Key": "k", "X-Client-Id": "visitor-a"}, {"X-API-Key": "k", "X-Client-Id": "visitor-b"}
    assert c.post("/chat", json=Q, headers=a).status_code == 200
    assert c.post("/chat", json=Q, headers=a).status_code == 429
    assert c.post("/chat", json=Q, headers=b).status_code == 200


def test_client_id_header_ignored_without_api_key():
    # without a key anyone could rotate X-Client-Id to dodge the limit, so it's ignored
    c = client(free_questions_per_day=1)
    assert c.post("/chat", json=Q, headers={"X-Client-Id": "one"}).status_code == 200
    assert c.post("/chat", json=Q, headers={"X-Client-Id": "two"}).status_code == 429
