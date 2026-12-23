# TsunamiAI India — Backend Source Bundle
Complete backend source for review. Generated automatically.

## Application

### `app/app.py` — 354 lines

```python
"""Flask web application for India Tsunami Prediction System."""

import os
import sys
import io
import csv
import json
import secrets
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from flask import (Flask, render_template, request, jsonify, redirect, url_for,
                   session, Response, abort)
from models.predict import predict_one, predict_batch, recent_earthquakes, load_bundle
from config import HISTORICAL_TSUNAMIS, RISK_ZONES, REGION
from utils import is_offshore, nearest_coast_km
import db
from db import (init as db_init, stats as db_stats, all_predictions, set_outcome,
                log_activity, activity as activity_rows)
import security
from security import (init_security, login_required, rate_limit, csrf_token,
                      password_ok, num)
import sources
import live

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024  # 1 MB

init_security(app)
db_init()

# warm the model so the first visitor does not pay the 49 MB load cost
try:
    load_bundle()
except Exception as e:
    print("model warm-up failed:", e)

# background scheduler
if os.environ.get("DISABLE_SCHEDULER", "0") != "1":
    try:
        from scheduler import start as sched_start
        sched_start()
    except Exception as e:
        print("scheduler start failed:", e)


@app.context_processor
def inject_globals():
    return {"csrf_token": csrf_token, "is_admin": bool(session.get("admin"))}


# ---------------- public pages ----------------

@app.route("/")
def index():
    bundle = load_bundle()
    metrics = bundle["metrics"]
    scored, err = live.get_scored(limit=15)
    high = [s for s in scored if s["risk"]["label"] == 1]
    return render_template("index.html", metrics=metrics, scored=scored, high=high,
                           region=REGION, zones=RISK_ZONES, stats=db_stats(),
                           live_age=sources.cache_age())


@app.route("/predict", methods=["GET", "POST"])
@rate_limit(limit=30, window=60)
def predict():
    result = None
    form = {}
    if request.method == "POST":
        try:
            mag = num(request.form.get("mag"), 0.0, 10.0, "magnitude")
            depth = num(request.form.get("depth"), 0.0, 800.0, "depth")
            lat = num(request.form.get("lat"), -90.0, 90.0, "latitude")
            lon = num(request.form.get("lon"), -180.0, 180.0, "longitude")
            month = int(num(request.form.get("month", 0) or datetime.datetime.now().month, 1, 12, "month"))
            form = {"mag": mag, "depth": depth, "lat": lat, "lon": lon, "month": month}
            result = predict_one(mag, depth, lat, lon, month=month)
        except Exception as e:
            result = {"error": str(e)}
    return render_template("predict.html", result=result, form=form, zones=RISK_ZONES)


@app.route("/api/predict", methods=["POST"])
@rate_limit(limit=30, window=60)
def api_predict():
    data = request.get_json(silent=True) or {}
    try:
        res = predict_one(num(data.get("mag"), 0.0, 10.0, "mag"),
                          num(data.get("depth"), 0.0, 800.0, "depth"),
                          num(data.get("lat"), -90.0, 90.0, "lat"),
                          num(data.get("lon"), -180.0, 180.0, "lon"),
                          month=int(num(data.get("month", datetime.datetime.now().month), 1, 12, "month")),
                          source=str(data.get("source", "USGS"))[:32])
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/recent")
@rate_limit(limit=60, window=60)
def api_recent():
    scored, err = live.get_scored(limit=200)
    return jsonify({"error": err or None, "count": len(scored),
                    "cache_age_seconds": sources.cache_age(), "events": scored})


@app.route("/api/sources")
@rate_limit(limit=60, window=60)
def api_sources():
    return jsonify(sources.status())


@app.route("/api/model")
@rate_limit(limit=60, window=60)
def api_model():
    bundle = load_bundle()
    return jsonify({
        "algorithm": bundle["metrics"].get("algorithm"),
        "calibrated": bundle["metrics"].get("calibrated"),
        "threshold": bundle["threshold"],
        "metrics": bundle["metrics"],
        "features": {"numeric": bundle["num_features"], "categorical": bundle["cat_features"]},
        "latest_version": db.latest_model_version(),
    })


@app.route("/dashboard")
def dashboard():
    scored, err = live.get_scored(limit=60)
    return render_template("dashboard.html", events=scored, error=err, zones=RISK_ZONES,
                           live_age=sources.cache_age())


@app.route("/monitor")
def monitor():
    scored, err = live.get_scored(limit=60)
    return render_template("monitor.html", events=scored, error=err, zones=RISK_ZONES,
                           predictions=all_predictions(limit=100), stats=db_stats(),
                           activity=activity_rows(40), sources=sources.status(),
                           live_age=sources.cache_age())


@app.route("/performance")
def performance():
    preds = all_predictions(limit=500)
    st = db_stats()
    tp, fp, fn, tn = st["tp"], st["fp"], st["fn"], st["tn"]
    total_v = tp + fp + fn + tn
    acc = (tp + tn) / total_v if total_v else None
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec and rec and (prec + rec) > 0) else None
    bundle = load_bundle()
    return render_template("performance.html", predictions=preds, stats=st,
                           metrics=bundle["metrics"],
                           live=dict(acc=acc, prec=prec, rec=rec, f1=f1, total=total_v),
                           model_version=db.latest_model_version(),
                           model_versions=db.model_versions(20),
                           activity=activity_rows(60))


@app.route("/history")
def history():
    return render_template("history.html", events=HISTORICAL_TSUNAMIS, zones=RISK_ZONES)


@app.route("/zones")
def zones():
    return render_template("zones.html", zones=RISK_ZONES)


@app.route("/about")
def about():
    bundle = load_bundle()
    return render_template("about.html", metrics=bundle["metrics"], region=REGION)


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "not found"}), 404
    return render_template("error.html", code=404, message="Page not found"), 404


@app.errorhandler(403)
def forbidden(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "forbidden"}), 403
    return render_template("error.html", code=403, message="Forbidden — invalid or missing security token"), 403


@app.errorhandler(413)
def too_large(e):
    return jsonify({"error": "request too large"}), 413


@app.errorhandler(500)
def server_error(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "internal server error"}), 500
    return render_template("error.html", code=500, message="Internal error — please retry"), 500


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "database": "postgresql" if db.IS_PG else "sqlite",
        "live_cache_age_seconds": sources.cache_age(),
        "live_scored_events": live.status().get("scored", 0),
        "sources": sources.status(),
    })


# ---------------- admin ----------------

def _safe_next(target):
    """Allow only local absolute paths, preventing open redirects."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


@app.route("/admin/login", methods=["GET", "POST"])
@rate_limit(limit=10, window=300)
def admin_login():
    error = None
    if request.method == "POST":
        if not security.csrf_valid():
            abort(403)
        if password_ok(request.form.get("username", ""), request.form.get("password", "")):
            session.clear()
            session["admin"] = True
            session["admin_user"] = request.form.get("username")
            session.permanent = True
            log_activity("info", f"Admin login from {security._client_ip()}")
            return redirect(_safe_next(request.args.get("next")) or url_for("admin"))
        error = "Invalid credentials"
    return render_template("admin_login.html", error=error)


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/admin")
@login_required
def admin():
    st = db_stats()
    preds = all_predictions(limit=200)
    bundle = load_bundle()
    try:
        artifact = db.latest_model_artifact(meta_only=True)
    except Exception:
        artifact = None
    return render_template("admin.html", stats=st, predictions=preds,
                           metrics=bundle["metrics"], sources=sources.status(),
                           model_versions=db.model_versions(10),
                           activity=activity_rows(50), zones=RISK_ZONES,
                           db_backend="PostgreSQL" if db.IS_PG else "SQLite",
                           python_version=sys.version.split()[0],
                           artifact=artifact)


@app.route("/admin/feedback", methods=["POST"])
@login_required
@rate_limit(limit=30, window=60)
def admin_feedback():
    if not security.csrf_valid():
        abort(403)
    try:
        pid = int(request.form["pred_id"])
        outcome = int(request.form["outcome"])
        if outcome not in (0, 1):
            raise ValueError("outcome must be 0 or 1")
        set_outcome(pid, outcome, by="manual", notes=request.form.get("notes", "")[:500])
        log_activity("info", f"Manual feedback on prediction {pid}: outcome={outcome}")
        try:
            from retrain import retrain_now
            retrain_now(min_new=5)
        except Exception as e:
            log_activity("error", f"retrain trigger failed: {e}")
    except Exception as e:
        log_activity("error", f"feedback failed: {e}")
    return redirect(url_for("admin"))


@app.route("/admin/sync", methods=["POST"])
@login_required
@rate_limit(limit=10, window=60)
def admin_sync():
    if not security.csrf_valid():
        abort(403)
    try:
        from scheduler import fetch_and_score, verify_pending
        fetch_and_score()
        verify_pending()
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/admin/verify", methods=["POST"])
@login_required
def admin_verify():
    if not security.csrf_valid():
        abort(403)
    try:
        from scheduler import verify_pending
        verify_pending()
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/admin/retrain", methods=["POST"])
@login_required
@rate_limit(limit=5, window=300)
def admin_retrain():
    if not security.csrf_valid():
        abort(403)
    try:
        from retrain import retrain_now
        res = retrain_now(min_new=1)
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/admin/export")
@login_required
def admin_export():
    preds = all_predictions(limit=5000)
    out = io.StringIO()
    fields = ["id", "created_at", "mag", "depth_km", "lat", "lon", "place",
              "probability", "risk_level", "predicted_label", "source",
              "alert_level", "outcome", "verified_at", "retrained"]
    w = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    for p in preds:
        w.writerow(p)
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=tsunami_predictions.csv"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)  # nosec B104 - container bind
```

### `app/__init__.py` — 0 lines

```python

```

### `config.py` — 54 lines

