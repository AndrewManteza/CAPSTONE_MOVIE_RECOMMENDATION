'use client';

import { useState, useRef, useEffect, useCallback } from 'react';

const MOODS = [
  {
    icon: '💥',
    title: 'Adrenaline',
    prompt: 'Recommend a good action movie',
    bg: 'linear-gradient(160deg, #7a2410 0%, #2b0d07 100%)',
    glow: 'rgba(226, 85, 58, 0.55)',
  },
  {
    icon: '😂',
    title: 'Big Laughs',
    prompt: 'What are some funny comedies?',
    bg: 'linear-gradient(160deg, #8a6212 0%, #2a1c05 100%)',
    glow: 'rgba(242, 169, 59, 0.55)',
  },
  {
    icon: '🚀',
    title: 'Other Worlds',
    prompt: 'Suggest a sci-fi movie with great visuals',
    bg: 'linear-gradient(160deg, #1d3f7a 0%, #0a1226 100%)',
    glow: 'rgba(80, 130, 240, 0.55)',
  },
  {
    icon: '🕯️',
    title: 'After Dark',
    prompt: 'Any good horror movies?',
    bg: 'linear-gradient(160deg, #3b1450 0%, #11061a 100%)',
    glow: 'rgba(150, 80, 220, 0.55)',
  },
];

const GENRES = ['Action', 'Comedy', 'Drama', 'Horror', 'Sci-Fi', 'Romance', 'Animation', 'Thriller'];

const COLD_START_MS = 7000;

// Deterministic "poster" colors from a movie title
function posterStyle(title = '') {
  let h = 0;
  for (let i = 0; i < title.length; i++) h = (h * 31 + title.charCodeAt(i)) >>> 0;
  const hue = h % 360;
  const hue2 = (hue + 35 + (h % 50)) % 360;
  return {
    '--poster-bg': `linear-gradient(150deg, hsl(${hue} 55% 34%) 0%, hsl(${hue2} 60% 14%) 70%, hsl(${hue2} 50% 8%) 100%)`,
    '--poster-glow': `hsl(${hue} 70% 50% / 0.5)`,
  };
}

function splitGenres(genre) {
  if (!genre) return [];
  return String(genre)
    .split(/[|,/]/)
    .map((g) => g.trim())
    .filter(Boolean)
    .slice(0, 3);
}

// Unpack answers that arrive as dicts or JSON strings
function normalizeResponse(data) {
  let answer = data.answer || data.error || 'Sorry, I could not get a response.';
  let movies = Array.isArray(data.movies) ? data.movies : [];
  if (answer && typeof answer === 'object') {
    movies = Array.isArray(answer.movies) ? answer.movies : movies;
    answer = answer.answer || 'Sorry, I could not get a response.';
  } else if (typeof answer === 'string' && answer.trim().startsWith('{')) {
    try {
      const parsed = JSON.parse(answer);
      if (parsed && parsed.answer) {
        answer = parsed.answer;
        if (Array.isArray(parsed.movies)) movies = parsed.movies;
      }
    } catch {
      // not JSON: show as plain text
    }
  }
  return { answer: String(answer), movies };
}

/* ── Icons ──────────────────────────────────────────────── */
const ReelIcon = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="9" />
    <circle cx="12" cy="12" r="1.5" />
    <circle cx="12" cy="6.5" r="1.6" />
    <circle cx="12" cy="17.5" r="1.6" />
    <circle cx="6.5" cy="12" r="1.6" />
    <circle cx="17.5" cy="12" r="1.6" />
  </svg>
);

const SendIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 19V5" />
    <path d="m5 12 7-7 7 7" />
  </svg>
);

const PlusIcon = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
    <path d="M12 5v14M5 12h14" />
  </svg>
);

/* ── Pieces ─────────────────────────────────────────────── */
function MovieCard({ movie, index }) {
  const tags = splitGenres(movie.genre);
  return (
    <article className="movie" style={{ ...posterStyle(movie.title), animationDelay: `${index * 70}ms` }}>
      <div className="poster">
        <span className="poster-index">{String(index + 1).padStart(2, '0')}</span>
        <h3 className="poster-title">{movie.title || 'Untitled'}</h3>
      </div>
      {(tags.length > 0 || movie.why) && (
        <div className="movie-info">
          {tags.length > 0 && (
            <div className="tags">
              {tags.map((t) => (
                <span key={t} className="tag">{t}</span>
              ))}
            </div>
          )}
          {movie.why && <p className="why" style={{ margin: 0 }}>{movie.why}</p>}
        </div>
      )}
    </article>
  );
}

function AssistantMessage({ msg }) {
  const movies = msg.movies || [];
  return (
    <div className="msg msg-ai">
      <div className="avatar"><ReelIcon size={16} /></div>
      <div className="msg-body">
        <div className={`msg-text${msg.error ? ' error' : ''}`}>{msg.content}</div>
        {movies.length > 0 && (
          <>
            <div className="reel-label">Now showing · {movies.length} pick{movies.length === 1 ? '' : 's'}</div>
            <div className="reel">
              {movies.map((mv, j) => (
                <MovieCard key={`${mv.title}-${j}`} movie={mv} index={j} />
              ))}
            </div>
          </>
        )}
        {msg.source && !msg.error && <div className="meta">Source · {msg.source}</div>}
      </div>
    </div>
  );
}

