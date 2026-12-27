"""Text embeddings with fastembed (ONNX Runtime, runs locally on CPU).

Replaces the Databricks-hosted `databricks-gte-large-en` endpoint. The model is
downloaded once and cached; no API key is needed.
"""

from collections.abc import Iterable
from typing import Protocol


class Embedder(Protocol):
    def embed_query(self, text: str) -> list[float]: ...

    def embed_documents(self, texts: Iterable[str]) -> list[list[float]]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str, batch_size: int = 256):
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name)
        self._batch_size = batch_size

    def embed_query(self, text: str) -> list[float]:
        # query_embed adds the query instruction prefix that BGE models expect
        return next(iter(self._model.query_embed(text))).tolist()

    def embed_documents(self, texts: Iterable[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.passage_embed(list(texts), batch_size=self._batch_size)]


def to_pgvector(vec: list[float]) -> str:
    """Format a vector as a pgvector text literal, e.g. '[0.1,0.2]'."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