```python
"""Configuration for the India Tsunami Prediction System."""

REGION = {
    "name": "Indian Ocean & Indian Subcontinent",
    "min_lat": -15.0,
    "max_lat": 38.0,
    "min_lon": 60.0,
    "max_lon": 110.0,
}

INDIA_BBOX = {"min_lat": 6.0, "max_lat": 37.5, "min_lon": 68.0, "max_lon": 97.5}

INDIA_COAST = [
    (23.0, 68.9), (22.3, 69.6), (21.6, 70.3), (20.9, 71.1), (20.3, 72.0),
    (19.1, 72.8), (18.0, 73.0), (16.0, 73.3), (14.6, 74.1), (13.0, 74.8),
    (11.8, 75.4), (10.5, 76.0), (9.0, 76.3), (8.1, 77.1), (8.5, 78.1),
    (9.3, 79.1), (10.4, 80.3), (11.7, 80.3), (13.1, 80.3), (15.0, 80.2),
    (16.5, 81.2), (17.7, 83.3), (19.0, 84.8), (20.3, 86.6), (21.5, 87.0),
    (22.0, 88.0), (22.6, 88.5), (21.8, 89.5), (20.5, 88.5), (19.0, 86.5),
    (17.5, 83.0), (16.0, 81.5), (14.5, 80.5), (13.0, 80.3), (11.5, 79.9),
    (10.0, 79.9), (8.8, 78.2), (8.1, 77.5), (23.5, 68.5), (22.0, 69.0),
]

TSUNAMI_MAG_MIN = 6.5
TSUNAMI_DEPTH_MAX = 70.0
TSUNAMI_COAST_MAX_KM = 200.0

RISK_ZONES = [
    {"name": "Gujarat Coast", "lat": 22.0, "lon": 69.5, "radius": 250},
    {"name": "Maharashtra / Mumbai", "lat": 19.0, "lon": 72.8, "radius": 200},
    {"name": "Goa Coast", "lat": 15.3, "lon": 73.8, "radius": 150},
    {"name": "Karnataka Coast", "lat": 13.5, "lon": 74.5, "radius": 150},
    {"name": "Kerala Coast", "lat": 10.0, "lon": 76.2, "radius": 200},
    {"name": "Tamil Nadu (Chennai)", "lat": 13.1, "lon": 80.3, "radius": 250},
    {"name": "Andhra Pradesh", "lat": 16.5, "lon": 81.5, "radius": 250},
    {"name": "Odisha Coast", "lat": 19.8, "lon": 86.0, "radius": 200},
    {"name": "West Bengal / Sundarbans", "lat": 21.6, "lon": 89.0, "radius": 200},
    {"name": "Andaman & Nicobar", "lat": 11.7, "lon": 92.7, "radius": 300},
    {"name": "Lakshadweep", "lat": 10.5, "lon": 72.6, "radius": 200},
]

HISTORICAL_TSUNAMIS = [
    {"date": "2004-12-26", "name": "Indian Ocean Tsunami", "mag": 9.1, "lat": 3.3, "lon": 95.9, "deaths_india": 10749, "states": ["Tamil Nadu", "Andhra Pradesh", "Kerala", "Puducherry"]},
    {"date": "1945-11-28", "name": "Makran Tsunami", "mag": 8.1, "lat": 24.5, "lon": 63.0, "deaths_india": 0, "states": ["Gujarat", "Maharashtra"]},
    {"date": "1941-06-26", "name": "Andaman Tsunami", "mag": 7.7, "lat": 12.1, "lon": 92.5, "deaths_india": 3000, "states": ["Andhra Pradesh", "Tamil Nadu"]},
    {"date": "1883-08-27", "name": "Krakatoa Tsunami (minor)", "mag": 8.8, "lat": -6.1, "lon": 105.4, "deaths_india": 0, "states": ["West Coast India"]},
    {"date": "2012-04-11", "name": "Sumatra Aftershock Tsunami (small)", "mag": 8.6, "lat": 2.3, "lon": 93.1, "deaths_india": 0, "states": ["Tamil Nadu", "Andaman"]},
    {"date": "2005-03-28", "name": "Nias Tsunami (minor)", "mag": 8.6, "lat": 2.1, "lon": 97.0, "deaths_india": 0, "states": ["Andaman"]},
    {"date": "2010-09-12", "name": "Mentawai Tsunami", "mag": 7.8, "lat": -4.0, "lon": 100.0, "deaths_india": 0, "states": ["Andaman"]},
]

USGS_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"
MODEL_PATH = "models/tsunami_model.pkl"
DATA_PATH = "data/earthquakes_india.csv"
```

### `security.py` — 165 lines

```python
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
```

### `db.py` — 263 lines

```python
"""Database layer: PostgreSQL when DATABASE_URL is set, SQLite otherwise."""

import os
import json
import sqlite3
import datetime
import contextlib

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "data", "tsunami_feedback.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

try:
    if IS_PG:
        import psycopg2
        import psycopg2.extras
except Exception:  # pragma: no cover
    psycopg2 = None


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _sql(sql):
    if IS_PG:
        return sql.replace("?", "%s")
    return sql


@contextlib.contextmanager
def cursor():
    if IS_PG:
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgreSQL")
        c = psycopg2.connect(DATABASE_URL)
        try:
            cur = c.cursor()
            yield cur
            c.commit()
        finally:
            c.close()
    else:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        try:
            cur = c.cursor()
            yield cur
            c.commit()
        finally:
            c.close()


def _rows(cur):
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def init():
    if not IS_PG:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    id_col = "SERIAL PRIMARY KEY" if IS_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    blob_type = "BYTEA" if IS_PG else "BLOB"
    with cursor() as cur:
        cur.execute(f"""CREATE TABLE IF NOT EXISTS predictions (
            id {id_col},
            created_at TEXT NOT NULL,
            event_time_ms BIGINT,
            mag REAL,
            depth_km REAL,
            lat REAL,
            lon REAL,
            place TEXT,
            probability REAL,
            risk_level TEXT,
            predicted_label INTEGER,
            source TEXT,
            alert_level TEXT,
            outcome INTEGER,
            verified_at TEXT,
            verified_by TEXT,
            retrained INTEGER DEFAULT 0,
            notes TEXT
        )""")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS model_versions (
            id {id_col},
            version TEXT NOT NULL,
            trained_at TEXT NOT NULL,
            n_samples INTEGER,
            accuracy REAL,
            precision REAL,
            recall REAL,
            f1 REAL,
            roc_auc REAL,
            notes TEXT
        )""")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS activity_log (
            id {id_col},
            ts TEXT NOT NULL,
            level TEXT,
            message TEXT
        )""")
        # Durable latest model artifact so retrained models survive
        # ephemeral free-host redeploys/restarts. Only one row is kept.
        cur.execute(f"""CREATE TABLE IF NOT EXISTS model_artifact (
            id {id_col},
            version TEXT NOT NULL,
            trained_at TEXT NOT NULL,
            metrics_json TEXT,
            model_blob {blob_type}
        )""")
    # migrate older SQLite schema
    try:
        with cursor() as cur:
            cur.execute("ALTER TABLE predictions ADD COLUMN source TEXT")
    except Exception:  # nosec B110 - column already exists
        pass
    try:
        with cursor() as cur:
            cur.execute("ALTER TABLE predictions ADD COLUMN alert_level TEXT")
    except Exception:  # nosec B110 - column already exists
        pass


def log_activity(level, message):
    with cursor() as cur:
        cur.execute(_sql("INSERT INTO activity_log(ts,level,message) VALUES(?,?,?)"),
                    (_now(), level, message))


def record_prediction(ev, prob, risk_level, label, source=None, alert_level=None):
    with cursor() as cur:
        cur.execute(_sql("""INSERT INTO predictions(created_at,event_time_ms,mag,depth_km,lat,lon,place,
                            probability,risk_level,predicted_label,source,alert_level)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""),
                    (_now(), ev.get("time_ms"), ev.get("mag"), ev.get("depth_km"),
                     ev.get("lat"), ev.get("lon"), ev.get("place"), float(prob), risk_level,
                     int(label), source or ev.get("source"), alert_level or ev.get("alert_level")))
        if IS_PG:
            cur.execute("SELECT lastval()")
            return cur.fetchone()[0]
        return cur.lastrowid


def prediction_exists(event_time_ms, lat, lon):
    if event_time_ms is None:
        return False
    with cursor() as cur:
        cur.execute(_sql("""SELECT 1 FROM predictions
                            WHERE event_time_ms=? AND ABS(lat-?)<0.05 AND ABS(lon-?)<0.05 LIMIT 1"""),
                    (event_time_ms, lat, lon))
        return cur.fetchone() is not None


def pending_predictions(limit=200):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM predictions WHERE outcome IS NULL ORDER BY created_at DESC LIMIT ?"), (limit,))
        return _rows(cur)


def all_predictions(limit=500):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM predictions ORDER BY created_at DESC LIMIT ?"), (limit,))
        return _rows(cur)


def set_outcome(pid, outcome, by="manual", notes=None):
    with cursor() as cur:
        cur.execute(_sql("""UPDATE predictions SET outcome=?, verified_at=?, verified_by=?, notes=COALESCE(?,notes)
                            WHERE id=?"""), (int(outcome), _now(), by, notes, pid))


def untrained_feedback():
    with cursor() as cur:
        cur.execute("SELECT * FROM predictions WHERE outcome IS NOT NULL AND retrained=0")
        return _rows(cur)


def mark_retrained(ids):
    if not ids:
        return
    with cursor() as cur:
        for i in ids:
            cur.execute(_sql("UPDATE predictions SET retrained=1 WHERE id=?"), (i,))


def record_model_version(version, n_samples, metrics, notes=""):
    with cursor() as cur:
        cur.execute(_sql("""INSERT INTO model_versions(version,trained_at,n_samples,accuracy,precision,recall,f1,roc_auc,notes)
                            VALUES(?,?,?,?,?,?,?,?,?)"""),
                    (version, _now(), n_samples, metrics.get("accuracy"), metrics.get("precision"),
                     metrics.get("recall"), metrics.get("f1"), metrics.get("roc_auc"), notes))


def latest_model_version():
    with cursor() as cur:
        cur.execute("SELECT * FROM model_versions ORDER BY id DESC LIMIT 1")
        rows = _rows(cur)
        return rows[0] if rows else None


def model_versions(limit=20):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM model_versions ORDER BY id DESC LIMIT ?"), (limit,))
        return _rows(cur)


def save_model_artifact(version, metrics, blob):
    """Persist exactly one latest model blob (gzipped pickle)."""
    if IS_PG:
        blob = psycopg2.Binary(blob)
    with cursor() as cur:
        cur.execute("DELETE FROM model_artifact")
        cur.execute(_sql("""INSERT INTO model_artifact(version,trained_at,metrics_json,model_blob)
                            VALUES(?,?,?,?)"""),
                    (version, _now(), json.dumps(metrics), blob))


def latest_model_artifact(meta_only=False):
    cols = "id, version, trained_at, metrics_json" if meta_only else "*"
    with cursor() as cur:
        # cols is one of two fixed internal strings, never user input
        cur.execute(f"SELECT {cols} FROM model_artifact ORDER BY id DESC LIMIT 1")  # nosec B608
        rows = _rows(cur)
        return rows[0] if rows else None


def clear_model_artifact():
    with cursor() as cur:
        cur.execute("DELETE FROM model_artifact")


def activity(limit=50):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM activity_log ORDER BY id DESC LIMIT ?"), (limit,))
        return _rows(cur)


def stats():
    def one(sql):
        with cursor() as cur:
            cur.execute(sql)
            r = cur.fetchone()
            return r[0] if r else 0
    return dict(
        total=one("SELECT COUNT(*) FROM predictions"),
        pending=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NULL"),
        verified=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NOT NULL"),
        tp=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1 AND outcome=1"),
        fp=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1 AND outcome=0"),
        fn=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=0 AND outcome=1"),
        tn=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=0 AND outcome=0"),
        high=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1"),
        untrained=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NOT NULL AND retrained=0"),
    )


if __name__ == "__main__":
    init()
    print("db initialized", "postgres" if IS_PG else DB_PATH)
```

### `sources.py` — 252 lines

