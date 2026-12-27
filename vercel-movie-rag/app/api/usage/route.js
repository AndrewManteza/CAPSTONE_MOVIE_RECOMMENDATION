import { NextResponse } from 'next/server';
import { RAG_API_URL, ragApiHeaders, cleanUsage } from '../_lib/ragApi';

export const dynamic = 'force-dynamic';

// How many free questions this visitor has left today.
// { usage: null } means there is no limit (Databricks backend, or the limit is off).
export async function GET(request) {
  if (!RAG_API_URL) return NextResponse.json({ usage: null });
  try {
    const response = await fetch(`${RAG_API_URL}/usage`, {
      headers: ragApiHeaders(request),
      cache: 'no-store',
    });
    if (!response.ok) {
      console.error('RAG API usage error:', response.status);
      return NextResponse.json({ usage: null });
    }
    return NextResponse.json({ usage: cleanUsage(await response.json()) });
  } catch (error) {
    console.error('Usage API error:', error);
    return NextResponse.json({ usage: null });
  }
}
