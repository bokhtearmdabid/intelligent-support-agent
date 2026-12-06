import { useEffect, useRef } from "react";

function SourceChips({ sources }) {
  if (!sources?.length) return null;
  return (
    <ul className="sources" aria-label="Sources">
      {sources.map((source, index) => (
        <li key={`${source.document}-${source.section}-${index}`}>
          {source.document}
          {source.section ? ` › ${source.section}` : ""}
        </li>
      ))}
    </ul>
  );
}

export default function MessageList({ messages, sending, slow, loading }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages.length, sending]);

  return (
    <div className="messages" role="log" aria-live="polite" aria-label="Conversation">
      {loading && <p className="muted" role="status">Loading conversation…</p>}
      {!loading && messages.length === 0 && !sending && (
        <p className="empty">Ask about your orders, delivery, payments or returns.</p>
      )}

      {messages.map((message, index) => (
        <div key={index} className={`row ${message.role}`}>
          <div className={`bubble ${message.role}`}>
            <span className="sr-only">{message.role === "user" ? "You said:" : "Aria said:"}</span>
            {/* শুধু plain text: React নিজে escape করে। dangerouslySetInnerHTML কখনো নয় */}
            <p className="text">{message.content}</p>
            {message.role === "assistant" && <SourceChips sources={message.sources} />}
          </div>
        </div>
      ))}

      {sending && (
        <div className="row assistant">
          <div className="bubble assistant typing" role="status" aria-label="Aria is typing">
            <span className="dots" aria-hidden="true"><i /><i /><i /></span>
            {slow && <span className="slow">Still working on it…</span>}
          </div>
        </div>
      )}
      <div ref={endRef} />
    </div>
  );
}