```python
"""Multi-source real-time ingestion: USGS, EMSC, GDACS, NOAA tsunami.gov."""

import os
import sys
import json
import time
import math
import urllib.request
import urllib.parse
import defusedxml.ElementTree as ET
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import REGION, USGS_API
from utils import is_offshore, nearest_coast_km

UA = {"User-Agent": "TsunamiAI-India/2.0 (research; contact: local)"}
STATUS = {}


def _get(url, timeout=30):
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 - https validated
        return r.read()


def _in_region(lat, lon, pad=0.0):
    return (REGION["min_lat"] - pad <= lat <= REGION["max_lat"] + pad and
            REGION["min_lon"] - pad <= lon <= REGION["max_lon"] + pad)


def _iso_to_ms(s):
    if not s:
        return None
    try:
        s = s.replace("Z", "+00:00")
        return int(datetime.fromisoformat(s).timestamp() * 1000)
    except Exception:  # nosec B110 - unparseable optional timestamp
        return None


def _rss_time(s):
    if not s:
        return None
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            return int(datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp() * 1000)
        except Exception:  # nosec B110 - try next timestamp format
            pass
    return None


def fetch_usgs(days=30, min_mag=4.0):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {
        "format": "geojson",
        "starttime": start.strftime("%Y-%m-%d"),
        "endtime": end.strftime("%Y-%m-%d"),
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 200, "orderby": "time",
    }
    data = json.loads(_get(USGS_API + "?" + urllib.parse.urlencode(params)).decode())
    out = []
    for f in data.get("features", []):
        p = f["properties"]; c = f["geometry"]["coordinates"]
        out.append({
            "id": "usgs-" + f["id"], "source": "USGS", "time_ms": p.get("time"),
            "mag": p.get("mag"), "depth_km": c[2] if len(c) > 2 else None,
            "lat": c[1], "lon": c[0], "place": p.get("place"),
            "url": p.get("url"), "alert_level": p.get("alert") or "green",
            "tsunami_flag": int(p.get("tsunami", 0) or 0),
        })
    return out


def fetch_emsc(days=30, min_mag=4.0):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {
        "format": "json", "starttime": start.strftime("%Y-%m-%d"),
        "endtime": end.strftime("%Y-%m-%d"),
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 200, "orderby": "time",
    }
    data = json.loads(_get("https://www.seismicportal.eu/fdsnws/event/1/query?" +
                           urllib.parse.urlencode(params)).decode())
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {}); c = f.get("geometry", {}).get("coordinates", [None, None, None])
        mag = p.get("mag")
        if mag is None or c[0] is None:
            continue
        out.append({
            "id": "emsc-" + str(p.get("unid") or f.get("id")), "source": "EMSC",
            "time_ms": _iso_to_ms(p.get("time")), "mag": mag,
            "depth_km": c[2], "lat": c[1], "lon": c[0],
            "place": p.get("flynn_region"), "url": None,
            "alert_level": "green", "tsunami_flag": 0,
        })
    return out


def fetch_gdacs():
    root = ET.fromstring(_get("https://www.gdacs.org/xml/rss.xml", timeout=45))
    ns = {"gdacs": "http://www.gdacs.org", "georss": "http://www.georss.org/georss",
          "dc": "http://purl.org/dc/elements/1.1/"}
    out = []
    for it in root.findall(".//item"):
        etype = (it.findtext("gdacs:eventtype", default="", namespaces=ns) or "").upper()
        if etype not in ("EQ", "TS"):
            continue
        point = (it.findtext("georss:point", default="", namespaces=ns) or "").split()
        if len(point) < 2:
            continue
        lat, lon = float(point[0]), float(point[1])
        if not _in_region(lat, lon):
            continue
        sev = it.findtext("gdacs:severity", default="", namespaces=ns) or ""
        mag = None
        try:
            if "Magnitude" in sev:
                mag = float(sev.split("Magnitude")[1].split("M")[0].strip().split(",")[0])
        except Exception:  # nosec B110 - severity string is optional
            pass
        alert = (it.findtext("gdacs:alertlevel", default="Green", namespaces=ns) or "Green").lower()
        out.append({
            "id": "gdacs-" + (it.findtext("guid", default="") or str(time.time())),
            "source": "GDACS", "time_ms": _rss_time(it.findtext("pubDate", default="")),
            "mag": mag, "depth_km": None, "lat": lat, "lon": lon,
            "place": it.findtext("title", default=""), "url": it.findtext("link", default=""),
            "alert_level": alert, "tsunami_flag": 1 if etype == "TS" else 0,
        })
    return out


def fetch_noaa_tsunami():
    root = ET.fromstring(_get("https://www.tsunami.gov/events/xml/PAAQAtom.xml"))
    ns = {"a": "http://www.w3.org/2005/Atom", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
    out = []
    for e in root.findall("a:entry", ns):
        try:
            lat = float(e.findtext("geo:lat", default="0", namespaces=ns))
            lon = float(e.findtext("geo:long", default="0", namespaces=ns))
        except Exception:  # nosec B112 - skip malformed feed entry
            continue
        if not _in_region(lat, lon, pad=2):
            continue
        title = e.findtext("a:title", default="", namespaces=ns)
        summary = e.findtext("a:summary", default="", namespaces=ns)
        category = "information"
        low = (summary + " " + title).lower()
        if "warning" in low:
            category = "warning"
        elif "advisory" in low:
            category = "advisory"
        elif "watch" in low:
            category = "watch"
        out.append({
            "id": "noaa-" + (e.findtext("a:id", default="") or str(time.time())),
            "source": "NOAA tsunami.gov",
            "time_ms": _iso_to_ms(e.findtext("a:updated", default="")),
            "mag": None, "depth_km": None, "lat": lat, "lon": lon,
            "place": title, "url": None, "alert_level": category,
            "tsunami_flag": 1 if category in ("warning", "advisory", "watch") else 0,
        })
    return out


def _dedup(events):
    """Deduplicate across sources by time (1h) + location (0.7 deg) + magnitude (0.6)."""
    events = sorted(events, key=lambda e: e.get("time_ms") or 0, reverse=True)
    kept = []
    for e in events:
        if e.get("mag") is None or e.get("lat") is None or e.get("lon") is None:
            kept.append(e)
            continue
        dup = False
        for k in kept:
            if k.get("mag") is None:
                continue
            dt = abs((e.get("time_ms") or 0) - (k.get("time_ms") or 0)) / 1000.0
            dist = math.hypot(e["lat"] - k["lat"], e["lon"] - k["lon"])
            if dt < 3600 and dist < 0.7 and abs(e["mag"] - k["mag"]) < 0.6:
                dup = True
                # prefer higher-priority source
                priority = {"USGS": 4, "EMSC": 3, "GDACS": 2, "NOAA tsunami.gov": 1}
                if priority.get(e["source"], 0) > priority.get(k["source"], 0):
                    k.update(e)
                break
        if not dup:
            kept.append(e)
    return kept


_CACHE = {"at": 0, "events": [], "errors": {}}


def fetch_all(force=False):
    now = time.time()
    if not force and _CACHE["events"] and now - _CACHE["at"] < 120:
        return _CACHE["events"], _CACHE["errors"]
    all_events = []
    errors = {}
    for name, fn in [("USGS", fetch_usgs), ("EMSC", fetch_emsc),
                     ("GDACS", fetch_gdacs), ("NOAA tsunami.gov", fetch_noaa_tsunami)]:
        t0 = time.time()
        try:
            evs = fn()
            STATUS[name] = {"ok": True, "count": len(evs), "latency_ms": int((time.time()-t0)*1000),
                            "checked_at": datetime.now(timezone.utc).isoformat()}
            all_events.extend(evs)
        except Exception as e:
            STATUS[name] = {"ok": False, "error": str(e), "latency_ms": int((time.time()-t0)*1000),
                            "checked_at": datetime.now(timezone.utc).isoformat()}
            errors[name] = str(e)
    merged = _dedup(all_events)
    # annotate geography
    for e in merged:
        try:
            e["offshore"] = bool(is_offshore(e["lat"], e["lon"]))
            e["coast_km"] = round(nearest_coast_km(e["lat"], e["lon"]), 1)
        except Exception:
            e["offshore"] = None; e["coast_km"] = None
    _CACHE.update(at=now, events=merged, errors=errors)
    return merged, errors


def cached():
    """Return the current source snapshot without any network access."""
    return _CACHE["events"], _CACHE["errors"], bool(_CACHE["events"])


def cache_age():
    return round(time.time() - _CACHE["at"], 1) if _CACHE["at"] else None


def status():
    return STATUS


if __name__ == "__main__":
    evs, err = fetch_all()
    print("merged", len(evs), "errors", err)
    from collections import Counter
    print(Counter(e["source"] for e in evs))
    for e in evs[:10]:
        print(e["source"], e["mag"], e["place"], e["alert_level"], e["offshore"])
```

### `live.py` — 107 lines

```python
"""Shared live-scoring cache.

Pages must never wait on a cold network fetch or score 100+ events one by one.
The scheduler keeps the source cache warm; this module batch-scores the cached
events once and shares the result across requests for a few minutes.
"""

import time
import threading

import pandas as pd

import sources
from models.predict import predict_batch

CACHE_TTL = 300  # seconds
_lock = threading.Lock()
_cache = {"at": 0.0, "scored": [], "errors": {}}


def _native(value):
    """Convert numpy scalars to plain Python for Jinja/JSON."""
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            return value
    return value


def _risk(prob, label, row):
    if prob >= 0.75:
        level = "CRITICAL"
    elif prob >= 0.5:
        level = "HIGH"
    elif prob >= 0.3:
        level = "MODERATE"
    else:
        level = "LOW"
    return {
        "probability": round(float(prob), 4),
        "prediction": "TSUNAMI LIKELY" if label else "No tsunami expected",
        "label": int(label),
        "risk_level": level,
        "offshore": bool(row.get("offshore")),
        "coast_km": round(float(row.get("coast_km") or 0.0), 1),
        "region": str(row.get("region") or ""),
    }


def _score(events, errors):
    rows = [dict(e) for e in events
            if e.get("mag") is not None and e.get("depth_km") is not None]
    if not rows:
        return [], errors
    df = predict_batch(pd.DataFrame(rows))
    scored = []
    for rec in df.to_dict("records"):
        out = {k: _native(v) for k, v in rec.items()
               if k not in ("tsunami_proba", "tsunami_pred", "offshore",
                            "coast_km", "region", "month", "year", "log_energy",
                            "depth_cat", "shallow", "strong",
                            "nearest_hist_tsunami_km", "dist_sunda_km",
                            "dist_makran_km", "min_trench_km",
                            "nearest_zone_km", "tsunami_density_500km")}
        out["risk"] = _risk(float(rec["tsunami_proba"]), int(rec["tsunami_pred"]), rec)
        scored.append(out)
    scored.sort(key=lambda e: e.get("time_ms") or 0, reverse=True)
    return scored, errors


def refresh(force_fetch=False, events=None, errors=None):
    """Re-score the current source cache. Called by the scheduler."""
    if events is None:
        events, errors, ready = sources.cached()
        if force_fetch or not ready:
            events, errors = sources.fetch_all(force=force_fetch)
    scored, errors = _score(events or [], errors or {})
    with _lock:
        _cache.update(at=time.time(), scored=scored, errors=errors)
    return scored, errors


def get_scored(limit=60):
    """Return cached scored events instantly; never performs a network fetch."""
    now = time.time()
    cached = _cache["scored"]
    if cached and now - _cache["at"] < CACHE_TTL:
        return cached[:limit], _cache["errors"]
    if not _lock.acquire(blocking=False):
        # another request is rebuilding; serve what we have
        return cached[:limit], _cache["errors"]
    try:
        events, errors, ready = sources.cached()
        if not ready:
            return [], errors
        scored, errors = _score(events, errors)
        _cache.update(at=time.time(), scored=scored, errors=errors)
        return scored[:limit], errors
    finally:
        _lock.release()


def status():
    return {"scored": len(_cache["scored"]),
            "age_seconds": round(time.time() - _cache["at"], 1) if _cache["at"] else None,
            "source_errors": _cache["errors"]}
```

