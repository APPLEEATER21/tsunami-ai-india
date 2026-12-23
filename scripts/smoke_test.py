"""End-to-end smoke test for the running app.

Usage: python scripts/smoke_test.py [base_url]
"""

import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
parsed = urllib.parse.urlparse(BASE)
if parsed.scheme not in ("http", "https"):
    raise SystemExit("base URL must be http(s)")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PUBLIC = ["/", "/predict", "/dashboard", "/monitor", "/performance",
          "/history", "/zones", "/about", "/health", "/admin",
          "/admin/login", "/api/sources", "/api/recent", "/api/model", "/nonexistent"]


def wait_up(timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(BASE + "/health", timeout=2)  # nosec B310 - base URL validated
            return True
        except Exception:
            time.sleep(1)
    return False


def wait_warm(timeout=120):
    """Wait for the scheduler's first multi-source scan (cold start ~20s)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            data = json.loads(urllib.request.urlopen(BASE + "/health", timeout=5).read())  # nosec B310
            if data.get("live_scored_events") and {"USGS", "EMSC", "GDACS",
                                                   "NOAA tsunami.gov"} <= set(data.get("sources") or {}):
                return True
        except Exception:  # nosec B110 - warm-up poll; retry until timeout
            pass
        time.sleep(3)
    return False


def main():
    if not wait_up():
        raise SystemExit("server did not start")
    if not wait_warm():
        print("WARN sources still warming up; source checks may fail")
    failures = []

    for path in PUBLIC:
        t0 = time.time()
        try:
            r = urllib.request.urlopen(BASE + path, timeout=60)  # nosec B310 - base URL validated
            body = r.read()
            ok = r.status == 200 or (path == "/nonexistent" and r.status == 404)
            detail = f"{r.status} {round(time.time()-t0, 2)}s {len(body)}b"
            if path == "/nonexistent":
                # urllib raises for 404; handled below
                ok = False
            if path == "/api/sources":
                data = json.loads(body)
                ok = ok and {"USGS", "EMSC", "GDACS", "NOAA tsunami.gov"} <= set(data)
            if path == "/api/model":
                data = json.loads(body)
                ok = ok and data.get("algorithm") == "voting" and data.get("calibrated") is True
        except urllib.error.HTTPError as e:
            if path == "/nonexistent" and e.code == 404:
                ok, detail = True, "404"
            else:
                ok, detail = False, f"HTTP {e.code}"
        except Exception as e:
            ok, detail = False, str(e)
        print(("PASS " if ok else "FAIL ") + path + " " + detail)
        if not ok:
            failures.append(path)

    # login + admin
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    html = op.open(BASE + "/admin/login", timeout=30).read().decode()
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if not m:
        failures.append("login form token")
        print("FAIL login form token")
    else:
        data = urllib.parse.urlencode({
            "username": "admin", "password": ADMIN_PASSWORD,
            "csrf_token": m.group(1),
        }).encode()
        r = op.open(BASE + "/admin/login", data=data, timeout=30)
        admin_resp = op.open(BASE + "/admin", timeout=30)
        page = admin_resp.read().decode()
        ok = r.status == 200 and "Admin Dashboard" in page and \
            all(s in page for s in ("USGS", "EMSC", "GDACS", "NOAA tsunami.gov")) and \
            admin_resp.headers.get("Cache-Control") == "no-store"
        print(("PASS " if ok else "FAIL ") + "admin login + dashboard")
        if not ok:
            failures.append("admin login")

        tok = re.search(r"X-CSRF-Token':'([^']+)'", page)
        if not tok:
            print("FAIL admin csrf token")
            failures.append("admin csrf")
        else:
            actions = ("/admin/verify",)
            if os.environ.get("SMOKE_HEAVY") == "1":
                actions = ("/admin/sync", "/admin/verify", "/admin/retrain")
            for action in actions:
                req = urllib.request.Request(BASE + action, data=b"", method="POST",
                                             headers={"X-CSRF-Token": tok.group(1)})
                t0 = time.time()
                try:
                    r = op.open(req, timeout=120)
                    body = r.read().decode()
                    ok = r.status == 200 and "error" not in body.lower()
                    print(("PASS " if ok else "FAIL ") + action +
                          f" {r.status} {round(time.time()-t0, 2)}s {body[:100]}")
                    if not ok:
                        failures.append(action)
                except Exception as e:
                    print("FAIL " + action + " " + str(e))
                    failures.append(action)

            # CSRF must be required
            req = urllib.request.Request(BASE + "/admin/sync", data=b"", method="POST")
            try:
                op.open(req, timeout=30)
                print("FAIL csrf guard (sync accepted without token)")
                failures.append("csrf guard")
            except urllib.error.HTTPError as e:
                ok = e.code == 403
                print(("PASS " if ok else "FAIL ") + f"csrf guard {e.code}")
                if not ok:
                    failures.append("csrf guard")

    print("\nRESULT:", "ALL PASS" if not failures else "FAILURES: " + ", ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
