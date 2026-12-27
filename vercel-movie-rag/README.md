# Movie RAG Chatbot — Next.js front end

The chat UI for the movie recommender, deployed on Vercel at
https://capstonemovierecommendation.vercel.app.

It talks to the portable FastAPI backend ([`../portable`](../portable/README.md)) when
`RAG_API_URL` is set. Without it, it falls back to the original Databricks serving endpoint (v1).

## Features

- Mood picker, chat thread and movie "poster" cards, with genre and family-friendly filters
- Sends the last 6 turns as history, so follow-up questions work
- Sends the titles already shown (`seenTitles`), so the next answer suggests new films
- Free-question counter in the top bar, and a pop-up when the visitor runs out

## Run locally

```bash
cd vercel-movie-rag
npm install
cp .env.example .env.local     # then fill in the variables below
npm run dev                    # http://localhost:3000
```

For a local backend, start the API from `../portable` with `docker compose up -d` and set
`RAG_API_URL=http://localhost:8000`.

## Environment variables

| Variable | Description | Example |
|---|---|---|
| `RAG_API_URL` | URL of the FastAPI backend | `https://your-api.onrender.com` |
| `RAG_API_KEY` | Shared secret; must equal `API_KEY` on the API | (a long random string) |
| `DATABRICKS_HOST` | v1 only: Databricks workspace URL | `https://your-workspace.cloud.databricks.com` |
| `DATABRICKS_TOKEN` | v1 only: access token | `dapi...` |
| `DATABRICKS_ENDPOINT` | v1 only: serving endpoint name | `movie-rag-chatbot-endpoint` |

All of them stay server-side. In Vercel, set them under **Settings → Environment Variables**,
then redeploy: new values only apply to the next deployment.

## Architecture

```
User (browser)
  -> Vercel: Next.js page + API routes (/api/chat, /api/usage)
    -> FastAPI on Render (X-API-Key, X-Client-Id)
      -> LangGraph: rewrite -> retrieve (Neon pgvector) -> generate (Groq) -> web fallback
```

The API routes keep the key server-side and identify each visitor with a keyed hash of their
IP, so raw IPs never reach the backend.

## Files

- `app/page.jsx` — chat UI, filters, movie cards, quota meter and out-of-questions dialog
- `app/globals.css` — dark cinematic theme
- `app/api/chat/route.js` — proxies chat to the FastAPI backend, or to Databricks without `RAG_API_URL`
- `app/api/usage/route.js` — returns the visitor's remaining free questions
- `app/api/_lib/ragApi.js` — shared backend URL, headers and visitor id
- `app/layout.jsx` — root layout and fonts

## Notes

- On Render's free plan the API sleeps after about 15 minutes idle, so the first question after
  a quiet spell can take 30–60 seconds.
- Over the limit, the API returns 429. The UI shows the pop-up with `quota_exceeded` (this
  visitor) or `service_busy` (the daily cap for everyone).
