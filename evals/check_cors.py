"""Check which origins the RUNNING backend allows. Run once on the old main.py and once on the new.

  uvicorn app.main:app --port 8000        # (however you normally start it)
  python evals/check_cors.py                                  # new config reads EXTENSION_ID from your env/.env
  python evals/check_cors.py --extension-id <your-extension-id>

A web page can only READ a response if the server echoes its Origin (or *) in
Access-Control-Allow-Origin. PASS = evil site not allowed, your extension allowed.
"""
import argparse
import os
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base-url", default="https://helium-6cnm.onrender.com")
ap.add_argument("--extension-id", default=os.getenv("EXTENSION_ID"))
args = ap.parse_args()


def allow_origin(origin, method="GET", preflight=False):
    headers = {"Origin": origin}
    if preflight:
        headers["Access-Control-Request-Method"] = method
        headers["Access-Control-Request-Headers"] = "content-type"
    req = urllib.request.Request(f"{args.base_url}/history?url=https%3A%2F%2Fexample.com",
                                 method="OPTIONS" if preflight else method, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as e:  # 400 on a rejected preflight still carries headers
        resp = e
    return resp.headers.get("access-control-allow-origin")


checks = [("https://evil.example", False)]
if args.extension_id:
    checks.append((f"chrome-extension://{args.extension_id}", True))

failed = False
print(f"{'origin':<58}{'request':<18}{'Access-Control-Allow-Origin':<66}result")
for origin, should_allow in checks:
    for label, kwargs in (("GET /history", {}), ("preflight DELETE", {"method": "DELETE", "preflight": True})):
        header = allow_origin(origin, **kwargs)
        allowed = header in ("*", origin)
        ok = allowed == should_allow
        failed |= not ok
        print(f"{origin:<58}{label:<18}{str(header):<66}{'PASS' if ok else 'FAIL'}")
raise SystemExit(1 if failed else 0)