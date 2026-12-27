import { createHmac } from 'crypto';

// Portable backend: FastAPI + Postgres/pgvector (see ../portable)
// RAG_API_URL = https://your-api.example.com   (when set, the app uses it instead of Databricks)
// RAG_API_KEY = same value as API_KEY on the API server
export const RAG_API_URL = (process.env.RAG_API_URL || '').replace(/\/+$/, '');
const RAG_API_KEY = process.env.RAG_API_KEY || '';

// One id per visitor, derived from their IP and never sent in the clear.
// The API counts free questions per id.
function visitorId(request) {
  const forwarded = request.headers.get('x-forwarded-for') || '';
  const ip = forwarded.split(',')[0].trim() || request.headers.get('x-real-ip') || 'local';
  return createHmac('sha256', RAG_API_KEY || 'movie-rag').update(ip).digest('hex').slice(0, 32);
}

export function ragApiHeaders(request) {
  const headers = { 'Content-Type': 'application/json', 'X-Client-Id': visitorId(request) };
  if (RAG_API_KEY) headers['X-API-Key'] = RAG_API_KEY;
  return headers;
}

// Keep only the usage fields the UI needs
export function cleanUsage(usage) {
  if (!usage || typeof usage !== 'object') return null;
  const n = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.floor(Number(v))) : 0);
  return {
    limit: n(usage.limit),
    used: n(usage.used),
    remaining: n(usage.remaining),
    resetsAt: typeof usage.resets_at === 'string' ? usage.resets_at : null,
  };
}
