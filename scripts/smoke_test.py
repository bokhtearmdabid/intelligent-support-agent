"""চলমান সার্ভারের নিরাপত্তা ও স্বাস্থ্য দ্রুত পরীক্ষা।

  python scripts/smoke_test.py --base http://127.0.0.1:8000
  python scripts/smoke_test.py --chat      # একটা আসল chat-ও (LLM খরচ হয়)
"""
import argparse
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="rahim@example.com")
    parser.add_argument("--password", default="Demo@12345")
    parser.add_argument("--chat", action="store_true")
    args = parser.parse_args()

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    failures = []

    def call(method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(args.base + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with opener.open(request, timeout=90) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def check(name, ok, detail=""):
        print(("PASS  " if ok else "FAIL  ") + name + (f"   ({detail})" if detail and not ok else ""))
        if not ok:
            failures.append(name)

    status, _ = call("GET", "/healthz/")
    check("liveness /healthz/ = 200", status == 200, status)
    status, _ = call("GET", "/readyz/")
    check("readiness /readyz/ = 200", status == 200, status)

    status, body = call("GET", "/definitely-not-a-page/")
    check("unknown URL is 404 and shows no debug page", status == 404 and "URLconf" not in body, status)

    status, _ = call("GET", "/api/orders/")
    check("anonymous cannot list orders", status in (401, 403), status)

    status, _ = call("POST", "/api/auth/login/", {"email": args.email, "password": args.password})
    check("login works", status == 200, status)

    status, body = call("GET", "/api/orders/")
    check("logged-in customer sees own orders", status == 200 and "results" in body, status)

    status, body = call("GET", "/api/orders/ORD-DEMO0004/")
    check("another customer's order is 404 (ownership)", status == 404, status)

    status, body = call("GET", "/api/staff/refund-requests/")
    check("customer cannot open the staff API", status == 403, status)

    if args.chat:
        token = next((c.value for c in jar if c.name == "csrftoken"), "")
        status, body = call("POST", "/api/chat/", {"message": "ঢাকার বাইরে ডেলিভারি চার্জ কত?"},
                            {"X-CSRFToken": token})
        check("chat answers", status == 201 and "reply" in body, f"{status} {body[:120]}")

    print(f"\n{len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()