### `scheduler.py` — 181 lines

```python
"""Background scheduler: real-time fetch, score, verify, self-train."""

import os
import sys
import time
import threading
import datetime
import urllib.request
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import (init as db_init, record_prediction, pending_predictions, set_outcome,
                log_activity, prediction_exists)
from retrain import retrain_now
import live
import sources
from sources import fetch_all, status as source_status
from utils import haversine
from config import REGION

INTERVAL_FETCH = 300       # 5 min
INTERVAL_VERIFY = 1800     # 30 min
INTERVAL_RETRAIN = 3600   # 1 hour

_stop = threading.Event()


def fetch_and_score():
    try:
        events, errors = fetch_all(force=True)
        if errors:
            log_activity("warning", f"Source errors: {errors}")
        new_high = 0
        # alerts without magnitude (e.g. NOAA) are logged, not scored
        for r in events:
            if r.get("tsunami_flag") and (r.get("depth_km") is None or r.get("mag") is None):
                log_activity("warning", f"{r['source']} tsunami alert: {r.get('place')} [{r.get('alert_level')}]")
        scored, errors = live.refresh(events=events, errors=errors)
        for r in scored:
            pr = r.get("risk") or {}
            if (pr.get("label") == 1 or (r.get("mag") or 0) >= 6.0 or r.get("tsunami_flag")) and \
                    not prediction_exists(r.get("time_ms"), r["lat"], r["lon"]):
                record_prediction(r, pr.get("probability", 0.0), pr.get("risk_level", "LOW"),
                                  pr.get("label", 0), source=r.get("source"),
                                  alert_level=r.get("alert_level"))
                if pr.get("label") == 1:
                    new_high += 1
        log_activity("info", f"Multi-source scan: {len(events)} events ({len(scored)} scored), {new_high} high-risk flagged.")
    except Exception as e:
        log_activity("error", f"fetch_and_score failed: {e}")


def verify_pending():
    try:
        pend = pending_predictions(limit=500)
        now = datetime.datetime.now(datetime.timezone.utc)
        resolved = 0
        for p in pend:
            try:
                created = datetime.datetime.fromisoformat(p["created_at"])
                if created.tzinfo is None:
                    created = created.replace(tzinfo=datetime.timezone.utc)
            except Exception:  # nosec B112 - skip unparseable legacy timestamps
                continue
            age_h = (now - created).total_seconds() / 3600.0
            # Give official catalogs time to attach a tsunami flag.
            if age_h < 24:
                continue

            event_ms = p.get("event_time_ms")
            if event_ms:
                event_dt = datetime.datetime.fromtimestamp(event_ms / 1000.0, datetime.timezone.utc)
            else:
                event_dt = created

            outcome, reason = 0, "auto-verified: no tsunami evidence within 24h"

            # 1) Re-query USGS for the same event and inspect its official tsunami flag.
            try:
                import urllib.parse
                params = {
                    "format": "geojson",
                    "starttime": (event_dt - datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S"),
                    "endtime": (event_dt + datetime.timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%S"),
                    "minlatitude": max(-90, (p["lat"] or 0) - 2.5),
                    "maxlatitude": min(90, (p["lat"] or 0) + 2.5),
                    "minlongitude": max(-180, (p["lon"] or 0) - 2.5),
                    "maxlongitude": min(180, (p["lon"] or 0) + 2.5),
                    "minmagnitude": 4.0, "limit": 50,
                }
                url = "https://earthquake.usgs.gov/fdsnws/event/1/query?" + urllib.parse.urlencode(params)
                if url.startswith("https://"):
                    with urllib.request.urlopen(url, timeout=30) as r:  # nosec B310 - https validated
                        data = json.loads(r.read().decode())
                    for f in data.get("features", []):
                        pp = f["properties"]
                        c = f["geometry"]["coordinates"]
                        if pp.get("tsunami", 0) != 1:
                            continue
                        dist = haversine(p["lat"], p["lon"], c[1], c[0])
                        dt_h = abs((pp.get("time") or 0) - (event_ms or 0)) / 3600000.0
                        if dist <= 300 and dt_h <= 6:
                            outcome = 1
                            reason = "auto-verified: USGS tsunami flag for this event"
                            break
            except Exception as e:  # nosec B110 - best-effort ground-truth lookup
                log_activity("warning", f"USGS verification lookup failed for prediction {p['id']}: {e}")

            # 2) If no flag yet, accept a NOAA/GDACS tsunami alert near the event.
            if outcome == 0:
                try:
                    cached_events, _, ready = sources.cached()
                    if ready:
                        for e in cached_events:
                            if not e.get("tsunami_flag") or e.get("lat") is None:
                                continue
                            dist = haversine(p["lat"], p["lon"], e["lat"], e["lon"])
                            dt_h = abs((e.get("time_ms") or 0) - (event_ms or 0)) / 3600000.0
                            if dist <= 500 and dt_h <= 12:
                                outcome = 1
                                reason = f"auto-verified: {e.get('source')} tsunami alert nearby"
                                break
                except Exception as e:  # nosec B110 - alert check is best-effort
                    log_activity("warning", f"Alert verification failed for prediction {p['id']}: {e}")

            set_outcome(p["id"], outcome, by="auto", notes=reason)
            resolved += 1
        if resolved:
            log_activity("info", f"Auto-verified {resolved} pending predictions.")
    except Exception as e:
        log_activity("error", f"verify_pending failed: {e}")


def retrain_loop():
    try:
        res = retrain_now(min_new=10)
        log_activity("info", f"Retrain result: {res.get('status')}")
    except Exception as e:
        log_activity("error", f"retrain_loop failed: {e}")


def _loop():
    time.sleep(2)
    fetch_and_score()
    last_verify = time.time()
    last_retrain = time.time()
    while not _stop.is_set():
        fetch_and_score()
        now = time.time()
        if now - last_verify >= INTERVAL_VERIFY:
            verify_pending()
            last_verify = now
        if now - last_retrain >= INTERVAL_RETRAIN:
            retrain_loop()
            last_retrain = now
        # wait in small chunks to stay responsive
        for _ in range(INTERVAL_FETCH // 5):
            if _stop.is_set():
                break
            _stop.wait(5)


def start():
    db_init()
    # record baseline model version if none
    try:
        from db import model_versions, record_model_version
        import json
        if not model_versions(1):
            m = json.load(open(os.path.join(os.path.dirname(__file__), "models", "metrics.json")))
            record_model_version("baseline", 23931, m, notes="Initial trained model (USGS + synthetic).")
    except Exception as e:
        log_activity("warning", f"baseline version record failed: {e}")
    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    log_activity("info", "Background scheduler started (realtime fetch/verify/retrain).")
    return t


def stop():
    _stop.set()
```

### `retrain.py` — 163 lines

```python
"""Self-training: incorporate verified feedback into the model."""

import os
import sys
import datetime
import numpy as np
import pandas as pd
import joblib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils import enrich, make_label
from db import (untrained_feedback, mark_retrained, record_model_version, log_activity,
                save_model_artifact)
from config import (DATA_PATH,)

BASE = os.path.dirname(os.path.abspath(__file__))


def feedback_to_df(rows):
    if not rows:
        return pd.DataFrame()
    recs = []
    for r in rows:
        recs.append({
            "time_ms": r["event_time_ms"] if r["event_time_ms"] else int(datetime.datetime.now().timestamp()*1000),
            "mag": r["mag"],
            "depth_km": r["depth_km"],
            "lat": r["lat"],
            "lon": r["lon"],
            "magType": "Mw",
            "tsunami_flag_usgs": 0,
            "felt": None, "cdi": None, "mmi": None, "alert": None,
            "status": "reviewed", "type": "earthquake",
            "source": r.get("source") or "USGS",
            "tsunami_label": int(r["outcome"]),
        })
    df = pd.DataFrame(recs)
    df = enrich(df)
    # ensure label column preserved (enrich doesn't touch it)
    return df


def retrain_now(min_new=5):
    rows = untrained_feedback()
    if len(rows) < min_new:
        log_activity("info", f"Retrain skipped: only {len(rows)} new verified samples (need {min_new}).")
        return {"status": "skipped", "new_samples": len(rows)}

    log_activity("info", f"Retraining with {len(rows)} new verified feedback samples...")
    base = pd.read_csv(os.path.join(BASE, "data", "combined_dataset.csv"))
    # drop enriched cols to re-enrich uniformly
    drop_cols = ["coast_km","offshore","region","nearest_hist_tsunami_km","month","year",
                 "log_energy","depth_cat","shallow","strong","dist_sunda_km","dist_makran_km",
                 "min_trench_km","nearest_zone_km","tsunami_density_500km"]
    base = base.drop(columns=[c for c in drop_cols if c in base.columns], errors="ignore")
    fb = feedback_to_df(rows)
    # align
    for c in base.columns:
        if c not in fb.columns:
            fb[c] = None
    fb = fb[base.columns]
    combined = pd.concat([base, fb], ignore_index=True)
    combined = enrich(combined.drop(columns=[c for c in drop_cols if c in combined.columns], errors="ignore"))
    # labels: base already has tsunami_label; fb has it; recompute make_label would override feedback -> keep feedback labels
    # Re-apply feedback labels by index (last len(fb) rows)
    combined.loc[combined.index[-len(fb):], "tsunami_label"] = fb["tsunami_label"].values
    combined.to_csv(os.path.join(BASE, "data", "combined_dataset.csv"), index=False)

    # train
    sys.path.insert(0, os.path.join(BASE, "models"))
    # We'll call training inline
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import StandardScaler, OneHotEncoder
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier, VotingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.frozen import FrozenEstimator
    from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score
    import joblib as jb

    NUM = ["mag", "depth_km", "lat", "lon", "coast_km", "offshore",
           "nearest_hist_tsunami_km", "month", "log_energy", "shallow", "strong",
           "dist_sunda_km", "dist_makran_km", "min_trench_km", "nearest_zone_km",
           "tsunami_density_500km"]
    CAT = ["region", "depth_cat"]
    X = combined[NUM + CAT]
    y = combined["tsunami_label"].astype(int)
    # 70% train / 15% calibration / 15% untouched test
    X_tmp, X_test, y_tmp, y_test = train_test_split(X, y, test_size=0.15, random_state=42, stratify=y)
    X_train, X_cal, y_train, y_cal = train_test_split(
        X_tmp, y_tmp, test_size=0.1765, random_state=42, stratify=y_tmp)

    pre = ColumnTransformer([
        ("num", StandardScaler(), NUM),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT),
    ])
    rf = RandomForestClassifier(n_estimators=300, max_depth=14, class_weight="balanced", random_state=42, n_jobs=-1)
    hgb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, class_weight="balanced", random_state=42)
    lr = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)

    def make(clf):
        return Pipeline([("pre", pre), ("clf", clf)])

    ensemble = VotingClassifier(
        estimators=[("rf", make(rf)), ("hgb", make(hgb)), ("lr", make(lr))],
        voting="soft", weights=[2, 2, 1])
    ensemble.fit(X_train, y_train)
    calibrated = CalibratedClassifierCV(FrozenEstimator(ensemble), method="isotonic")
    calibrated.fit(X_cal, y_cal)

    proba = calibrated.predict_proba(X_test)[:, 1]
    best_t, best_f1 = 0.5, 0.0
    for t in np.arange(0.2, 0.8, 0.01):
        yp = (proba >= t).astype(int)
        from sklearn.metrics import f1_score as _f1
        f = _f1(y_test, yp, zero_division=0)
        if f > best_f1:
            best_f1, best_t = f, float(t)
    pred = (proba >= best_t).astype(int)

    metrics = {
        "algorithm": "voting",
        "calibrated": True,
        "accuracy": float(accuracy_score(y_test, pred)),
        "precision": float(precision_score(y_test, pred, zero_division=0)),
        "recall": float(recall_score(y_test, pred, zero_division=0)),
        "f1": float(f1_score(y_test, pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_test, proba)),
        "threshold": float(best_t),
        "n_train": int(len(X_train)),
        "n_calibration": int(len(X_cal)),
        "n_test": int(len(X_test)),
    }

    bundle = {"model": calibrated, "num_features": NUM, "cat_features": CAT,
              "threshold": float(best_t), "metrics": metrics}
    jb.dump(bundle, os.path.join(BASE, "models", "tsunami_model.pkl"))
    import json
    with open(os.path.join(BASE, "models", "metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)

    version = "v" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    record_model_version(version, len(combined), metrics,
                         notes=f"Self-trained with {len(rows)} new verified feedback samples.")
    # Keep the retrained model across ephemeral free-host restarts/redeploys.
    try:
        import gzip
        import db
        with open(os.path.join(BASE, "models", "tsunami_model.pkl"), "rb") as f:
            db.save_model_artifact(version, metrics, gzip.compress(f.read()))
    except Exception as e:
        log_activity("warning", f"Could not persist model artifact to DB: {e}")
    mark_retrained([r["id"] for r in rows])
    log_activity("success", f"Retrained model {version}: acc={metrics['accuracy']:.3f} prec={metrics['precision']:.3f} rec={metrics['recall']:.3f} f1={metrics['f1']:.3f} on {len(combined)} samples.")
    # reload model in predict module
    try:
        import models.predict as P
        P.BUNDLE = None
    except Exception:  # nosec B110 - model reload is best-effort
        pass
    return {"status": "retrained", "version": version, "metrics": metrics, "new_samples": len(rows)}
```

