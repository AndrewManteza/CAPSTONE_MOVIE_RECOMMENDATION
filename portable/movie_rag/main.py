"""ASGI entry point: `uvicorn movie_rag.main:app`."""

import logging

from .api import create_app

logging.basicConfig(level=logging.INFO)
app = create_app()
