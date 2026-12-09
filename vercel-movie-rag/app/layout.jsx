export const metadata = {
  title: 'Movie RAG Chatbot',
  description: 'AI-powered movie recommendations using Databricks RAG',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, fontFamily: 'system-ui, -apple-system, sans-serif' }}>
        {children}
      </body>
    </html>
  );
}