"""Run the 38-question retrieval evaluation against the loaded Postgres index.

python scripts/evaluate.py --out eval_results.json [--mlflow]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from movie_rag.config import get_settings  # noqa: E402
from movie_rag.db import connect  # noqa: E402
from movie_rag.embeddings import FastEmbedEmbedder  # noqa: E402
from movie_rag.evaluation import evaluate  # noqa: E402
from movie_rag.retriever import PgHybridRetriever  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--out", type=Path, default=None, help="write per-question results")
    parser.add_argument("--mlflow", action="store_true", help="also log metrics to MLflow")
    args = parser.parse_args()

    settings = get_settings()
    retriever = PgHybridRetriever(
        lambda: connect(settings.database_url),
        FastEmbedEmbedder(settings.embed_model),
        candidate_pool=settings.candidate_pool,
        popularity_weight=settings.popularity_weight,
    )
    result = evaluate(lambda q: [d["title"] for d in retriever.search(q)], k=args.k)

    for r in result["rows"]:
        mark = "HIT " if r["hit"] else "miss"
        print(f"[{mark}] {r['question'][:60]:<60} -> {', '.join(r['retrieved'])}")
    print(f"\n=== Retrieval evaluation (k={result['k']}, {result['questions']} questions) ===")
    print(f"  precision@{args.k}: {result['precision_at_k']:.3f}")
    print(f"  hit_rate@{args.k}:  {result['hit_rate_at_k']:.3f}")

    if args.out:
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Results written to {args.out}")

    if args.mlflow:
        import mlflow

        mlflow.set_experiment("movie-rag-portable")
        with mlflow.start_run(run_name="rag-retrieval-eval"):
            mlflow.log_params(
                {
                    "k": args.k,
                    "embed_model": settings.embed_model,
                    "retrieval": "pgvector+fts RRF+popularity",
                    "popularity_weight": settings.popularity_weight,
                }
            )
            mlflow.log_metric("precision_at_k", result["precision_at_k"])
            mlflow.log_metric("hit_rate_at_k", result["hit_rate_at_k"])


if __name__ == "__main__":
    main()
