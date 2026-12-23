# Security Notes

## Threat model
Public read-only dashboard + prediction API; authenticated admin actions; automated ingestion from four external feeds.

## Implemented controls
| Risk | Control |
|---|---|
| SQL injection | Parameterized queries everywhere (SQLite + PostgreSQL adapters). |
| XSS | Jinja2 autoescaping; no user HTML rendered unescaped. |
| CSRF | Per-session token on every state-changing form; `X-CSRF-Token` required for admin JSON actions. |
| Brute force | Per-endpoint rate-limit buckets: login 10/5 min, prediction 30/min, admin actions 5–30/min. |
| Open redirect | Admin `next` parameter accepts only local absolute paths. |
| Default credentials | No fixed default password; random one-time dev password printed only outside HTTPS mode, production fails closed until a hash is configured. |
| Abuse / DoS | Global 120 req/min/IP, 1 MB body cap, bounded DB queries. |
| Session theft | HttpOnly + SameSite=Lax cookies; `Secure` + HSTS when `FORCE_HTTPS=1`. |
| Clickjacking | `X-Frame-Options: DENY`, CSP `frame-ancestors 'none'`. |
| MIME sniffing | `X-Content-Type-Options: nosniff`. |
| Data leakage | `Referrer-Policy`, `Permissions-Policy`, strict CSP allow-list. |
| XML attacks (billion laughs / XXE) | `defusedxml` for GDACS and NOAA feeds; HTTPS-only source validation. |
| SSRF | Source URLs are hard-coded and must start with `https://`. |
| Secret leakage | Secrets only from env; `.env` gitignored. |
| Dependency risk | `pip-audit` in CI; no known vulnerabilities at scan time. |
| Container risk | Non-root `appuser`, minimal image, healthcheck. |
| Admin exposure | Bcrypt/PBKDF2 password hashes via Werkzeug; login required for all admin routes. |

## Scans run
```bash
python -m bandit -r . -x ./tests,./.github,./data
python -m pip_audit -r requirements.txt
```
Latest results: Bandit **0 High / 0 Medium / 0 Low** (intentional defensive `try/except` and fixed-command subprocess calls carry documented `nosec` annotations). pip-audit: **No known vulnerabilities**.

## Operational checklist before shipping
- Set `SECRET_KEY` (32+ random bytes).
- Set `ADMIN_PASSWORD_HASH` (not the default password).
- Set `FORCE_HTTPS=1` and `TRUST_PROXY=1` on Render/Fly.
- Use PostgreSQL (`DATABASE_URL`) so data survives redeploys.
- Keep `FLASK_DEBUG=0` (hard-coded `debug=False`).
- Rotate admin credentials if shared.
- Monitor `/health` and `/admin` source health.
