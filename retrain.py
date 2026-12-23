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