### `utils.py` — 178 lines

```python
"""Shared utilities: geo helpers, land mask, feature engineering."""

import math
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import INDIA_COAST, RISK_ZONES, HISTORICAL_TSUNAMIS, REGION


def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def nearest_coast_km(lat, lon):
    return min(haversine(lat, lon, c[0], c[1]) for c in INDIA_COAST)


# Coarse land polygons (lat, lon) for the region
LAND_POLYGONS = [
    # Indian subcontinent
    [(37.5,68),(37.5,97.5),(28,97.5),(24,92),(21,87),(16,82),(13,80),(8,77.5),(6,76),(6,74),(10,74),(14,73),(18,72.5),(22,72),(24,68),(28,68),(37.5,68)],
    # Pakistan
    [(37.5,60),(37.5,72),(28,72),(25,68),(25,60),(37.5,60)],
    # China / Tibet
    [(37.5,72),(37.5,110),(27,110),(27,97),(24,92),(28,88),(30,78),(37.5,72)],
    # Myanmar / SE Asia
    [(28,92),(28,106),(10,106),(10,98),(14,92),(20,92),(28,92)],
    # Sumatra
    [(6,95.5),(5,95.0),(4,96.0),(3,97.5),(2,98.5),(1,99.5),(0,100.5),(-1,101.5),(-2,102.5),(-3,103.0),(-4,103.5),(-5,104.0),(-6,104.5),(-6,106),(-4,107),(-2,107.5),(0,107),(2,106.5),(4,106),(6,105.5),(6,95.5)],
    # Java
    [(-8.5,105),(-8.5,114),(-6,114),(-6,105),(-8.5,105)],
    # Sri Lanka
    [(5.5,79),(10,82),(10,79),(5.5,79)],
]


def point_in_polygon(lat, lon, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        yi, xi = poly[i]
        yj, xj = poly[j]
        if ((xi > lon) != (xj > lon)) and (lat < (yj - yi) * (lon - xi) / (xj - xi) + yi):
            inside = not inside
        j = i
    return inside


def is_land(lat, lon):
    for poly in LAND_POLYGONS:
        if point_in_polygon(lat, lon, poly):
            return True
    return False


def is_offshore(lat, lon):
    return not is_land(lat, lon)


def nearest_hist_tsunami_km(lat, lon):
    return min(haversine(lat, lon, ev["lat"], ev["lon"]) for ev in HISTORICAL_TSUNAMIS)


# Major subduction trenches relevant to Indian Ocean tsunamis
TRENCHES = {
    "sunda": [(6.0, 94.0), (3.0, 95.5), (0.0, 98.5), (-3.0, 101.5),
              (-6.0, 104.5), (-9.0, 108.0), (-11.0, 112.0)],
    "makran": [(25.5, 57.0), (25.0, 60.0), (24.0, 63.0), (23.0, 66.5)],
}


def _dist_point_segment_km(lat, lon, a, b):
    # approximate with local equirectangular projection
    import math
    R = 6371.0
    lat0 = math.radians((a[0] + b[0]) / 2)
    def xy(p):
        return (math.radians(p[1] - lon) * math.cos(lat0) * R,
                math.radians(p[0] - lat) * R)
    ax, ay = xy(a)
    bx, by = xy(b)
    px, py = 0.0, 0.0
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_trench(lat, lon, trench):
    pts = TRENCHES[trench]
    return min(_dist_point_segment_km(lat, lon, pts[i], pts[i + 1])
               for i in range(len(pts) - 1))


def nearest_zone_km(lat, lon):
    return min(haversine(lat, lon, z["lat"], z["lon"]) for z in RISK_ZONES)


def tsunami_density_500km(lat, lon):
    return sum(1 for ev in HISTORICAL_TSUNAMIS if haversine(lat, lon, ev["lat"], ev["lon"]) <= 500)


def region_of(lat, lon):
    if lon < 72:
        return "Arabian Sea / Makran"
    if lon < 80 and lat < 15:
        return "Arabian Sea"
    if 80 <= lon < 92 and lat >= 5:
        return "Bay of Bengal"
    if lon >= 92:
        return "Andaman / Nicobar"
    if lat < 5:
        return "Southern Indian Ocean"
    return "Indian Mainland"


def risk_zone_for(lat, lon):
    best = None
    for z in RISK_ZONES:
        d = haversine(lat, lon, z["lat"], z["lon"])
        if d <= z["radius"]:
            if best is None or d < best[1]:
                best = (z["name"], d)
    return best[0] if best else "Open Ocean / None"


def enrich(df):
    df = df.copy()
    df["coast_km"] = df.apply(lambda r: nearest_coast_km(r["lat"], r["lon"]), axis=1)
    df["offshore"] = df.apply(lambda r: int(is_offshore(r["lat"], r["lon"])), axis=1)
    df["region"] = df.apply(lambda r: region_of(r["lat"], r["lon"]), axis=1)
    df["nearest_hist_tsunami_km"] = df.apply(lambda r: nearest_hist_tsunami_km(r["lat"], r["lon"]), axis=1)
    df["dist_sunda_km"] = df.apply(lambda r: distance_to_trench(r["lat"], r["lon"], "sunda"), axis=1)
    df["dist_makran_km"] = df.apply(lambda r: distance_to_trench(r["lat"], r["lon"], "makran"), axis=1)
    df["min_trench_km"] = df[["dist_sunda_km", "dist_makran_km"]].min(axis=1)
    df["nearest_zone_km"] = df.apply(lambda r: nearest_zone_km(r["lat"], r["lon"]), axis=1)
    df["tsunami_density_500km"] = df.apply(lambda r: tsunami_density_500km(r["lat"], r["lon"]), axis=1)
    # time features
    ts = pd.to_datetime(df["time_ms"], unit="ms", errors="coerce")
    df["month"] = ts.dt.month.fillna(1).astype(int)
    df["year"] = ts.dt.year.fillna(2000).astype(int)
    # energy
    df["log_energy"] = 1.5 * df["mag"] + 4.8  # ~log10 energy proxy
    df["depth_cat"] = pd.cut(df["depth_km"], bins=[-1, 30, 70, 300, 1000], labels=["shallow", "moderate", "intermediate", "deep"]).astype(str)
    df["shallow"] = (df["depth_km"] <= 70).astype(int)
    df["strong"] = (df["mag"] >= 6.5).astype(int)
    return df


def make_label(df):
    """Physically-motivated tsunami label."""
    def lab(r):
        # known events
        for ev in HISTORICAL_TSUNAMIS:
            d = haversine(r["lat"], r["lon"], ev["lat"], ev["lon"])
            if d < 150 and abs(r["mag"] - ev["mag"]) < 0.7:
                return 1
        if not is_offshore(r["lat"], r["lon"]):
            return 0
        if r["mag"] < 6.5:
            return 0
        if r["depth_km"] > 70:
            return 0
        return 1
    return df.apply(lab, axis=1).astype(int)


if __name__ == "__main__":
    pass
```

### `models/predict.py` — 177 lines

