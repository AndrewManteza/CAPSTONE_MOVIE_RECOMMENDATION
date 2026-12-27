# RAG Chatbot Projects

Retrieval-augmented generation (RAG) chatbot built on Databricks with Unity Catalog Vector Search, LangChain, and Databricks-hosted LLMs.

## Movie Recommendation RAG (Capstone)

- Ingests movie CSVs, chunks text, and indexes it with Databricks Vector Search
- LangGraph pipeline: retrieve, generate, grade answer, with a DuckDuckGo web fallback when the answer is unhelpful
- Randomized recommendations: retrieves a wide pool, samples a varied set per call
- LangGraph MemorySaver for conversation memory, with optional Delta table analytics logging
- Deployed as an MLflow model behind a Databricks serving endpoint, with a Next.js/Vercel chat frontend
- Keep-alive job pings and warms the endpoints every 5 days

## Portable version (no Databricks)

[`portable/`](portable/README.md) ports the same pipeline to FastAPI, Postgres with pgvector,
LangGraph and Llama 3.3 70B on Groq, packaged with Docker and tested in GitHub Actions.
The Databricks version is preserved at tag `v1-databricks`.

## System design

[`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) covers requirements, architecture, the request
flow, retrieval design, data model, ingestion, capacity, deployment, reliability and key
decisions, with diagrams.

