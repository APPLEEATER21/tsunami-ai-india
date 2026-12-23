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


@app.template_filter("epoch")
def _epoch_filter(value):
    """Render a millisecond epoch from a live feed as a UTC timestamp."""
    try:
        ts = float(value) / 1000.0
        return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime(
            "%d %b %Y · %H:%M UTC")
    except (TypeError, ValueError, OSError, OverflowError):
        return "—"


@app.template_filter("stamp")
def _stamp_filter(value):
    """Render an ISO timestamp from storage as a short UTC label."""
    if value in (None, ""):
        return "—"
    try:
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(text)
        if dt.tzinfo is not None:
            dt = dt.astimezone(datetime.timezone.utc)
        return dt.strftime("%d %b %Y · %H:%M UTC")
    except (TypeError, ValueError):
        return str(value)[:19].replace("T", " ")


@app.template_filter("datefmt")
def _datefmt_filter(value):
    """Render an ISO date as a readable day, month and year."""
    if value in (None, ""):
        return "—"
    try:
        return datetime.date.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return str(value)


@app.template_filter("comma")
def _comma_filter(value):
    """Add thousands separators to integer counts."""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return value


@app.template_filter("ago")
def _ago_filter(value):
    """Render a seconds age as a short human label."""
    try:
        seconds = int(float(value))
    except (TypeError, ValueError):
        return "—"
    if seconds < 0:
        return "—"
    if seconds < 90:
        return f"{seconds}s ago"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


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
    return render_template("predict.html", result=result, form=form, zones=RISK_ZONES,
                           default_month=datetime.datetime.now().month)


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
