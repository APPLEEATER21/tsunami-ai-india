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
