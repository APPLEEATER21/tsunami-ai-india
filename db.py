"""Database layer: PostgreSQL when DATABASE_URL is set, SQLite otherwise."""

import os
import json
import sqlite3
import datetime
import contextlib

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "data", "tsunami_feedback.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

try:
    if IS_PG:
        import psycopg2
        import psycopg2.extras
except Exception:  # pragma: no cover
    psycopg2 = None


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _sql(sql):
    if IS_PG:
        return sql.replace("?", "%s")
    return sql


@contextlib.contextmanager
def cursor():
    if IS_PG:
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgreSQL")
        c = psycopg2.connect(DATABASE_URL)
        try:
            cur = c.cursor()
            yield cur
            c.commit()
        finally:
            c.close()
    else:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        try:
            cur = c.cursor()
            yield cur
            c.commit()
        finally:
            c.close()


def _rows(cur):
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def init():
    if not IS_PG:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    id_col = "SERIAL PRIMARY KEY" if IS_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    blob_type = "BYTEA" if IS_PG else "BLOB"
    with cursor() as cur:
        cur.execute(f"""CREATE TABLE IF NOT EXISTS predictions (
            id {id_col},
            created_at TEXT NOT NULL,
            event_time_ms BIGINT,
            mag REAL,
            depth_km REAL,
            lat REAL,
            lon REAL,
            place TEXT,
            probability REAL,
            risk_level TEXT,
            predicted_label INTEGER,
            source TEXT,
            alert_level TEXT,
            outcome INTEGER,
            verified_at TEXT,
            verified_by TEXT,
            retrained INTEGER DEFAULT 0,
            notes TEXT
        )""")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS model_versions (
            id {id_col},
            version TEXT NOT NULL,
            trained_at TEXT NOT NULL,
            n_samples INTEGER,
            accuracy REAL,
            precision REAL,
            recall REAL,
            f1 REAL,
            roc_auc REAL,
            notes TEXT
        )""")
        cur.execute(f"""CREATE TABLE IF NOT EXISTS activity_log (
            id {id_col},
            ts TEXT NOT NULL,
            level TEXT,
            message TEXT
        )""")
        # Durable latest model artifact so retrained models survive
        # ephemeral free-host redeploys/restarts. Only one row is kept.
        cur.execute(f"""CREATE TABLE IF NOT EXISTS model_artifact (
            id {id_col},
            version TEXT NOT NULL,
            trained_at TEXT NOT NULL,
            metrics_json TEXT,
            model_blob {blob_type}
        )""")
    # migrate older SQLite schema
    try:
        with cursor() as cur:
            cur.execute("ALTER TABLE predictions ADD COLUMN source TEXT")
    except Exception:  # nosec B110 - column already exists
        pass
    try:
        with cursor() as cur:
            cur.execute("ALTER TABLE predictions ADD COLUMN alert_level TEXT")
    except Exception:  # nosec B110 - column already exists
        pass


def log_activity(level, message):
    with cursor() as cur:
        cur.execute(_sql("INSERT INTO activity_log(ts,level,message) VALUES(?,?,?)"),
                    (_now(), level, message))


def record_prediction(ev, prob, risk_level, label, source=None, alert_level=None):
    with cursor() as cur:
        cur.execute(_sql("""INSERT INTO predictions(created_at,event_time_ms,mag,depth_km,lat,lon,place,
                            probability,risk_level,predicted_label,source,alert_level)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""),
                    (_now(), ev.get("time_ms"), ev.get("mag"), ev.get("depth_km"),
                     ev.get("lat"), ev.get("lon"), ev.get("place"), float(prob), risk_level,
                     int(label), source or ev.get("source"), alert_level or ev.get("alert_level")))
        if IS_PG:
            cur.execute("SELECT lastval()")
            return cur.fetchone()[0]
        return cur.lastrowid


def prediction_exists(event_time_ms, lat, lon):
    if event_time_ms is None:
        return False
    with cursor() as cur:
        cur.execute(_sql("""SELECT 1 FROM predictions
                            WHERE event_time_ms=? AND ABS(lat-?)<0.05 AND ABS(lon-?)<0.05 LIMIT 1"""),
                    (event_time_ms, lat, lon))
        return cur.fetchone() is not None


