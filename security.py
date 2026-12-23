"""Security hardening: headers, rate limiting, CSRF, admin auth, validation."""

import os
import time
import hmac
import secrets
import functools
from collections import defaultdict, deque
from threading import Lock

from flask import request, session, redirect, url_for, abort, jsonify
from werkzeug.security import check_password_hash, generate_password_hash


# ---------- configuration ----------
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
FORCE_HTTPS = os.environ.get("FORCE_HTTPS", "0") == "1"

# Fail closed: never ship a fixed default credential.
# In local dev a random one-time password is printed; in production the admin
# stays locked until ADMIN_PASSWORD_HASH / ADMIN_PASSWORD is configured.
if not ADMIN_PASSWORD and not ADMIN_PASSWORD_HASH:
    ADMIN_PASSWORD = secrets.token_urlsafe(16)
    if not FORCE_HTTPS:
        print("[security] No admin password configured. One-time dev password: " + ADMIN_PASSWORD)


def password_ok(username, password):
    if not hmac.compare_digest(username or "", ADMIN_USERNAME):
        return False
    if ADMIN_PASSWORD_HASH:
        try:
            return check_password_hash(ADMIN_PASSWORD_HASH, password or "")
        except Exception:
            return False
    return hmac.compare_digest(password or "", ADMIN_PASSWORD)


# ---------- rate limiting (in-memory; use Redis for multi-instance) ----------
_lock = Lock()
_hits = defaultdict(deque)


TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"


def _client_ip():
    # only trust X-Forwarded-For when explicitly behind a trusted proxy
    if TRUST_PROXY:
        fwd = request.headers.get("X-Forwarded-For", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.remote_addr or "unknown"


def rate_limit(limit=120, window=60):
    def deco(fn):
        # Per-endpoint buckets so a login burst cannot exhaust the
        # prediction or admin-action quota (and vice versa).
        bucket = f"{fn.__module__}.{fn.__name__}"

        @functools.wraps(fn)
        def wrapper(*a, **kw):
            ip = _client_ip()
            now = time.time()
            with _lock:
                if len(_hits) > 5000:
                    for k in [k for k, v in _hits.items() if not v]:
                        del _hits[k]
                dq = _hits[(bucket, ip)]
                while dq and now - dq[0] > window:
                    dq.popleft()
                if len(dq) >= limit:
                    return jsonify({"error": "rate limit exceeded"}), 429
                dq.append(now)
            return fn(*a, **kw)
        return wrapper
    return deco


# ---------- CSRF ----------
def csrf_token():
    tok = session.get("csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(32)
        session["csrf_token"] = tok
    return tok


def csrf_valid():
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    tok = session.get("csrf_token", "")
    return bool(tok and sent and hmac.compare_digest(tok, sent))


# ---------- auth ----------
def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "unauthorized"}), 401
            return redirect(url_for("admin_login", next=request.path))
        return fn(*a, **kw)
    return wrapper


# ---------- input validation ----------
def num(value, lo, hi, name):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if not (lo <= v <= hi):
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return v


def init_security(app):
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=FORCE_HTTPS,
        PERMANENT_SESSION_LIFETIME=8 * 3600,
    )

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        resp.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://unpkg.com; "
            "img-src 'self' data: https://*.tile.openstreetmap.org https://unpkg.com; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if FORCE_HTTPS:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.path.startswith("/admin") or request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
            resp.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        return resp

    @app.before_request
    def csrf_guard():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            # JSON API clients must send X-CSRF-Token (admin endpoints enforce auth separately)
            if request.path.startswith("/api/") and request.is_json:
                if request.path in ("/api/predict",):
                    return None
                if not csrf_valid():
                    return jsonify({"error": "invalid csrf token"}), 403
                return None
            if not csrf_valid():
                abort(403, description="Invalid CSRF token")
        return None