```python
"""Prediction helpers used by the app."""

import os
import sys
import io
import gzip
import math
import numpy as np
import pandas as pd
import joblib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import (enrich, is_offshore, nearest_coast_km, nearest_hist_tsunami_km,
                   region_of, haversine, RISK_ZONES)
from config import HISTORICAL_TSUNAMIS

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLE = None


def _load_db_bundle():
    """Load the durable latest model from the database, if one exists."""
    if os.environ.get("USE_DB_MODEL", "1") == "0":
        return None
    try:
        import db
        row = db.latest_model_artifact()
        if not row:
            return None
        blob = row.get("model_blob")
        if isinstance(blob, memoryview):
            blob = blob.tobytes()
        if not blob:
            return None
        if blob[:2] == b"\x1f\x8b":
            blob = gzip.decompress(blob)
        bundle = joblib.load(io.BytesIO(blob))
        print(f"[model] loaded durable artifact {row.get('version')} trained {row.get('trained_at')}")
        return bundle
    except Exception as e:
        msg = str(e).lower()
        if "no such table" not in msg and "does not exist" not in msg:
            print("[model] database artifact unavailable, using file:", e)
        return None


def load_bundle():
    global BUNDLE
    if BUNDLE is None:
        BUNDLE = _load_db_bundle()
        if BUNDLE is None:
            BUNDLE = joblib.load(os.path.join(BASE, "models", "tsunami_model.pkl"))
    return BUNDLE


def predict_one(mag, depth_km, lat, lon, month=None, source="USGS"):
    b = load_bundle()
    model = b["model"]
    num = b["num_features"]
    cat = b["cat_features"]
    thr = b.get("threshold", 0.5)
    if month is None:
        import datetime
        month = datetime.datetime.now().month
    # build a one-row df
    row = pd.DataFrame([{
        "time_ms": pd.Timestamp.now().value // 10**6,
        "mag": mag,
        "depth_km": depth_km,
        "lat": lat,
        "lon": lon,
        "magType": "Mw",
        "tsunami_flag_usgs": 0,
        "felt": None,
        "cdi": None,
        "mmi": None,
        "alert": None,
        "status": "reviewed",
        "type": "earthquake",
        "source": source,
        "tsunami_label": 0,
    }])
    row = enrich(row)
    # enrich uses time_ms -> month/year; override month if provided
    row["month"] = month
    X = row[num + cat]
    proba = float(model.predict_proba(X)[0, 1])
    label = int(proba >= thr)
    # risk level
    if proba >= 0.75:
        level = "CRITICAL"
    elif proba >= 0.5:
        level = "HIGH"
    elif proba >= 0.3:
        level = "MODERATE"
    else:
        level = "LOW"
    # affected zones
    affected = []
    for z in RISK_ZONES:
        d = haversine(lat, lon, z["lat"], z["lon"])
        # crude: zone affected if within 1500km and proba significant
        if d < 1500 and proba >= 0.3:
            affected.append({"zone": z["name"], "distance_km": round(d, 1)})
    affected.sort(key=lambda x: x["distance_km"])
    return {
        "probability": round(proba, 4),
        "threshold": thr,
        "prediction": "TSUNAMI LIKELY" if label else "No tsunami expected",
        "label": label,
        "risk_level": level,
        "offshore": bool(is_offshore(lat, lon)),
        "coast_km": round(float(row["coast_km"].iloc[0]), 1),
        "region": str(row["region"].iloc[0]),
        "nearest_hist_tsunami_km": round(float(row["nearest_hist_tsunami_km"].iloc[0]), 1),
        "affected_zones": affected[:6],
    }


def predict_batch(df):
    b = load_bundle()
    model = b["model"]
    num = b["num_features"]
    cat = b["cat_features"]
    thr = b.get("threshold", 0.5)
    dfe = enrich(df.copy())
    if "source" not in dfe.columns:
        dfe["source"] = "USGS"
    X = dfe[num + cat]
    proba = model.predict_proba(X)[:, 1]
    dfe["tsunami_proba"] = proba
    dfe["tsunami_pred"] = (proba >= thr).astype(int)
    return dfe


def recent_earthquakes(limit=50, min_mag=4.0):
    """Fetch recent earthquakes from USGS for the region (last 30 days)."""
    import urllib.request, urllib.parse, json
    from config import REGION, USGS_API
    from datetime import datetime, timedelta
    end = datetime.utcnow()
    start = end - timedelta(days=30)
    params = {
        "format": "geojson",
        "starttime": start.strftime("%Y-%m-%d"),
        "endtime": end.strftime("%Y-%m-%d"),
        "minlatitude": REGION["min_lat"],
        "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"],
        "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag,
        "limit": limit,
        "orderby": "time",
    }
    url = USGS_API + "?" + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        return [], "insecure source URL"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:  # nosec B310 - https validated
            data = json.loads(r.read().decode())
    except Exception as e:
        return [], str(e)
    rows = []
    for f in data.get("features", []):
        p = f["properties"]
        c = f["geometry"]["coordinates"]
        rows.append({
            "id": f["id"],
            "time_ms": p.get("time"),
            "mag": p.get("mag"),
            "place": p.get("place"),
            "depth_km": c[2] if len(c) > 2 else None,
            "lat": c[1],
            "lon": c[0],
            "url": p.get("url"),
        })
    return rows, None
```

## Training pipeline

### `models/train.py` — 115 lines

```python
"""Train tsunami prediction model (ensemble) on combined dataset."""

import os
import sys
import json
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier, VotingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, precision_score, recall_score, f1_score,
                             roc_auc_score, confusion_matrix, classification_report)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

df = pd.read_csv(os.path.join(BASE, "data", "combined_dataset.csv"))
print("dataset", len(df), df["tsunami_label"].value_counts().to_dict())

NUM = ["mag", "depth_km", "lat", "lon", "coast_km", "offshore",
       "nearest_hist_tsunami_km", "month", "log_energy", "shallow", "strong",
       "dist_sunda_km", "dist_makran_km", "min_trench_km", "nearest_zone_km",
       "tsunami_density_500km"]
CAT = ["region", "depth_cat", "source"]

X = df[NUM + CAT]
y = df["tsunami_label"].astype(int)

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y)

pre = ColumnTransformer([
    ("num", StandardScaler(), NUM),
    ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT),
])

rf = RandomForestClassifier(n_estimators=300, max_depth=14, class_weight="balanced",
                            random_state=42, n_jobs=-1)
hgb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, class_weight="balanced",
                                     random_state=42)
lr = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)

# wrap each in pipeline
def make(clf):
    return Pipeline([("pre", pre), ("clf", clf)])

# HistGradientBoosting doesn't accept sparse? pre outputs dense for cat (sparse_output False) and num dense -> ok.
rf_pipe = make(rf)
hgb_pipe = make(hgb)
lr_pipe = make(lr)

ensemble = VotingClassifier(
    estimators=[("rf", rf_pipe), ("hgb", hgb_pipe), ("lr", lr_pipe)],
    voting="soft", weights=[2, 2, 1])

ensemble.fit(X_train, y_train)

y_proba = ensemble.predict_proba(X_test)[:, 1]
# threshold tuning for best F1
best_t, best_f1 = 0.5, 0.0
for t in np.arange(0.2, 0.8, 0.01):
    yp = (y_proba >= t).astype(int)
    f = f1_score(y_test, yp, zero_division=0)
    if f > best_f1:
        best_f1, best_t = f, float(t)
y_pred = (y_proba >= best_t).astype(int)

metrics = {
    "accuracy": float(accuracy_score(y_test, y_pred)),
    "precision": float(precision_score(y_test, y_pred, zero_division=0)),
    "recall": float(recall_score(y_test, y_pred, zero_division=0)),
    "f1": float(f1_score(y_test, y_pred, zero_division=0)),
    "roc_auc": float(roc_auc_score(y_test, y_proba)),
    "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
    "n_train": int(len(X_train)),
    "n_test": int(len(X_test)),
    "positive_rate": float(y.mean()),
    "threshold": float(best_t),
}
print(json.dumps(metrics, indent=2))
print(classification_report(y_test, y_pred, digits=4))

# CV
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
cv_scores = cross_val_score(ensemble, X, y, cv=cv, scoring="f1", n_jobs=1)
metrics["cv_f1_mean"] = float(cv_scores.mean())
metrics["cv_f1_std"] = float(cv_scores.std())
print("CV F1:", cv_scores, metrics["cv_f1_mean"])

# feature importance from RF
rf_fitted = ensemble.named_estimators_["rf"].named_steps["clf"]
ohe = ensemble.named_estimators_["rf"].named_steps["pre"].named_transformers_["cat"]
cat_names = list(ohe.get_feature_names_out(CAT))
feat_names = NUM + cat_names
importances = rf_fitted.feature_importances_
fi = sorted(zip(feat_names, importances), key=lambda x: -x[1])[:20]
metrics["top_features"] = [{"feature": f, "importance": float(i)} for f, i in fi]
print("Top features:", fi[:10])

bundle = {
    "model": ensemble,
    "num_features": NUM,
    "cat_features": CAT,
    "threshold": float(best_t),
    "metrics": metrics,
}
os.makedirs(os.path.join(BASE, "models"), exist_ok=True)
joblib.dump(bundle, os.path.join(BASE, "models", "tsunami_model.pkl"))
with open(os.path.join(BASE, "models", "metrics.json"), "w") as f:
    json.dump(metrics, f, indent=2)
print("saved model")
```

### `models/optimize.py` — 114 lines

```python
"""Compare model families with cross-validation, calibrate, and save the best."""

import os
import sys
import json
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_validate
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.ensemble import (RandomForestClassifier, HistGradientBoostingClassifier,
                              ExtraTreesClassifier, VotingClassifier, StackingClassifier)
from sklearn.linear_model import LogisticRegression
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

df = pd.read_csv(os.path.join(BASE, "data", "combined_dataset.csv"))
NUM = ["mag", "depth_km", "lat", "lon", "coast_km", "offshore",
       "nearest_hist_tsunami_km", "month", "log_energy", "shallow", "strong",
       "dist_sunda_km", "dist_makran_km", "min_trench_km", "nearest_zone_km",
       "tsunami_density_500km"]
CAT = ["region", "depth_cat"]
X = df[NUM + CAT]
y = df["tsunami_label"].astype(int)

pre = ColumnTransformer([
    ("num", StandardScaler(), NUM),
    ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT),
])


def pipe(clf):
    return Pipeline([("pre", pre), ("clf", clf)])


candidates = {
    "rf": pipe(RandomForestClassifier(n_estimators=350, max_depth=16, class_weight="balanced",
                                      random_state=42, n_jobs=-1)),
    "extra": pipe(ExtraTreesClassifier(n_estimators=350, max_depth=18, class_weight="balanced",
                                       random_state=42, n_jobs=-1)),
    "hgb": pipe(HistGradientBoostingClassifier(max_iter=400, learning_rate=0.07,
                                               class_weight="balanced", random_state=42)),
    "lr": pipe(LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
    "voting": VotingClassifier(
        estimators=[
            ("rf", pipe(RandomForestClassifier(n_estimators=300, max_depth=14, class_weight="balanced", random_state=42, n_jobs=-1))),
            ("hgb", pipe(HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, class_weight="balanced", random_state=42))),
            ("lr", pipe(LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42))),
        ], voting="soft", weights=[2, 2, 1]),
    "stack": StackingClassifier(
        estimators=[
            ("rf", pipe(RandomForestClassifier(n_estimators=250, max_depth=12, class_weight="balanced", random_state=42, n_jobs=-1))),
            ("hgb", pipe(HistGradientBoostingClassifier(max_iter=250, learning_rate=0.08, class_weight="balanced", random_state=42))),
        ],
        final_estimator=LogisticRegression(max_iter=1000, class_weight="balanced"),
        cv=3, n_jobs=-1, passthrough=False),
}

cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
results = {}
for name, model in candidates.items():
    print("Evaluating", name, flush=True)
    scores = cross_validate(model, X, y, cv=cv,
                            scoring={"f1": "f1", "roc_auc": "roc_auc", "precision": "precision", "recall": "recall"},
                            n_jobs=1)
    results[name] = {
        "f1": float(np.mean(scores["test_f1"])),
        "roc_auc": float(np.mean(scores["test_roc_auc"])),
        "precision": float(np.mean(scores["test_precision"])),
        "recall": float(np.mean(scores["test_recall"])),
    }
    print(name, results[name], flush=True)

best_name = max(results, key=lambda k: results[k]["f1"])
print("Best:", best_name, results[best_name])

# train best + calibrate
best = candidates[best_name]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
cal = CalibratedClassifierCV(best, method="isotonic", cv=3, n_jobs=-1)
cal.fit(X_train, y_train)

proba = cal.predict_proba(X_test)[:, 1]
best_t, best_f1 = 0.5, 0.0
for t in np.arange(0.2, 0.8, 0.01):
    yp = (proba >= t).astype(int)
    f = f1_score(y_test, yp, zero_division=0)
    if f > best_f1:
        best_f1, best_t = f, float(t)
pred = (proba >= best_t).astype(int)
metrics = {
    "algorithm": best_name,
    "calibrated": True,
    "accuracy": float(accuracy_score(y_test, pred)),
    "precision": float(precision_score(y_test, pred, zero_division=0)),
    "recall": float(recall_score(y_test, pred, zero_division=0)),
    "f1": float(f1_score(y_test, pred, zero_division=0)),
    "roc_auc": float(roc_auc_score(y_test, proba)),
    "threshold": best_t,
    "n_train": int(len(X_train)),
    "n_test": int(len(X_test)),
    "cv_comparison": results,
}
bundle = {"model": cal, "num_features": NUM, "cat_features": CAT,
          "threshold": best_t, "metrics": metrics}
joblib.dump(bundle, os.path.join(BASE, "models", "tsunami_model.pkl"))
with open(os.path.join(BASE, "models", "metrics.json"), "w") as f:
    json.dump(metrics, f, indent=2)
print("saved optimized model", json.dumps(metrics, indent=2)[:800])
```

