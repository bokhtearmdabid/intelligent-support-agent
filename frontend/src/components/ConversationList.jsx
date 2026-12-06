const formatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export default function ConversationList({
  items, activeId, onSelect, onLoadMore, hasMore, loading, error, disabled,
}) {
  return (
    <nav className="conversations" aria-label="Your conversations">
      {loading && <p className="muted" role="status">Loading…</p>}
      {error && <p className="muted" role="alert">{error}</p>}
      {!loading && !error && items.length === 0 && <p className="muted">No conversations yet.</p>}

      <ul>
        {items.map((item) => {
          const active = item.conversation_id === activeId;
          return (
            <li key={item.conversation_id}>
              <button
                type="button"
                className={active ? "conv active" : "conv"}
                aria-current={active ? "true" : undefined}
                disabled={disabled}
                onClick={() => onSelect(item.conversation_id)}
              >
                <span className="conv-title">{item.title || "New conversation"}</span>
                <span className="conv-date">{formatter.format(new Date(item.updated_at))}</span>
              </button>
            </li>
          );
        })}
      </ul>

      {hasMore && (
        <button type="button" className="link" onClick={onLoadMore} disabled={disabled}>
          Load more
        </button>
      )}
    </nav>
  );
}