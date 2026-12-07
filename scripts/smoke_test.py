"""চলমান সার্ভারের নিরাপত্তা ও স্বাস্থ্য দ্রুত পরীক্ষা (proxy-র মধ্য দিয়ে)।

  python scripts/smoke_test.py                  # http://127.0.0.1:8080
  python scripts/smoke_test.py --chat           # একটা আসল chat-ও (LLM খরচ হয়)
  python scripts/smoke_test.py --throttle       # সবশেষে চালান: এরপর ~১ মিনিট login বন্ধ থাকে
"""
import argparse
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8080")
    parser.add_argument("--email", default="rahim@example.com")
    parser.add_argument("--password", default="Demo@12345")
    parser.add_argument("--chat", action="store_true")
    parser.add_argument("--throttle", action="store_true")
    args = parser.parse_args()

    jar = http.cookiejar.CookieJar()
    session = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    anonymous = urllib.request.build_opener()
    failures = []

    def call(method, path, body=None, headers=None, opener=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(args.base + path, data=data, method=method)
        request.add_header("Accept", "application/json, text/html")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with (opener or session).open(request, timeout=90) as response:
                return response.status, response.read().decode("utf-8", "replace"), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace"), error.headers

    def check(name, ok, detail=""):
        print(("PASS  " if ok else "FAIL  ") + name + (f"   ({detail})" if detail and not ok else ""))
        if not ok:
            failures.append(name)

    # ---- স্বাস্থ্য ----
    status, _, _ = call("GET", "/healthz/")
    check("liveness /healthz/ = 200", status == 200, status)
    status, _, _ = call("GET", "/readyz/")
    check("readiness /readyz/ = 200", status == 200, status)

    # ---- SPA শেল ও header ----
    status, html, headers = call("GET", "/")
    csp = headers.get("Content-Security-Policy", "")
    check("SPA shell is served", status == 200 and "text/html" in headers.get("Content-Type", ""), status)
    check("shell has a strict CSP", "script-src 'self'" in csp and "frame-ancestors 'none'" in csp, csp[:80])
    check("shell is never cached", "no-cache" in headers.get("Cache-Control", ""))
    check("nosniff is set", headers.get("X-Content-Type-Options") == "nosniff")

    match = re.search(r'/assets/[^"\']+\.js', html)
    if match:
        status, _, headers = call("GET", match.group(0))
        check("built assets are cached long-term", status == 200 and "immutable" in headers.get("Cache-Control", ""), status)
    else:
        check("shell references a built JS asset", False)

    status, body, _ = call("GET", "/api/definitely-not-a-route/")
    check("unknown API route is a plain 404 (no debug page)", status == 404 and "URLconf" not in body, status)

    # ---- অ্যাক্সেস-নিয়ন্ত্রণ ----
    status, _, _ = call("GET", "/api/orders/")
    check("anonymous cannot list orders", status in (401, 403), status)

    status, _, _ = call("POST", "/api/auth/login/", {"email": args.email, "password": args.password})
    check("login works", status == 200, status)
    status, body, _ = call("GET", "/api/orders/")
    check("customer sees own orders", status == 200 and "results" in body, status)
    status, _, _ = call("GET", "/api/orders/ORD-DEMO0004/")
    check("another customer's order is 404 (ownership)", status == 404, status)
    status, _, _ = call("GET", "/api/staff/refund-requests/")
    check("customer cannot open the staff API", status == 403, status)

    if args.chat:
        token = next((c.value for c in jar if c.name == "csrftoken"), "")
        status, body, _ = call("POST", "/api/chat/", {"message": "ঢাকার বাইরে ডেলিভারি চার্জ কত?"},
                               {"X-CSRFToken": token})
        check("chat answers", status == 201 and "reply" in body, f"{status} {body[:120]}")

    # ---- সবশেষে: throttle ফাঁকি ----
    if args.throttle:
        codes = []
        for i in range(8):
            status, _, _ = call(
                "POST", "/api/auth/login/",
                {"email": args.email, "password": "wrong-password-xyz"},
                {"X-Forwarded-For": f"10.9.8.{i}"},          # প্রতিবার আলাদা ভুয়া IP
                opener=anonymous,
            )
            codes.append(status)
        check("login throttle cannot be bypassed with X-Forwarded-For", 429 in codes, codes)

    print(f"\n{len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()