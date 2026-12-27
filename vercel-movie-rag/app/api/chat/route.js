import { NextResponse } from 'next/server';

import { RAG_API_URL, ragApiHeaders, cleanUsage } from '../_lib/ragApi';

// ── Environment Variables (set these in Vercel) ──
// RAG_API_URL         = https://your-api.example.com  (portable FastAPI backend; when set, it is used)
// RAG_API_KEY         = shared secret, same as API_KEY on the API server
// DATABRICKS_HOST     = https://dbc-ed0aa653-24ab.cloud.databricks.com
// DATABRICKS_TOKEN    = your personal access token or service principal token
// DATABRICKS_ENDPOINT = movie-rag-chatbot-endpoint

const DATABRICKS_HOST = process.env.DATABRICKS_HOST;
const DATABRICKS_TOKEN = process.env.DATABRICKS_TOKEN;
const DATABRICKS_ENDPOINT = process.env.DATABRICKS_ENDPOINT || 'movie-rag-chatbot-endpoint';

// Portable backend: FastAPI + Postgres/pgvector (see ../portable)
async function askPortableApi(request, { question, sessionId, history, filters, seenTitles }) {
  const response = await fetch(`${RAG_API_URL}/chat`, {
    method: 'POST',
    headers: ragApiHeaders(request),
    body: JSON.stringify({
      question: String(question).slice(0, 1000),
      session_id: sessionId ? String(sessionId).slice(0, 100) : null,
      history: (Array.isArray(history) ? history : []).slice(-6).map((h) => ({
        role: h && h.role === 'user' ? 'user' : 'assistant',
        content: String((h && h.content) || '').slice(0, 4000),
      })),
      filters: {
        family_friendly: Boolean(filters.familyFriendly),
        genre: String(filters.genre || '').trim().slice(0, 40),
      },
      seen_titles: (Array.isArray(seenTitles) ? seenTitles : [])
        .filter((t) => typeof t === 'string' && t.trim())
        .slice(-100)
        .map((t) => t.slice(0, 200)),
    }),
  });

  // Out of free questions (this visitor) or the demo's daily cap (everyone)
  if (response.status === 429) {
    const data = await response.json().catch(() => ({}));
    return NextResponse.json(
      {
        error: data.message || "You've used all of today's free questions.",
        code: data.error === 'service_busy' ? 'service_busy' : 'quota_exceeded',
        usage: cleanUsage(data.usage),
      },
      { status: 429 }
    );
  }

  if (!response.ok) {
    console.error('RAG API error:', response.status, await response.text());
    return NextResponse.json(
      { error: `Recommendation API returned ${response.status}` },
      { status: 502 }
    );
  }

  const data = await response.json();
  return NextResponse.json({
    answer: data.answer || 'No response received.',
    movies: Array.isArray(data.movies) ? data.movies : [],
    source: data.source || 'catalog',
    usage: cleanUsage(data.usage),
    sessionId,
  });
}

export async function POST(request) {
  try {
    const { question, sessionId, history = [], filters = {}, seenTitles = [] } = await request.json();

    if (!question) {
      return NextResponse.json({ error: 'Question is required' }, { status: 400 });
    }

    if (RAG_API_URL) {
      return await askPortableApi(request, { question, sessionId, history, filters, seenTitles });
    }

    // Build the Databricks serving endpoint invocation URL
    const url = `${DATABRICKS_HOST}/serving-endpoints/${DATABRICKS_ENDPOINT}/invocations`;

    // Call the Databricks model serving endpoint
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${DATABRICKS_TOKEN}`,
      },
      body: JSON.stringify({
        inputs: [{
          question,
          // model signature expects JSON-encoded strings for history and filters
          history: JSON.stringify((Array.isArray(history) ? history : []).slice(-6)),
          filters: JSON.stringify({
            family_friendly: Boolean(filters.familyFriendly),
            genre: (filters.genre || '').trim(),
          }),
        }],
      }),
    });

    if (!response.ok) {
      const errorText = await response.text();
      console.error('Databricks API error:', response.status, errorText);
      return NextResponse.json(
        { error: `Databricks API returned ${response.status}` },
        { status: response.status }
      );
    }

    const data = await response.json();

    // predictions[0] = { answer, movies: [{title, genre, why}], source }
    // Normalize defensively: handle dict, JSON-string, or plain-string shapes
    let answer = 'No response received.';
    let movies = [];
    let source = 'catalog';

    let result = (data.predictions && data.predictions[0]) || {};
    if (typeof result === 'string') {
      try {
        const parsed = JSON.parse(result);
        result = parsed && typeof parsed === 'object' ? parsed : { answer: result };
      } catch (e) {
        result = { answer: result };
      }
    }
    if (result && typeof result === 'object') {
      answer = result.answer || answer;
      movies = Array.isArray(result.movies) ? result.movies : [];
      source = result.source || source;
    } else if (result) {
      answer = String(result);
    }

    return NextResponse.json({
      answer,
      movies,
      source,
      sessionId,
    });
  } catch (error) {
    console.error('Chat API error:', error);
    return NextResponse.json(
      { error: 'Failed to get movie recommendation. Please try again.' },
      { status: 500 }
    );
  }
}