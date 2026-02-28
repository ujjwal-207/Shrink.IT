import hashlib
import time
import sqlite3
from datetime import datetime, timedelta
from flask import Flask, request, jsonify, redirect, g
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

DATABASE = "urls.db"

_rate_store: dict[str, dict] = {}

RATE_LIMIT = 5        
WINDOW_SECS = 60    


def check_rate_limit(ip: str) -> tuple[bool, int]:
    """Fixed-window rate limiter. Returns (allowed, retry_after_seconds)."""
    now = time.time()
    bucket = _rate_store.get(ip)

    if bucket is None or now - bucket["window_start"] >= WINDOW_SECS:
        _rate_store[ip] = {"count": 1, "window_start": now}
        return True, 0

    if bucket["count"] < RATE_LIMIT:
        bucket["count"] += 1
        return True, 0

    retry_after = int(WINDOW_SECS - (now - bucket["window_start"])) + 1
    return False, retry_after


# ── Database helpers ────────────────────────────────────────────────────────

def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_db(exc):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


def init_db():
    with app.app_context():
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS urls (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                alias     TEXT    UNIQUE NOT NULL,
                long_url  TEXT    NOT NULL,
                created_at TEXT   NOT NULL
            );

            CREATE TABLE IF NOT EXISTS clicks (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                alias      TEXT NOT NULL,
                clicked_at TEXT NOT NULL
            );
        """)
        db.commit()


def make_alias(long_url: str) -> str:
    """Derive a 6-char alias from the URL + current time to avoid collisions."""
    raw = f"{long_url}{time.time()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:6]


# ── Routes ──────────────────────────────────────────────────────────────────

@app.post("/api/shorten")
def shorten():
    data = request.get_json(silent=True) or {}
    long_url = (data.get("url") or "").strip()

    if not long_url:
        return jsonify({"error": "url is required"}), 400

    if not (long_url.startswith("http://") or long_url.startswith("https://")):
        return jsonify({"error": "url must start with http:// or https://"}), 400

    ip = request.remote_addr
    allowed, retry_after = check_rate_limit(ip)
    if not allowed:
        return (
            jsonify({"error": "Rate limit exceeded", "retry_after": retry_after}),
            429,
            {"Retry-After": str(retry_after)},
        )

    db = get_db()
    alias = make_alias(long_url)

    # Tiny collision guard
    for _ in range(5):
        existing = db.execute("SELECT alias FROM urls WHERE alias = ?", (alias,)).fetchone()
        if not existing:
            break
        alias = make_alias(long_url + alias)

    now = datetime.utcnow().isoformat()
    db.execute("INSERT INTO urls (alias, long_url, created_at) VALUES (?, ?, ?)", (alias, long_url, now))
    db.commit()

    short_url = f"{request.host_url}{alias}"
    return jsonify({"alias": alias, "short_url": short_url, "long_url": long_url}), 201


@app.get("/<alias>")
def redirect_alias(alias):
    db = get_db()
    row = db.execute("SELECT long_url FROM urls WHERE alias = ?", (alias,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404

    db.execute("INSERT INTO clicks (alias, clicked_at) VALUES (?, ?)", (alias, datetime.utcnow().isoformat()))
    db.commit()
    return redirect(row["long_url"], 302)


@app.get("/api/urls")
def list_urls():
    db = get_db()
    rows = db.execute(
        "SELECT alias, long_url, created_at FROM urls ORDER BY created_at DESC"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/analytics/<alias>")
def analytics(alias):
    db = get_db()
    if not db.execute("SELECT 1 FROM urls WHERE alias = ?", (alias,)).fetchone():
        return jsonify({"error": "Not found"}), 404

    # Build last-7-days buckets
    today = datetime.utcnow().date()
    buckets = {str(today - timedelta(days=i)): 0 for i in range(6, -1, -1)}

    rows = db.execute(
        "SELECT clicked_at FROM clicks WHERE alias = ?", (alias,)
    ).fetchall()

    for row in rows:
        day = row["clicked_at"][:10]
        if day in buckets:
            buckets[day] += 1

    return jsonify({"alias": alias, "clicks_by_day": buckets})


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
