'use client';

import { useState, useRef, useEffect } from 'react';

export default function Home() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [familyFriendly, setFamilyFriendly] = useState(false);
  const [genre, setGenre] = useState('');
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const sendMessage = async () => {
    if (!input.trim() || loading) return;

    const userMessage = { role: 'user', content: input };
    // send the last 6 turns as conversation history (persisted memory)
    const history = messages.slice(-6).map((m) => ({
      role: m.role === 'user' ? 'user' : 'assistant',
      content: m.content,
    }));
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setLoading(true);

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: input,
          sessionId: 'vercel-session',
          history,
          filters: { familyFriendly, genre },
        }),
      });

      const data = await response.json();

      // Defensive: if the answer arrives as a dict or JSON string, unpack it
      let answerText = data.answer || data.error || 'Sorry, I could not get a response.';
      let movies = Array.isArray(data.movies) ? data.movies : [];
      if (answerText && typeof answerText === 'object') {
        movies = Array.isArray(answerText.movies) ? answerText.movies : movies;
        answerText = answerText.answer || 'Sorry, I could not get a response.';
      } else if (
        typeof answerText === 'string' &&
        answerText.trim().startsWith('{')
      ) {
        try {
          const parsed = JSON.parse(answerText);
          if (parsed && parsed.answer) {
            answerText = parsed.answer;
            if (Array.isArray(parsed.movies)) movies = parsed.movies;
          }
        } catch (e) {
          // not valid JSON — display as plain text
        }
      }

      const aiMessage = {
        role: 'assistant',
        content: answerText,
        movies,
        source: data.source,
      };
      setMessages((prev) => [...prev, aiMessage]);
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: 'Connection error. Please try again.' },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const styles = {
    container: {
      display: 'flex',
      flexDirection: 'column',
      height: '100vh',
      maxWidth: '700px',
      margin: '0 auto',
      background: '#0d1117',
    },
    header: {
      padding: '20px',
      borderBottom: '1px solid #30363d',
      textAlign: 'center',
    },
    title: {
      fontSize: '22px',
      fontWeight: 'bold',
      color: '#58a6ff',
      margin: 0,
    },
    subtitle: {
      fontSize: '13px',
      color: '#8b949e',
      marginTop: '4px',
    },
    chatArea: {
      flex: 1,
      overflowY: 'auto',
      padding: '20px',
    },
    message: {
      marginBottom: '16px',
      maxWidth: '85%',
    },
    userMsg: {
      marginLeft: 'auto',
      background: '#1f6feb',
      color: '#fff',
      borderRadius: '12px 12px 4px 12px',
      padding: '12px 16px',
    },
    aiMsg: {
      marginRight: 'auto',
      background: '#161b22',
      color: '#c9d1d9',
      border: '1px solid #30363d',
      borderRadius: '12px 12px 12px 4px',
      padding: '12px 16px',
    },
    loadingDots: {
      display: 'inline-flex',
      gap: '4px',
      alignItems: 'center',
    },
    inputArea: {
      display: 'flex',
      gap: '10px',
      padding: '16px 20px',
      borderTop: '1px solid #30363d',
    },
    input: {
      flex: 1,
      padding: '12px 16px',
      borderRadius: '8px',
      border: '1px solid #30363d',
      background: '#0d1117',
      color: '#c9d1d9',
      fontSize: '15px',
      outline: 'none',
    },
    button: {
      padding: '12px 24px',
      borderRadius: '8px',
      border: 'none',
      background: loading ? '#30363d' : '#238636',
      color: '#fff',
      fontSize: '15px',
      fontWeight: 'bold',
      cursor: loading ? 'not-allowed' : 'pointer',
    },
    suggestedQuestions: {
      display: 'flex',
      flexWrap: 'wrap',
      gap: '8px',
      justifyContent: 'center',
      marginTop: '10px',
    },
    suggestionChip: {
      padding: '8px 14px',
      borderRadius: '16px',
      background: '#161b22',
      border: '1px solid #30363d',
      color: '#58a6ff',
      fontSize: '13px',
      cursor: 'pointer',
    },
    controls: {
      display: 'flex',
      alignItems: 'center',
      gap: '12px',
      padding: '10px 20px 0 20px',
      flexWrap: 'wrap',
    },
    checkboxLabel: {
      color: '#8b949e',
      fontSize: '13px',
      display: 'flex',
      alignItems: 'center',
      cursor: 'pointer',
    },
    genreInput: {
      padding: '6px 12px',
      borderRadius: '8px',
      border: '1px solid #30363d',
      background: '#0d1117',
      color: '#c9d1d9',
      fontSize: '13px',
      outline: 'none',
      flex: 1,
      maxWidth: '220px',
    },
    cards: {
      display: 'flex',
      flexWrap: 'wrap',
      gap: '8px',
      marginTop: '10px',
    },
    card: {
      background: '#0d1117',
      border: '1px solid #58a6ff',
      borderRadius: '8px',
      padding: '8px 12px',
      minWidth: '140px',
    },
    cardTitle: {
      color: '#58a6ff',
      fontSize: '14px',
      fontWeight: 'bold',
    },
    cardGenre: {
      color: '#8b949e',
      fontSize: '12px',
      marginTop: '2px',
    },
    cardWhy: {
      color: '#c9d1d9',
      fontSize: '12px',
      marginTop: '4px',
    },
  };

  const suggestions = [
    'Recommend a good action movie',
    'What are some funny comedies?',
    'Suggest a sci-fi movie with great visuals',
    'Any good horror movies?',
  ];

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <h1 style={styles.title}>Movie RAG Chatbot</h1>
        <div style={styles.subtitle}>AI-powered movie recommendations from your Databricks RAG pipeline</div>
      </div>

      <div style={styles.chatArea}>
        {messages.length === 0 && (
          <div style={{ textAlign: 'center', marginTop: '40px' }}>
            <p style={{ color: '#8b949e', fontSize: '15px' }}>
              Ask me for movie recommendations! Try one of these:
            </p>
            <div style={styles.suggestedQuestions}>
              {suggestions.map((q, i) => (
                <button
                  key={i}
                  style={styles.suggestionChip}
                  onClick={() => setInput(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg, i) => (
          <div
            key={i}
            style={{
              ...styles.message,
              ...(msg.role === 'user' ? styles.userMsg : styles.aiMsg),
            }}
          >
            {msg.content}
            {msg.role === 'assistant' && msg.movies && msg.movies.length > 0 && (
              <div style={styles.cards}>
                {msg.movies.map((mv, j) => (
                  <div key={j} style={styles.card}>
                    <div style={styles.cardTitle}>{mv.title}</div>
                    {mv.genre ? <div style={styles.cardGenre}>{mv.genre}</div> : null}
                    {mv.why ? <div style={styles.cardWhy}>{mv.why}</div> : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div style={{ ...styles.message, ...styles.aiMsg }}>
            <div style={styles.loadingDots}>
              <span>Thinking</span>
              <span className="dot" style={{ animation: 'blink 1.4s infinite' }}>.</span>
              <span className="dot" style={{ animation: 'blink 1.4s infinite 0.2s' }}>.</span>
              <span className="dot" style={{ animation: 'blink 1.4s infinite 0.4s' }}>.</span>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <div style={styles.controls}>
        <label style={styles.checkboxLabel}>
          <input
            type="checkbox"
            checked={familyFriendly}
            onChange={(e) => setFamilyFriendly(e.target.checked)}
            style={{ marginRight: '6px' }}
          />
          Family friendly only
        </label>
        <input
          type="text"
          style={styles.genreInput}
          value={genre}
          onChange={(e) => setGenre(e.target.value)}
          placeholder="Genre filter (e.g. comedy)"
        />
      </div>

      <div style={styles.inputArea}>
        <input
          type="text"
          style={styles.input}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask for a movie recommendation..."
          disabled={loading}
        />
        <button style={styles.button} onClick={sendMessage} disabled={loading}>
          {loading ? 'Sending...' : 'Send'}
        </button>
      </div>

      <style>{`
        @keyframes blink {
          0%, 100% { opacity: 0.2; }
          50% { opacity: 1; }
        }
        *:focus { outline: none; }
      `}</style>
    </div>
  );
}