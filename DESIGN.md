# TsunamiAI India — design system

Oceanographic watch floor: paper briefing surfaces for public reading, deep-abyss instrument surfaces for live operations. The product is an India-focused tsunami risk prototype, not an official warning service; every screen names INCOIS, IMD and NDMA as the official channels.

## Surfaces

| Surface | Pages | Ground | Ink | Use |
|---|---|---|---|---|
| Paper | `index`, `performance`, `history`, `zones`, `about`, `error` | `--bg #e9efe9`, `--surface #f5f8f3` | `--text #0a2426`, `--text-2 #1c3a3b`, `--muted #334c4a` | Reading, record, evidence |
| Watch | `dashboard`, `monitor`, `predict`, `admin`, `admin_login` | `--bg #061719`, `--surface #0b2326` | `--text #e9f1eb`, `--muted #9bb1ab` | Live operations |

Signals: signal orange `#c2451f` (watch: `#ff6b3d`), sea-glass green `#2c6f61` (watch: `#77c9b1`), amber `#8f570c` (watch: `#e6b25b`). Hairline rules, 4px radius, no decorative grids or striped backgrounds. Body muted ink is ≥ 7:1 on paper; functional text is 12px minimum (uppercase mono labels may use 11px).

## Type

Self-hosted `Archivo` (variable sans) and `Spline Sans Mono` under `app/static/fonts/` so CSP needs no font host. Mono is reserved for timestamps, coordinates, magnitudes, model metrics and status. Headings use `text-wrap: balance`; body copy uses `text-wrap: pretty` and long prose is capped at 58–60ch. No numbered section eyebrows.

## Motion (Emil)

| Before | After |
|---|---|
| Instant panel swap, uniform fades | Hero copy rises on load (staggered 60–200ms, `--ease-out`), watch panel enters once; removed under `prefers-reduced-motion` |
| Hover states were colour-only | Buttons lift/press (`translateY`), arrows slide 3px, rows highlight on hover, focus rings are 2px and visible on keyboard focus including the Leaflet map (`outline-offset: -4px`) |
| No state feedback for async actions | Submit-once button label ("Scoring…"), toast stack with live region for scenarios and admin actions, auto-refresh countdown on monitor |
| Motion ignored user settings | Global `prefers-reduced-motion` block zeroes animation/transition, pins hero and trace to final state |

## Information design

- **Home**: live hero watch panel with threshold-aligned probability meter; regional risk map with overlaid legend; latest scored rail; four-step ingest → fuse → score → verify loop with instrument glyphs; public record (offline evaluation + live confusion matrix with glyphs); coastal risk-zone chart (lat/lon of the 11 zones, sized by radius) beside the zone list; closing panel with official warning channels and live cached/verified/F1 status.
- **Dashboard / Monitor**: live map and feeds; filterable event table; source health. Tables scroll horizontally rather than collapsing text.
- **Performance**: offline metrics from `models/metrics.json`, live verified outcomes, prediction log, model versions as `.version-list` cards.
- **Predict**: scenario form, scored result meter whose threshold label tracks the 20% tick, epicenter map, research-score notice.
- **History / Zones / About**: documentary pages with the historical events, zone coordinates and limits/model method.
- **Admin**: restricted login, sync/verify/retrain actions with CSRF header, model version cards and feedback table.

## Verification summary

- Impeccable detector: 0 findings across all 9 public/operator pages at 1440×900 and 390×844 (home rescanned after final changes).
- Overflow audit: no document-level overflow on 9 routes at 320, 390, 768, 1024, 1440; home 320px event-rail overlap fixed (`min-width: 0` on event body, 12px gap verified).
- Interaction tests: mobile nav keyboard open/Escape/focus return; dashboard filter and empty state; predict scenario → 99.0% CRITICAL → stored + map rendered; admin login, sync, verify, export; themed 404; reduced-motion emulation; focus ring on map.
- `python scripts/smoke_test.py` → `RESULT: ALL PASS`; `python -m pytest tests -q` → 11 passed (with `ADMIN_PASSWORD` unset); Bandit on app code → 0 issues (tests-only B101/B105 notices remain in a full-repo scan).
- Taste `gate.mjs` (home, round 1 of 3, `--kind software`): 40 FAIL, dominated by the kit's static-landing-page house rules (100vh section heights, `header.nav` / `footer.closing` wrappers, shared split lines, dealt set-piece "moments", no map legends). `check.mjs` could not run (`no Chrome found`). Genuine findings fixed afterwards: 320px text collision, map focus ring, body-text contrast, probability figure larger than section h2, hero value cut by the 390px fold, missing visual anchors in loop/record/zones/closing sections, and two headings that named no thing. The gate was not re-run to a passing round; remaining items are structural conflicts with a multi-page Flask monitoring app, not defects.

## Known limits

- PostgreSQL runtime path is smoke-tested against an embedded PostgreSQL server (`DATABASE_URL` set): **RESULT: ALL PASS** for tables, predictions, admin login, verify, activity, API and export reads. The `model_artifact` blob round-trip (retraining persistence) is not exercised by the smoke test. SQLite remains the local default.
- Free hosting configuration is ready (`render.yaml`, pinned `requirements.txt`, `DEPLOY.md` step-by-step guide); actual GitHub/Neon/Render activation is pending user accounts and DNS, so no public URL is claimed here.
- `ADMIN_PASSWORD` is for local use only; production must set `ADMIN_PASSWORD_HASH`.
