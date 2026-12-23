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