function LoadingMessage() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), COLD_START_MS);
    return () => clearTimeout(t);
  }, []);
  return (
    <div className="msg msg-ai" aria-live="polite">
      <div className="avatar"><ReelIcon size={16} /></div>
      <div className="msg-body">
        <div className="loading-text">
          <span className="projector"><span /><span /><span /></span>
          Rolling the reel…
        </div>
        {slow && (
          <div className="loading-sub">
            Warming up the projector. The first request can take up to a minute while the endpoint wakes up.
          </div>
        )}
        <div className="reel" style={{ marginTop: 18 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="skeleton" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </div>
      </div>
    </div>
  );
}

/* ── Page ───────────────────────────────────────────────── */
export default function Home() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [familyFriendly, setFamilyFriendly] = useState(false);
  const [genre, setGenre] = useState('');
  const endRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, loading]);

  // Auto-grow the textarea
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  const sendMessage = useCallback(
    async (text) => {
      const question = (text ?? input).trim();
      if (!question || loading) return;

      // send the last 6 turns as conversation history
      const history = messages
        .filter((m) => !m.error)
        .slice(-6)
        .map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', content: m.content }));

      setMessages((prev) => [...prev, { role: 'user', content: question }]);
      setInput('');
      setLoading(true);

      try {
        const response = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            question,
            sessionId: 'vercel-session',
            history,
            filters: { familyFriendly, genre },
          }),
        });
        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
          setMessages((prev) => [
            ...prev,
            { role: 'assistant', content: data.error || `Request failed (${response.status}). Please try again.`, error: true },
          ]);
          return;
        }

        const { answer, movies } = normalizeResponse(data);
        setMessages((prev) => [...prev, { role: 'assistant', content: answer, movies, source: data.source }]);
      } catch {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', content: 'Connection error. Please check your network and try again.', error: true },
        ]);
      } finally {
        setLoading(false);
        inputRef.current?.focus();
      }
    },
    [input, loading, messages, familyFriendly, genre]
  );

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      sendMessage();
    }
  };

  const resetChat = () => {
    setMessages([]);
    setInput('');
    inputRef.current?.focus();
  };

  const customGenre = GENRES.includes(genre) ? '' : genre;
  const empty = messages.length === 0;

  return (
    <>
      <div className="backdrop" />
      <div className="grain" />

      <div className="app">
        <header className="topbar">
          <div className="brand">
            <div className="brand-mark"><ReelIcon /></div>
            <span className="brand-name">Movie<em>RAG</em></span>
          </div>
          <div className="topbar-actions">
            <div className="status">
              <span className={`status-dot${loading ? ' busy' : ''}`} />
              {loading ? 'Searching catalog' : 'Databricks RAG'}
            </div>
            <button className="ghost-btn" onClick={resetChat} disabled={empty || loading}>
              <PlusIcon /> New chat
            </button>
          </div>
        </header>

        <main className="stage">
          <div className="container">
            {empty ? (
              <section className="hero">
                <span className="eyebrow"><ReelIcon size={13} /> AI movie concierge</span>
                <h1>
                  What are we <em>watching</em> tonight?
                </h1>
                <p>
                  Describe a mood, a favorite film, or a vibe. I&apos;ll search the catalog and pull the
                  picks worth your evening.
                </p>
                <div className="moods">
                  {MOODS.map((m, i) => (
                    <button
                      key={m.title}
                      className="mood"
                      style={{ '--mood-bg': m.bg, '--mood-glow': m.glow, animationDelay: `${150 + i * 80}ms` }}
                      onClick={() => sendMessage(m.prompt)}
                    >
                      <span className="mood-icon">{m.icon}</span>
                      <span className="mood-title">{m.title}</span>
                      <span className="mood-prompt">{m.prompt}</span>
                    </button>
                  ))}
                </div>
              </section>
            ) : (
              <div className="thread">
                {messages.map((msg, i) =>
                  msg.role === 'user' ? (
                    <div key={i} className="msg msg-user">{msg.content}</div>
                  ) : (
                    <AssistantMessage key={i} msg={msg} />
                  )
                )}
                {loading && <LoadingMessage />}
              </div>
            )}
            <div ref={endRef} />
          </div>
        </main>

        <footer className="dock">
          <div className="container">
            <div className="composer">
              <div className="composer-row">
                <textarea
                  ref={inputRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Something like Interstellar, but more hopeful…"
                  aria-label="Ask for a movie recommendation"
                  autoFocus
                />
                <button
                  className="send"
                  onClick={() => sendMessage()}
                  disabled={loading || !input.trim()}
                  aria-label="Send"
                >
                  <SendIcon />
                </button>
              </div>

              <div className="filters">
                <button
                  className="toggle"
                  aria-pressed={familyFriendly}
                  onClick={() => setFamilyFriendly((v) => !v)}
                >
                  <span className="switch" />
                  Family friendly
                </button>
                <span className="divider" />
                {GENRES.map((g) => (
                  <button
                    key={g}
                    className={`chip${genre === g ? ' active' : ''}`}
                    onClick={() => setGenre(genre === g ? '' : g)}
                    aria-pressed={genre === g}
                  >
                    {g}
                  </button>
                ))}
                <input
                  className="genre-input"
                  value={customGenre}
                  onChange={(e) => setGenre(e.target.value)}
                  placeholder="+ Other genre"
                  aria-label="Custom genre filter"
                />
              </div>
            </div>
            <div className="hint">
              <kbd>Enter</kbd> to send · <kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line
            </div>
          </div>
        </footer>
      </div>
    </>
  );
}