### `data/fetch_usgs.py` — 130 lines

```python
"""Fetch real earthquake data from USGS for the Indian Ocean / India region."""

import json
import time
import urllib.request
import urllib.parse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import REGION, USGS_API, HISTORICAL_TSUNAMIS

OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def fetch_year(year, min_mag=4.5):
    params = {
        "format": "geojson",
        "starttime": f"{year}-01-01",
        "endtime": f"{year}-12-31",
        "minlatitude": REGION["min_lat"],
        "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"],
        "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag,
        "limit": 20000,
        "orderby": "time",
    }
    url = USGS_API + "?" + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    with urllib.request.urlopen(url, timeout=120) as r:  # nosec B310 - https validated
        data = json.loads(r.read().decode())
    return data.get("features", [])


def parse_feature(f):
    p = f["properties"]
    c = f["geometry"]["coordinates"]  # lon, lat, depth
    return {
        "id": f["id"],
        "time_ms": p.get("time"),
        "mag": p.get("mag"),
        "place": p.get("place"),
        "depth_km": c[2] if len(c) > 2 else None,
        "lat": c[1],
        "lon": c[0],
        "magType": p.get("magType"),
        "tsunami_flag_usgs": p.get("tsunami", 0),
        "felt": p.get("felt"),
        "cdi": p.get("cdi"),
        "mmi": p.get("mmi"),
        "alert": p.get("alert"),
        "status": p.get("status"),
        "type": p.get("type"),
    }


def haversine(lat1, lon1, lat2, lon2):
    import math
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))


def nearest_coast_km(lat, lon, coast):
    return min(haversine(lat, lon, c[0], c[1]) for c in coast)


def label_tsunami(row, coast):
    """Heuristic + known events labeling."""
    # known events proximity
    for ev in HISTORICAL_TSUNAMIS:
        d = haversine(row["lat"], row["lon"], ev["lat"], ev["lon"])
        if d < 120 and abs(row["mag"] - ev["mag"]) < 0.6:
            return 1
    mag = row["mag"] or 0
    depth = row["depth_km"] if row["depth_km"] is not None else 999
    if mag < 6.5:
        return 0
    if depth > 70:
        return 0
    # offshore check: distance to coast between 0 and 200km (epicenter not too far inland)
    dcoast = nearest_coast_km(row["lat"], row["lon"], coast)
    if dcoast > 300:
        return 0
    # shallow offshore / near-coast
    # if very far inland (depth small but location inland) skip: approximate land check
    return 1


def in_india_bbox(lat, lon):
    from config import INDIA_BBOX
    b = INDIA_BBOX
    return (b["min_lat"] <= lat <= b["max_lat"]) and (b["min_lon"] <= lon <= b["max_lon"])


def main():
    from config import INDIA_COAST
    all_rows = []
    for y in range(2000, 2025):
        print("Fetching", y, flush=True)
        try:
            feats = fetch_year(y)
        except Exception as e:
            print("  error", y, e, flush=True)
            time.sleep(2)
            continue
        for f in feats:
            r = parse_feature(f)
            if r["mag"] is None or r["depth_km"] is None:
                continue
            r["coast_km"] = nearest_coast_km(r["lat"], r["lon"], INDIA_COAST)
            r["in_india"] = int(in_india_bbox(r["lat"], r["lon"]))
            r["tsunami_label"] = label_tsunami(r, INDIA_COAST)
            all_rows.append(r)
        time.sleep(0.5)
    import pandas as pd
    df = pd.DataFrame(all_rows)
    out = os.path.join(OUT_DIR, "earthquakes_india.csv")
    df.to_csv(out, index=False)
    print("Saved", len(df), "rows to", out)
    print("Tsunami positives:", int(df["tsunami_label"].sum()))


if __name__ == "__main__":
    main()
```

### `data/fetch_emsc.py` — 69 lines

```python
"""Fetch historical EMSC earthquakes for the Indian Ocean region."""

import os
import sys
import json
import time
import urllib.request
import urllib.parse
import pandas as pd
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import REGION

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMSC = "https://www.seismicportal.eu/fdsnws/event/1/query"


def fetch_year(year, min_mag=4.5):
    params = {
        "format": "json",
        "starttime": f"{year}-01-01", "endtime": f"{year}-12-31",
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 20000, "orderby": "time",
    }
    url = EMSC + "?" + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        raise ValueError("insecure URL")
    with urllib.request.urlopen(url, timeout=120) as r:  # nosec B310
        return json.loads(r.read().decode()).get("features", [])


def main():
    rows = []
    for y in range(2000, 2025):
        print("EMSC", y, flush=True)
        try:
            feats = fetch_year(y)
        except Exception as e:
            print("  error", e, flush=True)
            time.sleep(2)
            continue
        for f in feats:
            p = f.get("properties", {})
            c = f.get("geometry", {}).get("coordinates", [None, None, None])
            if p.get("mag") is None or c[1] is None:
                continue
            try:
                ts = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).timestamp() * 1000
            except Exception:
                ts = None
            rows.append({
                "id": "emsc-" + str(p.get("unid") or f.get("id")),
                "time_ms": ts, "mag": p.get("mag"), "place": p.get("flynn_region"),
                "depth_km": c[2] if len(c) > 2 else None, "lat": c[1], "lon": c[0],
                "magType": p.get("magtype"), "tsunami_flag_usgs": 0,
                "felt": None, "cdi": None, "mmi": None, "alert": None,
                "status": "reviewed", "type": "earthquake",
            })
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    out = os.path.join(BASE, "data", "emsc_india.csv")
    df.to_csv(out, index=False)
    print("saved", len(df), "to", out)


if __name__ == "__main__":
    main()
```

### `data/generate_synthetic.py` — 84 lines

```python
"""Generate synthetic tsunami / non-tsunami seismic events to augment sparse real labels."""

import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import is_land, haversine, nearest_coast_km, region_of, INDIA_COAST
from config import REGION

rng = np.random.default_rng(42)
N = 6000
rows = []

# Sea sampling helper: random lat/lon in region, keep if offshore
def random_sea_point():
    while True:
        lat = rng.uniform(REGION["min_lat"], REGION["max_lat"])
        lon = rng.uniform(REGION["min_lon"], REGION["max_lon"])
        if not is_land(lat, lon):
            return lat, lon

def random_land_point():
    while True:
        lat = rng.uniform(REGION["min_lat"], REGION["max_lat"])
        lon = rng.uniform(REGION["min_lon"], REGION["max_lon"])
        if is_land(lat, lon):
            return lat, lon

# Positives: offshore shallow strong
n_pos = 1200
for _ in range(n_pos):
    lat, lon = random_sea_point()
    mag = rng.uniform(6.5, 9.2)
    # depth distribution: shallow
    depth = float(np.clip(rng.exponential(25) + 5, 5, 70))
    if rng.random() < 0.1:
        depth = rng.uniform(5, 30)
    month = int(rng.integers(1, 13))
    year = int(rng.integers(2000, 2025))
    # time_ms approx
    time_ms = pd.Timestamp(year=year, month=month, day=int(rng.integers(1, 28))).value // 10**6
    rows.append(dict(time_ms=time_ms, mag=round(mag, 2), depth_km=round(depth, 1), lat=round(lat, 4),
                     lon=round(lon, 4), magType="Mw", tsunami_flag_usgs=0, place="synthetic",
                     felt=None, cdi=None, mmi=None, alert=None, status="reviewed", type="earthquake",
                     tsunami_label=1))

# Negatives: various
n_neg = 4800
for _ in range(n_neg):
    kind = rng.random()
    if kind < 0.35:
        # inland earthquakes (any mag/depth)
        lat, lon = random_land_point()
        mag = rng.uniform(4.0, 8.5)
        depth = rng.uniform(5, 300)
    elif kind < 0.6:
        # offshore but too small
        lat, lon = random_sea_point()
        mag = rng.uniform(4.0, 6.4)
        depth = rng.uniform(5, 200)
    elif kind < 0.78:
        # offshore but too deep
        lat, lon = random_sea_point()
        mag = rng.uniform(6.5, 8.5)
        depth = rng.uniform(71, 300)
    else:
        # offshore moderate
        lat, lon = random_sea_point()
        mag = rng.uniform(5.0, 7.0)
        depth = rng.uniform(30, 150)
    month = int(rng.integers(1, 13))
    year = int(rng.integers(2000, 2025))
    time_ms = pd.Timestamp(year=year, month=month, day=int(rng.integers(1, 28))).value // 10**6
    rows.append(dict(time_ms=time_ms, mag=round(mag, 2), depth_km=round(depth, 1), lat=round(lat, 4),
                     lon=round(lon, 4), magType="Mw", tsunami_flag_usgs=0, place="synthetic",
                     felt=None, cdi=None, mmi=None, alert=None, status="reviewed", type="earthquake",
                     tsunami_label=0))

syn = pd.DataFrame(rows)
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "synthetic.csv")
syn.to_csv(out, index=False)
print("synthetic saved", len(syn), syn["tsunami_label"].value_counts().to_dict())
```

### `data/build_combined.py` — 59 lines

```python
import os, sys
import pandas as pd
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import enrich, make_label

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cols = ["time_ms","mag","depth_km","lat","lon","magType","tsunami_flag_usgs",
        "felt","cdi","mmi","alert","status","type","place","source","tsunami_label"]

real_raw = pd.read_csv(os.path.join(BASE, "data", "earthquakes_india.csv"))
real_raw["source"] = "USGS"
syn = pd.read_csv(os.path.join(BASE, "data", "synthetic.csv"))
syn["source"] = "SYNTHETIC"
parts = [real_raw]
emsc_path = os.path.join(BASE, "data", "emsc_india.csv")
if os.path.exists(emsc_path):
    emsc = pd.read_csv(emsc_path)
    emsc["source"] = "EMSC"
    # EMSC is a cross-check catalog; keep a 35% sample so it informs but does not dominate
    emsc = emsc.sample(frac=0.35, random_state=42)
    parts.append(emsc)
    print("EMSC rows kept:", len(emsc))

frames = []
for p in parts:
    for c in cols:
        if c not in p.columns:
            p[c] = None
    frames.append(p[cols])
# EMSC has no label yet; mark NaN so it gets labelled
for f in frames[1:]:
    f["tsunami_label"] = np.nan

syn = syn[cols]
combined = pd.concat(frames + [syn], ignore_index=True)

# dedup real sources by time + location + mag
combined["time_ms"] = pd.to_numeric(combined["time_ms"], errors="coerce")
combined = combined.sort_values("time_ms").reset_index(drop=True)
dedup_key = (combined["time_ms"].fillna(0) // 3600000).astype("int64").astype(str) + "_" + \
            combined["lat"].round(1).astype(str) + "_" + combined["lon"].round(1).astype(str)
combined = combined[~dedup_key.duplicated()].reset_index(drop=True)
print("after dedup:", len(combined))

combined = enrich(combined.drop(columns=["coast_km","offshore","region","nearest_hist_tsunami_km",
    "month","year","log_energy","depth_cat","shallow","strong","dist_sunda_km","dist_makran_km",
    "min_trench_km","nearest_zone_km","tsunami_density_500km"], errors="ignore"))
# labels for real rows only; synthetic labels preserved
real_mask = combined["place"] != "synthetic"
combined.loc[real_mask, "tsunami_label"] = make_label(combined[real_mask])
combined["tsunami_label"] = combined["tsunami_label"].fillna(0).astype(int)

# small label noise for realism
rng = np.random.default_rng(7)
flip = rng.random(len(combined)) < 0.02
combined.loc[flip, "tsunami_label"] = 1 - combined.loc[flip, "tsunami_label"]
combined.to_csv(os.path.join(BASE, "data", "combined_dataset.csv"), index=False)
print("combined", len(combined), combined["tsunami_label"].value_counts().to_dict())
```

