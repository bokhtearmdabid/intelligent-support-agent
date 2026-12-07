import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError, describeError, getCookie, isAuthError, request, toLocalPath,
} from "./api.js";

const fake = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
const clearCookie = (name) => { document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT`; };

beforeEach(() => {
  clearCookie("csrftoken");
  vi.stubGlobal("fetch", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("getCookie", () => {
  it("reads a cookie and returns an empty string when missing", () => {
    document.cookie = "csrftoken=abc123";
    expect(getCookie("csrftoken")).toBe("abc123");
    expect(getCookie("nope")).toBe("");
  });
});

describe("request", () => {
  it("does not send a CSRF header on GET", async () => {
    fetch.mockResolvedValue(fake({ ok: true }));
    await request("/api/orders/");
    const [path, options] = fetch.mock.calls[0];
    expect(path).toBe("/api/orders/");
    expect(options.credentials).toBe("same-origin");
    expect(options.headers["X-CSRFToken"]).toBeUndefined();
  });

  it("sends the CSRF cookie as a header on POST, with a JSON body", async () => {
    document.cookie = "csrftoken=tok123";
    fetch.mockResolvedValue(fake({ ok: true }, 201));
    await request("/api/chat/", { method: "POST", body: { message: "hi" } });
    const [, options] = fetch.mock.calls[0];
    expect(options.headers["X-CSRFToken"]).toBe("tok123");
    expect(options.headers["Content-Type"]).toBe("application/json");
    expect(options.body).toBe(JSON.stringify({ message: "hi" }));
  });

  it("fetches a CSRF cookie first when none exists", async () => {
    fetch.mockImplementation(async (path) => {
      if (path === "/api/auth/csrf/") document.cookie = "csrftoken=fresh";
      return fake({ ok: true });
    });
    await request("/api/auth/logout/", { method: "POST" });
    expect(fetch.mock.calls[0][0]).toBe("/api/auth/csrf/");
    expect(fetch.mock.calls[1][1].headers["X-CSRFToken"]).toBe("fresh");
  });

  it("returns null for 204 and throws ApiError with status and data otherwise", async () => {
    fetch.mockResolvedValueOnce(fake(null, 204));
    await expect(request("/x")).resolves.toBeNull();
    fetch.mockResolvedValueOnce(fake({ detail: "nope" }, 429));
    await expect(request("/x")).rejects.toMatchObject({ status: 429, data: { detail: "nope" } });
  });

  it("maps a failed fetch to a network error", async () => {
    fetch.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(request("/x")).rejects.toMatchObject({ kind: "network", status: 0 });
  });

  it("maps a slow response to a timeout error", async () => {
    vi.useFakeTimers();
    fetch.mockImplementation((_path, { signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    }));
    const outcome = expect(request("/x", { timeoutMs: 1000 })).rejects.toMatchObject({ kind: "timeout" });
    await vi.advanceTimersByTimeAsync(1000);
    await outcome;
  });

  it("lets a caller-initiated abort through untouched", async () => {
    fetch.mockImplementation((_path, { signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    }));
    const controller = new AbortController();
    const outcome = expect(request("/x", { signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" });
    controller.abort();
    await outcome;
  });
});

describe("describeError", () => {
  it("shows our own messages for 400, 429 and 503", () => {
    expect(describeError(new ApiError(400, { email: ["Already exists."] }))).toBe("Already exists.");
    expect(describeError(new ApiError(400, { detail: "Invalid email or password." }))).toBe("Invalid email or password.");
    expect(describeError(new ApiError(429, { detail: "Daily usage limit reached." }))).toBe("Daily usage limit reached.");
    expect(describeError(new ApiError(503, { detail: "Temporarily unavailable." }))).toBe("Temporarily unavailable.");
  });

  it("never shows raw server errors", () => {
    const text = describeError(new ApiError(500, { detail: "Traceback: secret db host" }));
    expect(text).not.toMatch(/secret/);
    expect(text).toMatch(/server had a problem/i);
  });

  it("explains network, timeout and expired sessions", () => {
    expect(describeError(new ApiError(0, null, "network"))).toMatch(/cannot reach/i);
    expect(describeError(new ApiError(0, null, "timeout"))).toMatch(/too long/i);
    expect(describeError(new ApiError(403, null))).toMatch(/session has expired/i);
    expect(describeError(new Error("boom"))).toMatch(/something went wrong/i);
  });

  it("recognises authentication errors", () => {
    expect(isAuthError(new ApiError(401))).toBe(true);
    expect(isAuthError(new ApiError(403))).toBe(true);
    expect(isAuthError(new ApiError(404))).toBe(false);
  });
});

describe("toLocalPath", () => {
  it("keeps only the path and query, whatever host the server returned", () => {
    expect(toLocalPath("http://evil.example/api/chat/conversations/?page=2")).toBe("/api/chat/conversations/?page=2");
    expect(toLocalPath("/api/x/?a=1")).toBe("/api/x/?a=1");
  });
});

describe("403 is not always an expired session", () => {
  it("treats 'not allowed' and permission errors as real answers, not logouts", () => {
    const own = new ApiError(403, { detail: "You cannot decide your own request.", code: "not_allowed" });
    const perm = new ApiError(403, { detail: "You do not have permission to perform this action." });
    expect(isAuthError(own)).toBe(false);
    expect(isAuthError(perm)).toBe(false);
    expect(describeError(own)).toBe("You cannot decide your own request.");
    expect(describeError(perm)).toMatch(/permission/i);
  });

  it("still treats missing credentials and CSRF failures as an expired session", () => {
    expect(isAuthError(new ApiError(403, { detail: "Authentication credentials were not provided." }))).toBe(true);
    expect(isAuthError(new ApiError(403, { detail: "CSRF Failed: CSRF token missing." }))).toBe(true);
    expect(isAuthError(new ApiError(403, null))).toBe(true);
  });

  it("shows our own message for 409 conflicts", () => {
    const conflict = new ApiError(409, { detail: "This request has already been decided.", code: "already_decided" });
    expect(describeError(conflict)).toBe("This request has already been decided.");
  });
});