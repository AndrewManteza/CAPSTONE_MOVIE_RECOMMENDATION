# Movie RAG Chatbot - Vercel Deployment

A simple Next.js frontend that connects to your Databricks model serving endpoint for AI-powered movie recommendations.

## Quick Start

### 1. Install dependencies
```bash
cd vercel-movie-rag
npm install
```

### 2. Configure environment variables
```bash
cp .env.example .env.local
# Edit .env.local with your Databricks credentials
```

Required variables:
| Variable | Description | Example |
|---|---|---|
| `DATABRICKS_HOST` | Your Databricks workspace URL | `https://your-workspace.cloud.databricks.com` |
| `DATABRICKS_TOKEN` | Databricks personal access token | `dapi...` |
| `DATABRICKS_ENDPOINT` | Model serving endpoint name | `movie-rag-chatbot-endpoint` |

### 3. Run locally
```bash
npm run dev
```
Open [http://localhost:3000](http://localhost:3000)

## Deploy to Vercel

### Option A: Vercel CLI
```bash
npm i -g vercel
vercel
```

### Option B: Vercel Dashboard
1. Push this folder to a GitHub repository
2. Go to [vercel.com](https://vercel.com) and import the repo
3. Set environment variables in Project Settings -> Environment Variables
4. Deploy

## Architecture

```
User (browser)
  -> Vercel (Next.js frontend + API route)
    -> Databricks Model Serving Endpoint
      -> RAG pipeline (Vector Search + LLM)
```

The API route (`/api/chat`) acts as a secure proxy, keeping your Databricks token server-side.

## Files
- `app/page.jsx` - Chat UI: mood picker, chat thread, movie "poster" cards, genre / family-friendly filters
- `app/globals.css` - Dark cinematic theme (design tokens, animations, responsive layout)
- `app/api/chat/route.js` - Server-side API proxy to Databricks
- `app/layout.jsx` - Root layout and fonts (Inter + Instrument Serif via `next/font`)
- `package.json` - Dependencies

## Notes
- The Databricks endpoint has scale-to-zero enabled. First request may take 30-60 seconds while it warms up.
- A keep-alive script runs every 5 days via a scheduled Databricks Job to prevent full idle shutdown.
- For production, use a Service Principal token instead of a personal access token.