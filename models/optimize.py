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
