const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export class ApiError extends Error {
  /** kind: "http" | "network" | "timeout" */
  constructor(status, data = null, kind = "http") {
    super(`API error ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
    this.kind = kind;
  }
}

export function getCookie(name) {
  const prefix = `${name}=`;
  const entry = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : "";
}

export function isAuthError(error) {
  if (!(error instanceof ApiError)) return false;
  if (error.status === 401) return true;
  if (error.status !== 403) return false;
  // 403 দুই রকম: সেশন শেষ, অথবা "অনুমতি নেই" (staff-এর নিজের অনুরোধ, customer-এর staff API)।
  // দ্বিতীয়টায় logout করা ভুল
  const code = error.data?.code;
  const detail = typeof error.data?.detail === "string" ? error.data.detail : "";
  return !(code === "not_allowed" || /permission/i.test(detail));
}

function firstMessage(data) {
  if (!data || typeof data !== "object") return "";
  if (typeof data.detail === "string") return data.detail;
  for (const value of Object.values(data)) {
    if (Array.isArray(value) && typeof value[0] === "string") return value[0];
    if (typeof value === "string") return value;
  }
  return "";
}

/** ব্যবহারকারীকে দেখানোর বার্তা। সার্ভারের কাঁচা ত্রুটি নয়, শুধু আমাদের নিয়ন্ত্রিত ক্ষেত্রে সার্ভারের বার্তা। */
export function describeError(error) {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  if (error.kind === "network") return "Cannot reach the server. Check your connection and try again.";
  if (error.kind === "timeout") return "The assistant is taking too long to answer. Please try again.";
  switch (error.status) {
    case 400:
    case 409:
    case 429:
    case 503:
      return firstMessage(error.data) || "Please try again in a moment.";
    case 401:
      return "Your session has expired. Please log in again.";
    case 403:
      return isAuthError(error)
        ? "Your session has expired. Please log in again."
        : firstMessage(error.data) || "You are not allowed to do that.";
    case 404:
      return "That item was not found.";
    default:
      return "The server had a problem. Please try again.";
  }
}

/** সার্ভারের দেওয়া URL-কে same-origin পথে রূপান্তর (বাইরের host কখনো নয়) */
export function toLocalPath(url) {
  const parsed = new URL(url, window.location.origin);
  return parsed.pathname + parsed.search;
}

async function parseJson(response) {
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function csrfToken() {
  let token = getCookie("csrftoken");
  if (!token) {
    try {
      await fetch("/api/auth/csrf/", { credentials: "same-origin" });
    } catch {
      throw new ApiError(0, null, "network");
    }
    token = getCookie("csrftoken");
  }
  return token;
}

export async function request(path, { method = "GET", body, signal, timeoutMs = 30000 } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (UNSAFE_METHODS.has(method)) {
    const token = await csrfToken();
    if (token) headers["X-CSRFToken"] = token;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", () => controller.abort(), { once: true });
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      signal: controller.signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw error; // কম্পোনেন্ট নিজে বাতিল করেছে: ত্রুটি নয়
    throw new ApiError(0, null, controller.signal.aborted ? "timeout" : "network");
  } finally {
    clearTimeout(timer);
  }

  const data = await parseJson(response);
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
}

export const api = {
  csrf: () => request("/api/auth/csrf/"),
  me: () => request("/api/auth/me/"),
  login: (email, password) =>
    request("/api/auth/login/", { method: "POST", body: { email, password } }),
  register: (fields) => request("/api/auth/register/", { method: "POST", body: fields }),
  logout: () => request("/api/auth/logout/", { method: "POST" }),
  conversations: (path = "/api/chat/conversations/", signal) => request(path, { signal }),
  conversation: (id, signal) =>
    request(`/api/chat/conversations/${encodeURIComponent(id)}/`, { signal }),
  sendMessage: (message, conversationId) =>
    request("/api/chat/", {
      method: "POST",
      timeoutMs: 150000,
      body: conversationId ? { message, conversation_id: conversationId } : { message },}),
  refundRequests: (status, path, signal) =>
    request(path ?? `/api/staff/refund-requests/?status=${encodeURIComponent(status)}`, { signal }),
  refundRequest: (id, signal) =>
    request(`/api/staff/refund-requests/${encodeURIComponent(id)}/`, { signal }),
  decideRefund: (id, decision, note) =>
    request(`/api/staff/refund-requests/${encodeURIComponent(id)}/decision/`, {
      method: "POST",
      timeoutMs: 120000, // NOTIFY_INLINE চালু থাকলে LLM-এর সময় লাগে
      body: { decision, note },
    }),  
};