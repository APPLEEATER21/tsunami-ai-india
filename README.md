# TsunamiAI India

AI-powered tsunami early-warning and self-improving research platform focused on India.

## What it does
- **Multi-source real-time ingestion**: USGS, EMSC, GDACS, NOAA tsunami.gov (5-minute scheduler).
- **ML tsunami prediction**: calibrated soft-voting ensemble (RandomForest + HistGradientBoosting + LogisticRegression) with physics-informed features (magnitude, depth, offshore flag, distance to Indian coast, Sunda/Makran trench proximity, historical tsunami density, coastal risk zones).
- **Self-verification & self-training**: predictions are stored, outcomes verified automatically (USGS tsunami flag + NOAA/GDACS alert proximity) or manually, and the model retrains when new verified samples arrive. Every model version is recorded, and the retrained model is persisted in PostgreSQL so it survives free-host restarts and redeploys.
- **Public accountability**: `/performance` shows true positives, false alarms, missed tsunamis, live metrics, model history and per-prediction "retrained" status.
- **Admin dashboard**: source health, sync/verify/retrain actions, prediction review, CSV export.
- **Security**: hashed admin password, rate limits, CSRF, CSP + security headers, input bounds, parameterized SQL, non-root Docker.

## Quick start
```bash
cd tsunami_predictor
pip install -r requirements.txt
python app/app.py
# http://127.0.0.1:5000
```

Admin: `http://127.0.0.1:5000/admin`. Set `ADMIN_PASSWORD` (or `ADMIN_PASSWORD_HASH`) before starting; if neither is set, a random one-time dev password is printed in the startup log. Production must use a password hash.

## Train / refresh data
```bash
python data/fetch_usgs.py
python data/fetch_emsc.py
python data/prepare_dataset.py
python data/generate_synthetic.py
python data/build_combined.py
python models/train.py       # or python models/optimize.py (model search + calibration)
```

## API
```bash
curl -X POST http://127.0.0.1:5000/api/predict \
  -H "Content-Type: application/json" \
  -d '{"mag":9.1,"depth":30,"lat":3.3,"lon":95.98}'
```
More: `/api/recent`, `/api/sources`, `/health`.

## Tests & security
```bash
python tests/test_predict.py
python tests/test_security.py
python scripts/security_scan.py
```

## Deploy free & securely
See [`DEPLOY.md`](DEPLOY.md) for a complete beginner walkthrough: GitHub → Render free web service → Neon free PostgreSQL, with exact commands, hashed admin password setup, verification steps and troubleshooting. `render.yaml` and pinned `requirements.txt` are ready.

## Disclaimer
Research/education prototype. Not an official warning system. Follow INCOIS / NDMA / IMD alerts.
