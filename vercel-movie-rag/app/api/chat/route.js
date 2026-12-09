import { NextResponse } from 'next/server';

// ── Environment Variables (set these in Vercel) ──
// DATABRICKS_HOST     = https://your-workspace.cloud.databricks.com
// DATABRICKS_TOKEN    = your personal access token or service principal token
// DATABRICKS_ENDPOINT = movie-rag-chatbot-endpoint

const DATABRICKS_HOST = process.env.DATABRICKS_HOST;
const DATABRICKS_TOKEN = process.env.DATABRICKS_TOKEN;
const DATABRICKS_ENDPOINT = process.env.DATABRICKS_ENDPOINT || 'movie-rag-chatbot-endpoint';

export async function POST(request) {
  try {
    const { question, sessionId } = await request.json();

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
        inputs: [{ question: question }],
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

    // Extract the prediction from the response
    let answer = 'No response received.';
    if (data.predictions && data.predictions.length > 0) {
      answer = data.predictions[0];
    } else if (data.outputs) {
      answer = data.outputs[0] || answer;
    }

    return NextResponse.json({ answer, sessionId });
  } catch (error) {
    console.error('Chat API error:', error);
    return NextResponse.json(
      { error: 'Failed to get movie recommendation. Please try again.' },
      { status: 500 }
    );
  }
}