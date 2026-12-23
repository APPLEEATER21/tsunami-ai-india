"""Pre-flight checks before shipping/deploying.

Run with production-like environment variables:
  SECRET_KEY, ADMIN_PASSWORD_HASH, FORCE_HTTPS=1, TRUST_PROXY=1, DATABASE_URL
"""

import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

ok = True
warnings = []


def check(name, cond, hint=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ((" — " + hint) if (hint and not cond) else ""))
    ok = ok and bool(cond)


def warn(name, hint):
    warnings.append(name)
    print("WARN " + name + " — " + hint)


check("model bundle exists", os.path.exists(os.path.join(BASE, "models", "tsunami_model.pkl")))
check("metrics exist", os.path.exists(os.path.join(BASE, "models", "metrics.json")))
try:
    with open(os.path.join(BASE, "models", "metrics.json")) as f:
        metrics = json.load(f)
    check("optimized model is production", metrics.get("algorithm") == "voting" and metrics.get("calibrated") is True,
          f"algorithm={metrics.get('algorithm')} calibrated={metrics.get('calibrated')}")
    check("model F1 >= 0.75", float(metrics.get("f1", 0)) >= 0.75, f"f1={metrics.get('f1')}")
except Exception as e:
    check("metrics readable", False, str(e))

secret = os.environ.get("SECRET_KEY", "")
check("SECRET_KEY strong (32+ chars)", len(secret) >= 32, "generate with secrets.token_hex(32)")

admin = os.environ.get("ADMIN_PASSWORD_HASH") or os.environ.get("ADMIN_PASSWORD") or ""
weak = ("changeme", "change-me", "password", "admin")
check("admin password changed", len(admin) >= 8 and not any(w in admin.lower() for w in weak),
      "set ADMIN_PASSWORD_HASH to a real bcrypt/pbkdf2 hash")

check("HTTPS enforced", os.environ.get("FORCE_HTTPS") == "1", "set FORCE_HTTPS=1 behind a proxy")
check("trusted proxy configured", os.environ.get("TRUST_PROXY") == "1", "set TRUST_PROXY=1 on Render/Fly")

db_url = os.environ.get("DATABASE_URL", "").strip()
if db_url:
    check("persistent database is PostgreSQL", db_url.startswith(("postgres://", "postgresql://")),
          "use a Neon/Supabase PostgreSQL URL")
else:
    warn("DATABASE_URL not set", "SQLite works locally but is ephemeral on Render free — use Neon PostgreSQL")

try:
    from models.predict import predict_one
    r = predict_one(9.1, 30, 3.3, 95.98)
    check("model inference", r["label"] == 1 and r["probability"] > 0.5, str(r))
except Exception as e:
    check("model inference", False, str(e))

try:
    import db
    db.init()
    check("database reachable", True)
except Exception as e:
    check("database reachable", False, str(e))

for tmpl in ("index.html", "monitor.html", "admin.html", "error.html"):
    check(f"template {tmpl}", os.path.exists(os.path.join(BASE, "app", "templates", tmpl)))

print("\nWarnings:", len(warnings))
print("RESULT:", "READY" if ok else "NEEDS ATTENTION")
sys.exit(0 if ok else 1)
