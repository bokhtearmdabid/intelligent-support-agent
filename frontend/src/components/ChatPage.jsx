import { useCallback, useEffect, useRef, useState } from "react";
import { api, describeError, isAuthError, toLocalPath } from "../api.js";
import { useAuth } from "../useAuth.js";
import { navigate } from "../router.js";
import Composer from "./Composer.jsx";
import ConversationList from "./ConversationList.jsx";
import MessageList from "./MessageList.jsx";
import RefundPanel from "./RefundPanel.jsx";
import { isStaff } from "../roles.js";

const POLL_MS = 8000;
const SLOW_AFTER_MS = 12000;

export default function ChatPage({ conversationId }) {
  const { user, logout, expire } = useAuth();
  const [list, setList] = useState({ items: [], next: null, loading: true, error: "" });
  const [messages, setMessages] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [slow, setSlow] = useState(false);
  const [error, setError] = useState("");
  const loadedId = useRef(null); // এই মুহূর্তে পর্দায় কোন কথোপকথন
  const sendingRef = useRef(false);

  const fail = useCallback(
    (err) => {
      if (isAuthError(err)) expire(); // সেশন শেষ: login পাতায়
      else setError(describeError(err));
    },
    [expire],
  );

  // ---------- বাম পাশের তালিকা ----------
  const loadList = useCallback(
    async (path, signal) => {
      try {
        const page = await api.conversations(path, signal);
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
    const controller = new AbortController();
    loadList(undefined, controller.signal);
    return () => controller.abort();
  }, [loadList]);

  // ---------- URL বদলালে কথোপকথন লোড ----------
  useEffect(() => {
    if (!conversationId) {
      loadedId.current = null;
      setMessages([]);
      setRefunds([]);
      setError("");
      return undefined;
    }
    if (loadedId.current === conversationId) return undefined; // এইমাত্র পাঠানো: ইতিমধ্যে পর্দায় আছে

    const controller = new AbortController();
    setMessages([]);
    setRefunds([]);
    setError("");
    setLoadingConversation(true);
    api
      .conversation(conversationId, controller.signal)
      .then((data) => {
        loadedId.current = conversationId;
        setMessages(data.messages);
        setRefunds(data.refund_requests ?? []);
      })
      .catch((err) => {
        if (err.name !== "AbortError") fail(err);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingConversation(false);
      });
    return () => controller.abort();
  }, [conversationId, fail]);

  // ---------- অপেক্ষমাণ refund থাকলে ৮ সেকেন্ডে হালনাগাদ ----------
  const hasPending = refunds.some((refund) => refund.status === "pending");
  useEffect(() => {
    if (!hasPending || !conversationId) return undefined;
    const timer = setInterval(async () => {
      if (sendingRef.current) return;
      try {
        const data = await api.conversation(conversationId);
        if (loadedId.current !== conversationId || sendingRef.current) return;
        setMessages(data.messages);
        setRefunds(data.refund_requests ?? []);
      } catch (err) {
        if (isAuthError(err)) expire();
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [hasPending, conversationId, expire]);

  // ---------- "ধীর হচ্ছে" ইঙ্গিত ----------
  useEffect(() => {
    if (!sending) {
      setSlow(false);
      return undefined;
    }
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, [sending]);

  // ---------- বার্তা পাঠানো ----------
  async function handleSend() {
    const text = draft.trim();
    if (!text || sendingRef.current) return;

    sendingRef.current = true;
    setSending(true);
    setError("");
    setDraft("");
    setMessages((prev) => [
      ...prev,
      { role: "user", content: text, created_at: new Date().toISOString() },
    ]);

    try {
      const data = await api.sendMessage(text, conversationId);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply,
          created_at: new Date().toISOString(),
          sources: data.sources ?? [],
        },
      ]);
      loadedId.current = data.conversation_id;
      if (data.conversation_id !== conversationId) navigate(`/chat/${data.conversation_id}`);

      if (data.pending_request) {
        // refund-অনুরোধের অবস্থা আনা (banner ও polling শুরু হবে)
        api
          .conversation(data.conversation_id)
          .then((detail) => {
            if (loadedId.current === data.conversation_id) setRefunds(detail.refund_requests ?? []);
          })
          .catch(() => {});
      }
      loadList();
    } catch (err) {
      setMessages((prev) => prev.slice(0, -1)); // optimistic বার্তা সরাও
      setDraft(text); // লেখা ফেরত দাও
      fail(err);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <header>
          <h1>ShopEase Support</h1>
          <p className="who">{user.email}</p>
        </header>
        <button type="button" className="primary" disabled={sending} onClick={() => navigate("/chat")}>
          New chat
        </button>
        {isStaff(user) && <a className="link" href="#/staff">Staff queue</a>}
        <ConversationList
          items={list.items}
          activeId={conversationId}
          loading={list.loading}
          error={list.error}
          hasMore={Boolean(list.next)}
          disabled={sending}
          onSelect={(id) => navigate(`/chat/${id}`)}
          onLoadMore={() => list.next && loadList(list.next)}
        />
        <button type="button" className="link" onClick={logout}>Log out</button>
      </aside>

      <main className="chat">
        {error && <div role="alert" className="alert">{error}</div>}
        <RefundPanel refunds={refunds} />
        <MessageList messages={messages} sending={sending} slow={slow} loading={loadingConversation} />
        <Composer
          value={draft}
          onChange={setDraft}
          onSubmit={handleSend}
          disabled={sending || loadingConversation}
        />
      </main>
    </div>
  );
}