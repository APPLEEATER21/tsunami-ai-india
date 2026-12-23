import os, sys, re
os.environ["DISABLE_SCHEDULER"] = "1"
os.environ.setdefault("ADMIN_PASSWORD", "test-password-123")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.app import app

app.config["TESTING"] = True


def _login(client, next_path=""):
    r = client.get("/admin/login" + (f"?next={next_path}" if next_path else ""))
    m = re.search(rb'name="csrf_token" value="([^"]+)"', r.data)
    assert m
    token = m.group(1).decode()
    r = client.post("/admin/login" + (f"?next={next_path}" if next_path else ""),
                    data={"username": "admin", "password": "test-password-123",
                          "csrf_token": token})
    return r, client


def test_headers():
    c = app.test_client()
    r = c.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "Content-Security-Policy" in r.headers


def test_admin_requires_login():
    c = app.test_client()
    r = c.get("/admin")
    assert r.status_code == 302
    assert "/admin/login" in r.headers["Location"]


def test_csrf_blocks_post():
    c = app.test_client()
    r = c.post("/predict", data={"mag": 7, "depth": 10, "lat": 3, "lon": 95, "month": 1})
    assert r.status_code == 403


def test_invalid_input():
    c = app.test_client()
    r = c.post("/api/predict", json={"mag": 999, "depth": 10, "lat": 3, "lon": 95})
    assert r.status_code == 400


def test_login_flow():
    c = app.test_client()
    r, c = _login(c)
    assert r.status_code == 302
    assert c.get("/admin").status_code == 200


def test_open_redirect_blocked():
    c = app.test_client()
    r, c = _login(c, "https://evil.example/phish")
    assert r.status_code == 302
    assert "evil.example" not in r.headers["Location"]


def test_admin_action_requires_csrf():
    c = app.test_client()
    _, c = _login(c)
    assert c.post("/admin/verify").status_code == 403


def test_error_page():
    c = app.test_client()
    r = c.get("/does-not-exist")
    assert r.status_code == 404
    assert b"Page not found" in r.data


if __name__ == "__main__":
    test_headers(); test_admin_requires_login(); test_csrf_blocks_post()
    test_invalid_input(); test_login_flow(); test_open_redirect_blocked()
    test_admin_action_requires_csrf(); test_error_page()
    print("security tests passed")
