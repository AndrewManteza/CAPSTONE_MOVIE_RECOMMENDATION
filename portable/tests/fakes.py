"""Test doubles: no network, no model downloads, no database."""

import hashlib
import math
from contextlib import contextmanager


class FakeRetriever:
    def __init__(self, docs):
        self.docs = docs
        self.calls = []

    def search(self, question, family_friendly=False, genre=None):
        self.calls.append((question, family_friendly, genre))
        return [d for d in self.docs if not (family_friendly and d.get("adult"))]

    def retrieve(self, question, family_friendly=False, genre=None):
        return self.search(question, family_friendly, genre)


class FakeWeb:
    def __init__(self, results=None, error=None):
        self.results = results or []
        self.error = error
        self.calls = []

    def __call__(self, question):
        self.calls.append(question)
        if self.error:
            raise self.error
        return self.results


class HashEmbedder:
    """Deterministic pseudo-embeddings, so pgvector tests need no model download."""

    def __init__(self, dim=384):
        self.dim = dim

    def _vec(self, text):
        digest = hashlib.sha256(text.encode()).digest()
        raw = [digest[i % len(digest)] - 128 for i in range(self.dim)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    def embed_query(self, text):
        return self._vec(text)

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]


class FakeConn:
    """Stands in for a psycopg connection; returns canned rows."""

    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        return self

    def fetchall(self):
        return self.rows


def fake_conn_factory(conn):
    @contextmanager
    def factory():
        yield conn

    return factory
