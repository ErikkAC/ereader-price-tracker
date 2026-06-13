import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "prices.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_name TEXT NOT NULL,
    price REAL NOT NULL,
    store TEXT,
    url TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    product_name TEXT PRIMARY KEY,
    price REAL NOT NULL,
    alerted_at TEXT NOT NULL
);
"""


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    return conn


def insert_snapshot(conn, product_name, price, store, url):
    conn.execute(
        "INSERT INTO price_history (product_name, price, store, url, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (product_name, price, store, url, datetime.utcnow().isoformat()),
    )
    conn.commit()


def get_min_price(conn, product_name):
    row = conn.execute(
        "SELECT MIN(price) FROM price_history WHERE product_name = ?",
        (product_name,),
    ).fetchone()
    return row[0]


def get_avg_price(conn, product_name, since_days):
    since = (datetime.utcnow() - timedelta(days=since_days)).isoformat()
    row = conn.execute(
        "SELECT AVG(price) FROM price_history WHERE product_name = ? AND fetched_at >= ?",
        (product_name, since),
    ).fetchone()
    return row[0]


def get_last_alert_price(conn, product_name):
    row = conn.execute(
        "SELECT price FROM alerts WHERE product_name = ?",
        (product_name,),
    ).fetchone()
    return row[0] if row else None


def record_alert(conn, product_name, price):
    conn.execute(
        "INSERT INTO alerts (product_name, price, alerted_at) VALUES (?, ?, ?) "
        "ON CONFLICT(product_name) DO UPDATE SET price = excluded.price, alerted_at = excluded.alerted_at",
        (product_name, price, datetime.utcnow().isoformat()),
    )
    conn.commit()
