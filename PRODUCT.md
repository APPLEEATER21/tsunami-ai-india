# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two confirmed audiences:

- **Indian coastal residents and the general public** — checking whether a live seismic event poses tsunami risk to their coast, and whether the system's past warnings and failures were real.
- **Evaluators and reviewers** — teachers, judges, or recruiters assessing the project's machine learning, engineering, security, and live demo.

The owner is also the single **admin operator**: monitoring source health, verifying outcomes, and managing retraining. No priority ordering between the two audiences was established; both must be served honestly.

## Product Purpose

TsunamiAI India is a free, self-improving tsunami early-warning research prototype for the Indian coastline. It fuses real-time USGS, EMSC, GDACS, and NOAA tsunami.gov data, scores events with an ML ensemble, maps risk, verifies its own predictions against official outcomes, retrains on verified feedback, and publishes a visible record of successes, false alarms, and misses.

Success means the ingest → predict → verify → retrain → show-the-record loop is live, legible, and honest — credible both to a coastal visitor and to someone evaluating the build. It is not an official warning system.

## Positioning

The defensible combination is India-specific: coastal distance and risk zones, Sunda/Makran trench proximity, historical Indian tsunami events, multi-source fusion, and a public self-verification/self-training record on free infrastructure. A generic global earthquake dashboard could not truthfully claim the same India focus or the visible "we were wrong, here is the retrain" accountability loop.

## Operating Context

- A scheduler inside the single Flask service fetches and deduplicates sources every 5 minutes, batch-scores events, and serves pages from a warm cache.
- Predictions are stored; outcomes are verified after 24 hours from USGS tsunami flags and NOAA/GDACS alert proximity, or manually by the admin. Verified samples trigger retraining; every model version is recorded and persisted in the database.
- Public surfaces: Home (live map, metrics, recent events), Monitor, Performance (the accountability record), Predict (manual quake), History, Risk Zones, About.
- Admin surface: login-protected source health, sync/verify/retrain actions, prediction review, and CSV export.
- Evaluation context: the owner shows the implementation through `BACKEND_CODE.md` (3,021-line source bundle) and `backend_files.zip`, alongside the running app and its performance record.
- Hosting is designed for free tiers: Render web service + Neon PostgreSQL in production, SQLite locally, Fly.io/Docker as an alternative. As of 2026-11-26 the app is **prepared but not deployed**; deployment is the immediate next operational step, and `domain/is-a.dev.json` still contains placeholders.

## Capabilities and Constraints

Capabilities:

- Four-source real-time ingestion with fusion, deduplication, cache, and per-source health.
- Calibrated soft-voting ensemble (RandomForest + HistGradientBoosting + LogisticRegression) with physics-informed features: magnitude, depth, offshore flag, distance to the Indian coast, trench proximity, historical tsunami density, and coastal risk zones.
- Risk levels LOW → CRITICAL with probability, distance to coast, and affected zones; plus a manual prediction form.
- Public JSON API: `/api/predict`, `/api/recent`, `/api/sources`, `/api/model`, `/health`.
- Self-verification, automatic/manual retraining, model-version history, and a public performance record.
- Admin auth with hashed password, CSRF, rate limits, CSP/security headers, bounded inputs, parameterized SQL, and a non-root Docker image.
- Security and tests exercised with Bandit, pip-audit, and smoke tests.

Constraints and open decisions:

- **English-only interface for now** (confirmed); adding Hindi or regional coastal languages is a later decision, not a current requirement.
- Free-tier hosting and database; a free Render instance sleeps after 15 minutes idle, so uptime monitoring is part of the operating model.
- One admin operator; no multi-user roles or accounts.
- The product is a research/education prototype and must never present itself as an official warning service; it must direct people to INCOIS / NDMA / IMD.
- Public numbers must come from stored predictions, verified outcomes, model versions, and `models/metrics.json` — never invented. The README's "threshold ≈0.35 / F1 ≈0.81" currently disagrees with `models/metrics.json` (threshold 0.20, F1 0.788, recall 0.685); future work should use current stored values and correct stale copy.
- The model artifact is roughly 49 MB; production persistence uses the database so the model survives free-host restarts.
- The custom domain is undecided between is-a.dev and DuckDNS; no public URL is live yet.
- Flask + Jinja templates + Leaflet + SQLite/PostgreSQL — the existing codebase answers the stack.

## Brand Commitments

- Established name: **TsunamiAI India** (also "India Tsunami Prediction System" in footer and metadata). Preserve it.
- Established voice: plain, factual, and candid about failure. The public performance record exists specifically to show false alarms, missed tsunamis, and retraining status without spin.
- The safety disclaimer is binding: research/education prototype, not an official warning system.
- No other logo, palette, typography, or brand asset is confirmed as binding.

## Evidence on Hand

- A working Flask application with 12 templates, live ingestion from four sources, a trained model bundle, SQLite/PostgreSQL persistence, a scheduler, tests, and security scans.
- `models/metrics.json` — last recorded offline metrics (2026-11-12): accuracy 97.61%, precision 92.71%, recall 68.46%, F1 0.788, ROC-AUC 0.858, threshold 0.20, with 18,707 train / 4,009 test samples.
- `BACKEND_CODE.md` (116 KB, 3,021 lines) and `backend_files.zip` (43 KB) — source bundles prepared for showing the implementation.
- Historical Indian tsunami catalog in `config.py` (2004 Indian Ocean, 1945 Makran, 1941 Andaman, Krakatoa 1883, and others) and 11 configured coastal risk zones.
- Session history records a verified local run on 2026-11-16 with 143 scored events and all four sources healthy; the app is not running now and no public deployment exists.
- Absent: real user studies, press, testimonials, official partnerships, public usage figures, and a live URL. Future work must not fabricate these.

## Product Principles

1. **Honesty over polish.** Every public claim is traceable to stored predictions, verified outcomes, and model versions; failures remain visible.
2. **Safety boundary first.** Always a prototype, never an official warning; route people to INCOIS, NDMA, and IMD.
3. **The loop is the product.** Ingest → predict → verify → retrain → show the record is what makes this different; the interface should make that loop legible.
4. **India-specific substance.** Coastal distance, risk zones, trench proximity, and historical tsunamis are core product content, not decoration.
5. **Free and durable.** Anything added must survive free-tier limits, host restarts, and a single operator's attention.