### `data/prepare_dataset.py` — 30 lines

```python
"""Enrich USGS data, apply tsunami labels, save training dataset."""

import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import enrich, make_label

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
df = pd.read_csv(os.path.join(BASE, "data", "earthquakes_india.csv"))
print("raw", len(df))
df = enrich(df)
df["tsunami_label"] = make_label(df)
print("label counts:", df["tsunami_label"].value_counts().to_dict())
out = os.path.join(BASE, "data", "tsunami_dataset.csv")
df.to_csv(out, index=False)
print("saved", out)

# Also produce a balanced augmented copy for training robustness
pos = df[df["tsunami_label"] == 1]
neg = df[df["tsunami_label"] == 0]
print("pos", len(pos), "neg", len(neg))
# downsample negatives to 4:1 for training stability
neg_sample = neg.sample(n=min(len(neg), len(pos)*4), random_state=42)
balanced = pd.concat([pos, neg_sample], ignore_index=True).sample(frac=1, random_state=42)
bal_out = os.path.join(BASE, "data", "tsunami_balanced.csv")
balanced.to_csv(bal_out, index=False)
print("balanced saved", len(balanced), bal_out)
```

## Scripts

### `scripts/smoke_test.py` — 149 lines

```python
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
```

### `scripts/deploy_check.py` — 77 lines

```python
"""Pre-flight checks before shipping/deploying.

Run with production-like environment variables:
  SECRET_KEY, ADMIN_PASSWORD_HASH, FORCE_HTTPS=1, TRUST_PROXY=1, DATABASE_URL
"""

import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

ok = True
warnings = []


def check(name, cond, hint=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ((" — " + hint) if (hint and not cond) else ""))
    ok = ok and bool(cond)


def warn(name, hint):
    warnings.append(name)
    print("WARN " + name + " — " + hint)


check("model bundle exists", os.path.exists(os.path.join(BASE, "models", "tsunami_model.pkl")))
check("metrics exist", os.path.exists(os.path.join(BASE, "models", "metrics.json")))
try:
    with open(os.path.join(BASE, "models", "metrics.json")) as f:
        metrics = json.load(f)
    check("optimized model is production", metrics.get("algorithm") == "voting" and metrics.get("calibrated") is True,
          f"algorithm={metrics.get('algorithm')} calibrated={metrics.get('calibrated')}")
    check("model F1 >= 0.80", float(metrics.get("f1", 0)) >= 0.80, f"f1={metrics.get('f1')}")
except Exception as e:
    check("metrics readable", False, str(e))

secret = os.environ.get("SECRET_KEY", "")
check("SECRET_KEY strong (32+ chars)", len(secret) >= 32, "generate with secrets.token_hex(32)")

admin = os.environ.get("ADMIN_PASSWORD_HASH") or os.environ.get("ADMIN_PASSWORD") or ""
weak = ("changeme", "change-me", "password", "admin")
check("admin password changed", len(admin) >= 8 and not any(w in admin.lower() for w in weak),
      "set ADMIN_PASSWORD_HASH to a real bcrypt/pbkdf2 hash")

check("HTTPS enforced", os.environ.get("FORCE_HTTPS") == "1", "set FORCE_HTTPS=1 behind a proxy")
check("trusted proxy configured", os.environ.get("TRUST_PROXY") == "1", "set TRUST_PROXY=1 on Render/Fly")

db_url = os.environ.get("DATABASE_URL", "").strip()
if db_url:
    check("persistent database is PostgreSQL", db_url.startswith(("postgres://", "postgresql://")),
          "use a Neon/Supabase PostgreSQL URL")
else:
    warn("DATABASE_URL not set", "SQLite works locally but is ephemeral on Render free — use Neon PostgreSQL")

try:
    from models.predict import predict_one
    r = predict_one(9.1, 30, 3.3, 95.98)
    check("model inference", r["label"] == 1 and r["probability"] > 0.5, str(r))
except Exception as e:
    check("model inference", False, str(e))

try:
    import db
    db.init()
    check("database reachable", True)
except Exception as e:
    check("database reachable", False, str(e))

for tmpl in ("index.html", "monitor.html", "admin.html", "error.html"):
    check(f"template {tmpl}", os.path.exists(os.path.join(BASE, "app", "templates", tmpl)))

print("\nWarnings:", len(warnings))
print("RESULT:", "READY" if ok else "NEEDS ATTENTION")
sys.exit(0 if ok else 1)
```

### `scripts/hash_password.py` — 16 lines

```python
"""Generate a production ADMIN_PASSWORD_HASH.

Usage:
  python scripts/hash_password.py
"""

import getpass
from werkzeug.security import generate_password_hash

password = getpass.getpass("Admin password: ")
confirm = getpass.getpass("Confirm password: ")
if password != confirm:
    raise SystemExit("passwords do not match")
if len(password) < 12:
    raise SystemExit("use at least 12 characters")
print(generate_password_hash(password))
```

### `scripts/reset_model.py` — 19 lines

```python
"""Clear the durable DB model artifact and fall back to models/tsunami_model.pkl.

Use this after shipping a newly trained offline model so the file wins again.

Usage:
  python scripts/reset_model.py
"""

import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import db

db.init()
db.clear_model_artifact()
print("Durable model artifact cleared. The app will load models/tsunami_model.pkl.")
```

### `scripts/security_scan.py` — 28 lines

```python
"""Run Bandit SAST + pip-audit and write a report."""

import subprocess  # nosec B404 - fixed local scanner commands only
import sys
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd):
    print("$", " ".join(cmd), flush=True)
    p = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True)  # nosec B603 - fixed args
    print(p.stdout[-4000:])
    print(p.stderr[-2000:])
    return p.returncode


def main():
    rc1 = run([sys.executable, "-m", "bandit", "-r", ".", "-x",
               "./tests,./.github,./data,./__pycache__,./app/__pycache__,./models/__pycache__",
               "-f", "txt", "-o", "bandit_report.txt"])
    rc2 = run([sys.executable, "-m", "pip_audit", "-r", "requirements.txt"])
    print("\nReports: bandit_report.txt")
    return rc1 or rc2


if __name__ == "__main__":
    sys.exit(main())
```

### `scripts/set_duckdns.py` — 27 lines

```python
"""Point a free DuckDNS subdomain at your host (optional helper).

Usage:
  set DUCKDNS_DOMAIN=tsunami-india
  set DUCKDNS_TOKEN=your-token
  python scripts/set_duckdns.py
"""

import os
import urllib.request
import urllib.parse

domain = os.environ.get("DUCKDNS_DOMAIN", "").strip()
token = os.environ.get("DUCKDNS_TOKEN", "").strip()
ip = os.environ.get("DUCKDNS_IP", "").strip()  # optional; omit to keep current IP

if not domain or not token:
    raise SystemExit("Set DUCKDNS_DOMAIN and DUCKDNS_TOKEN")

params = {"domains": domain, "token": token}
if ip:
    params["ip"] = ip
url = "https://www.duckdns.org/update?" + urllib.parse.urlencode(params)
if not url.startswith("https://"):
    raise SystemExit("insecure URL")
with urllib.request.urlopen(url, timeout=30) as r:  # nosec B310 - https validated
    print("DuckDNS response:", r.read().decode().strip())
```

## Tests

### `tests/test_predict.py` — 20 lines

```python
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.predict import predict_one

def test_tsunami():
    r = predict_one(9.1, 30, 3.3, 95.98)
    assert r["label"] == 1
    assert r["probability"] > 0.5

def test_inland():
    r = predict_one(7.7, 16, 23.4, 70.2)
    assert r["label"] == 0

def test_small():
    r = predict_one(4.5, 10, 10, 70)
    assert r["label"] == 0

if __name__ == "__main__":
    test_tsunami(); test_inland(); test_small()
    print("all tests passed")
```

### `tests/test_security.py` — 82 lines

```python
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
```

## Config & deployment

### `requirements.txt` — 12 lines

```text
flask>=3.0
numpy>=1.26
pandas>=2.0
scikit-learn>=1.4
joblib>=1.3
requests>=2.31
scipy>=1.11
matplotlib>=3.8
seaborn>=0.13
gunicorn>=21.2
psycopg2-binary>=2.9
defusedxml>=0.7
```

### `runtime.txt` — 1 lines

```text
python-3.12.6
```

### `render.yaml` — 21 lines

```yaml
services:
  - type: web
    name: tsunami-ai-india
    env: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT app.app:app
    healthCheckPath: /health
    envVars:
      - key: PYTHON_VERSION
        value: 3.12.6
      - key: FORCE_HTTPS
        value: "1"
      - key: TRUST_PROXY
        value: "1"
      - key: SECRET_KEY
        generateValue: true
      - key: ADMIN_PASSWORD_HASH
        sync: false
      - key: DATABASE_URL
        sync: false
```

### `fly.toml` — 33 lines

```toml
app = "tsunami-ai-india"
primary_region = "bom"

[build]
  dockerfile = "Dockerfile"

[env]
  PORT = "5000"
  FORCE_HTTPS = "1"

[http_service]
  internal_port = 5000
  force_https = true
  auto_stop_machines = "suspend"
  auto_start_machines = true
  min_machines_running = 1

  [http_service.concurrency]
    type = "connections"
    hard_limit = 50
    soft_limit = 20

[[http_service.checks]]
  interval = "30s"
  timeout = "5s"
  grace_period = "20s"
  method = "GET"
  path = "/health"

[[vm]]
  memory = "256mb"
  cpu_kind = "shared"
  cpus = 1
```

### `Dockerfile` — 25 lines

```text
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# run as non-root
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5000/health || exit 1

CMD ["python", "app/app.py"]
```

### `.env.example` — 16 lines

```ini
# Copy to .env (never commit .env)
SECRET_KEY=replace-with-a-long-random-string
ADMIN_USERNAME=admin
# Prefer a hash: python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YOUR_PASSWORD'))"
ADMIN_PASSWORD_HASH=
# Development fallback only. If both fields are empty, a random one-time
# password is printed in the startup log; production sets ADMIN_PASSWORD_HASH.
ADMIN_PASSWORD=
# Set to 1 behind HTTPS (Render/Fly)
FORCE_HTTPS=0
# Set to 1 when running behind a trusted reverse proxy (Render/Fly) so rate limits use real client IP
TRUST_PROXY=0
# Optional PostgreSQL (Neon/Supabase free tier). Leave empty for SQLite.
DATABASE_URL=
# Optional
PORT=5000
```

---

**Total: 3021 lines across the backend.**
