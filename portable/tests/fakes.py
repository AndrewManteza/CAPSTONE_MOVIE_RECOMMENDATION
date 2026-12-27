"""Test doubles: no network, no model downloads, no database."""

import hashlib
import math
from contextlib import contextmanager


class FakeRetriever:
    def __init__(self, docs):
        self.docs = docs
        self.calls = []
        self.excluded = []

    def search(self, question, family_friendly=False, genre=None, exclude=None):
        self.calls.append((question, family_friendly, genre))
        self.excluded.append(sorted(exclude or []))
        skip = {t.lower() for t in exclude or []}
        return [
            d
            for d in self.docs
            if not (family_friendly and d.get("adult")) and d["title"].lower() not in skip
        ]

    def retrieve(self, question, family_friendly=False, genre=None, exclude=None):
        return self.search(question, family_friendly, genre, exclude)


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


class _Reply:
    def __init__(self, content):
        self.content = content


class RecordingLLM:
    """Returns canned replies in order and records every prompt it was sent."""

    def __init__(self, replies, error_on=None):
        self.replies = list(replies)
        self.prompts = []
        self.error_on = error_on  # index of the call that should raise

    def invoke(self, prompt):
        self.prompts.append(prompt)
        if self.error_on is not None and len(self.prompts) - 1 == self.error_on:
            raise RuntimeError("groq down")
        return _Reply(self.replies.pop(0))
