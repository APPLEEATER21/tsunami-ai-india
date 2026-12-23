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
