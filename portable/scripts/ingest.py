"""Create the schema and load movie CSVs.

python scripts/ingest.py data/movies.csv --min-votes 50
python scripts/ingest.py --init-only
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from movie_rag.config import get_settings  # noqa: E402
from movie_rag.db import connect, init_schema  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="*", type=Path, help="movie CSV files to load")
    parser.add_argument(
        "--min-votes", type=int, default=0, help="skip movies with fewer votes (needs a vote_count column)"
    )
    parser.add_argument("--limit", type=int, default=None, help="max CSV rows per file")
    parser.add_argument("--init-only", action="store_true", help="only create the schema")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = get_settings()

    with connect(settings.database_url) as conn:
        init_schema(conn, settings.embed_dim)
        if args.init_only or not args.csv:
            print("Schema ready.")
            return

        from movie_rag.embeddings import FastEmbedEmbedder
        from movie_rag.ingest import load_csv

        embedder = FastEmbedEmbedder(settings.embed_model)
        for path in args.csv:
            n = load_csv(conn, embedder, path, min_votes=args.min_votes, limit=args.limit)
            print(f"{path.name}: {n} chunks loaded")


if __name__ == "__main__":
    main()
