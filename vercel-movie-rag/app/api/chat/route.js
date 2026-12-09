import { NextResponse } from 'next/server';

// ── Environment Variables (set these in Vercel) ──
// DATABRICKS_HOST     = https://dbc-ed0aa653-24ab.cloud.databricks.com
// DATABRICKS_TOKEN    = your personal access token or service principal token
// DATABRICKS_ENDPOINT = movie-rag-chatbot-endpoint

const DATABRICKS_HOST = process.env.DATABRICKS_HOST;
const DATABRICKS_TOKEN = process.env.DATABRICKS_TOKEN;
const DATABRICKS_ENDPOINT = process.env.DATABRICKS_ENDPOINT || 'movie-rag-chatbot-endpoint';

export async function POST(request) {
  try {
    const { question, sessionId, history = [], filters = {} } = await request.json();

    if (!question) {
      return NextResponse.json({ error: 'Question is required' }, { status: 400 });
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