def pending_predictions(limit=200):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM predictions WHERE outcome IS NULL ORDER BY created_at DESC LIMIT ?"), (limit,))
        return _rows(cur)


def all_predictions(limit=500):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM predictions ORDER BY created_at DESC LIMIT ?"), (limit,))
        return _rows(cur)


def set_outcome(pid, outcome, by="manual", notes=None):
    with cursor() as cur:
        cur.execute(_sql("""UPDATE predictions SET outcome=?, verified_at=?, verified_by=?, notes=COALESCE(?,notes)
                            WHERE id=?"""), (int(outcome), _now(), by, notes, pid))


def untrained_feedback():
    with cursor() as cur:
        cur.execute("SELECT * FROM predictions WHERE outcome IS NOT NULL AND retrained=0")
        return _rows(cur)


def mark_retrained(ids):
    if not ids:
        return
    with cursor() as cur:
        for i in ids:
            cur.execute(_sql("UPDATE predictions SET retrained=1 WHERE id=?"), (i,))


def record_model_version(version, n_samples, metrics, notes=""):
    with cursor() as cur:
        cur.execute(_sql("""INSERT INTO model_versions(version,trained_at,n_samples,accuracy,precision,recall,f1,roc_auc,notes)
                            VALUES(?,?,?,?,?,?,?,?,?)"""),
                    (version, _now(), n_samples, metrics.get("accuracy"), metrics.get("precision"),
                     metrics.get("recall"), metrics.get("f1"), metrics.get("roc_auc"), notes))


def latest_model_version():
    with cursor() as cur:
        cur.execute("SELECT * FROM model_versions ORDER BY id DESC LIMIT 1")
        rows = _rows(cur)
        return rows[0] if rows else None


def model_versions(limit=20):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM model_versions ORDER BY id DESC LIMIT ?"), (limit,))
        return _rows(cur)


def save_model_artifact(version, metrics, blob):
    """Persist exactly one latest model blob (gzipped pickle)."""
    if IS_PG:
        blob = psycopg2.Binary(blob)
    with cursor() as cur:
        cur.execute("DELETE FROM model_artifact")
        cur.execute(_sql("""INSERT INTO model_artifact(version,trained_at,metrics_json,model_blob)
                            VALUES(?,?,?,?)"""),
                    (version, _now(), json.dumps(metrics), blob))


def latest_model_artifact(meta_only=False):
    cols = "id, version, trained_at, metrics_json" if meta_only else "*"
    with cursor() as cur:
        # cols is one of two fixed internal strings, never user input
        cur.execute(f"SELECT {cols} FROM model_artifact ORDER BY id DESC LIMIT 1")  # nosec B608
        rows = _rows(cur)
        return rows[0] if rows else None


def clear_model_artifact():
    with cursor() as cur:
        cur.execute("DELETE FROM model_artifact")


def activity(limit=50):
    with cursor() as cur:
        cur.execute(_sql("SELECT * FROM activity_log ORDER BY id DESC LIMIT ?"), (limit,))
        return _rows(cur)


def stats():
    def one(sql):
        with cursor() as cur:
            cur.execute(sql)
            r = cur.fetchone()
            return r[0] if r else 0
    return dict(
        total=one("SELECT COUNT(*) FROM predictions"),
        pending=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NULL"),
        verified=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NOT NULL"),
        tp=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1 AND outcome=1"),
        fp=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1 AND outcome=0"),
        fn=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=0 AND outcome=1"),
        tn=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=0 AND outcome=0"),
        high=one("SELECT COUNT(*) FROM predictions WHERE predicted_label=1"),
        untrained=one("SELECT COUNT(*) FROM predictions WHERE outcome IS NOT NULL AND retrained=0"),
    )


if __name__ == "__main__":
    init()
    print("db initialized", "postgres" if IS_PG else DB_PATH)
