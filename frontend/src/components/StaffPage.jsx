import { useCallback, useEffect, useState } from "react";
import { api, describeError, isAuthError, toLocalPath } from "../api.js";
import { useAuth } from "../useAuth.js";
import { navigate } from "../router.js";
import RefundDetail from "./RefundDetail.jsx";

const TABS = [
  { status: "pending", label: "Pending" },
  { status: "approved", label: "Approved" },
  { status: "rejected", label: "Rejected" },
];
const REFRESH_MS = 20000;
const formatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export default function StaffPage({ requestId }) {
  const { user, logout, expire } = useAuth();
  const [tab, setTab] = useState("pending");
  const [list, setList] = useState({ items: [], next: null, loading: true, error: "" });
  const [detail, setDetail] = useState({ item: null, loading: false, error: "" });

  const loadList = useCallback(
    async (status, path, signal) => {
      try {
        const page = await api.refundRequests(status, path, signal);
        setList((prev) => ({
          items: path ? [...prev.items, ...page.results] : page.results,
          next: page.next ? toLocalPath(page.next) : null,
          loading: false,
          error: "",
        }));
      } catch (err) {
        if (err.name === "AbortError") return;
        if (isAuthError(err)) {
          expire();
          return;
        }
        setList((prev) => ({ ...prev, loading: false, error: describeError(err) }));
      }
    },
    [expire],
  );

  useEffect(() => {
    setList({ items: [], next: null, loading: true, error: "" });
    const controller = new AbortController();
    loadList(tab, undefined, controller.signal);
    return () => controller.abort();
  }, [tab, loadList]);

  // নতুন অনুরোধ এলে জানতে: শুধু "Pending" ট্যাবে, শুধু ট্যাব দৃশ্যমান থাকলে
  useEffect(() => {
    if (tab !== "pending") return undefined;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") loadList("pending");
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [tab, loadList]);

  useEffect(() => {
    if (!requestId) {
      setDetail({ item: null, loading: false, error: "" });
      return undefined;
    }
    const controller = new AbortController();
    setDetail({ item: null, loading: true, error: "" });
    api
      .refundRequest(requestId, controller.signal)
      .then((item) => setDetail({ item, loading: false, error: "" }))
      .catch((err) => {
        if (err.name === "AbortError") return;
        if (isAuthError(err)) {
          expire();
          return;
        }
        setDetail({ item: null, loading: false, error: describeError(err) });
      });
    return () => controller.abort();
  }, [requestId, expire]);

  function handleDecided(updated) {
    setDetail({ item: updated, loading: false, error: "" });
    loadList(tab);
  }

  return (
    <div className="staff">
      <header className="staff-header">
        <h1>Support queue</h1>
        <nav aria-label="Staff navigation">
          <a href="#/chat">← Chat</a>
          <span className="who">{user.email}</span>
          <button type="button" className="link" onClick={logout}>Log out</button>
        </nav>
      </header>

      <div className="staff-body">
        <section className="queue" aria-label="Refund requests">
          <div role="group" aria-label="Filter by status" className="tabs">
            {TABS.map((item) => (
              <button
                key={item.status}
                type="button"
                aria-pressed={tab === item.status}
                className={tab === item.status ? "tab active" : "tab"}
                onClick={() => {
                  setTab(item.status);
                  navigate("/staff");
                }}
              >
                {item.label}
              </button>
            ))}
          </div>

          {list.loading && <p className="muted" role="status">Loading…</p>}
          {list.error && <div role="alert" className="alert">{list.error}</div>}
          {!list.loading && !list.error && list.items.length === 0 && (
            <p className="muted">No {tab} requests.</p>
          )}

          <ul>
            {list.items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={item.id === requestId ? "queue-item active" : "queue-item"}
                  aria-current={item.id === requestId ? "true" : undefined}
                  onClick={() => navigate(`/staff/${item.id}`)}
                >
                  <span className="conv-title">{item.order_number}</span>
                  <span className="muted">{item.customer_email}</span>
                  <span className="muted">
                    BDT {item.amount} · {formatter.format(new Date(item.created_at))}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          {list.next && (
            <button type="button" className="link" onClick={() => loadList(tab, list.next)}>
              Load more
            </button>
          )}
        </section>

        <section className="detail-pane" aria-live="polite">
          {!requestId && <p className="muted">Select a request to review it.</p>}
          {detail.loading && <p className="muted" role="status">Loading request…</p>}
          {detail.error && <div role="alert" className="alert">{detail.error}</div>}
          {detail.item && (
            <RefundDetail key={detail.item.id} item={detail.item} onDecided={handleDecided} />
          )}
        </section>
      </div>
    </div>
  );
}