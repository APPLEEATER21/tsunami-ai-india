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
