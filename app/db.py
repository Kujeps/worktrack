import json
import sqlite3
import threading
from contextlib import contextmanager

from app.config import DB_PATH, OPENROUTER_MODEL, TZ_OFFSET
from app.timeutil import iso_now

_lock = threading.Lock()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def db():
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def row(cur) -> dict | None:
    item = cur.fetchone()
    return dict(item) if item else None


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS currencies (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    decimals INTEGER NOT NULL DEFAULT 2,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id INTEGER REFERENCES categories(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER REFERENCES clients(id),
    category_id INTEGER REFERENCES categories(id),
    title TEXT NOT NULL,
    details TEXT DEFAULT '',
    work_type TEXT NOT NULL DEFAULT 'custom',
    price_amount REAL NOT NULL DEFAULT 0,
    price_currency TEXT NOT NULL DEFAULT 'USD',
    quantity_total REAL NOT NULL DEFAULT 0,
    quantity_done REAL NOT NULL DEFAULT 0,
    daily_quota REAL NOT NULL DEFAULT 0,
    unit TEXT DEFAULT '',
    start_date TEXT,
    due_date TEXT,
    same_day INTEGER NOT NULL DEFAULT 1,
    days_off TEXT NOT NULL DEFAULT '[6]',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_days (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    planned_qty REAL NOT NULL DEFAULT 0,
    done_qty REAL NOT NULL DEFAULT 0,
    note TEXT DEFAULT '',
    UNIQUE(order_id, day)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER REFERENCES clients(id),
    order_id INTEGER REFERENCES orders(id),
    amount REAL NOT NULL,
    currency TEXT NOT NULL,
    purpose TEXT DEFAULT '',
    is_prepay INTEGER NOT NULL DEFAULT 0,
    paid_at TEXT NOT NULL,
    note TEXT DEFAULT '',
    alloc_work REAL NOT NULL DEFAULT 0,
    alloc_life REAL NOT NULL DEFAULT 0,
    alloc_wants REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    envelope TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL,
    category TEXT DEFAULT '',
    note TEXT DEFAULT '',
    spent_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    model TEXT NOT NULL,
    purpose TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    detail TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS reminder_log (
    kind TEXT NOT NULL,
    day TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (kind, day)
);

CREATE TABLE IF NOT EXISTS ai_drafts (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

DEFAULTS = {
    "alloc_work": "50",
    "alloc_life": "30",
    "alloc_wants": "20",
    "reminder_morning": "09:00",
    "work_start": "11:00",
    "reminder_before_min": "30",
    "reminder_evening": "21:00",
    "days_off": "[6]",
    "ai_model": OPENROUTER_MODEL,
    "tz_offset": str(TZ_OFFSET),
}


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        day_cols = {item[1] for item in conn.execute("PRAGMA table_info(order_days)").fetchall()}
        if "carried_in" not in day_cols:
            conn.execute("ALTER TABLE order_days ADD COLUMN carried_in REAL NOT NULL DEFAULT 0")
        for key, value in DEFAULTS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
        seed_currencies = [
            ("USD", "Доллар", "$", 2),
            ("USDT", "Tether", "USDT", 2),
            ("RUB", "Рубль", "₽", 2),
            ("TON", "Toncoin", "TON", 4),
            ("XTR", "Звёзды Telegram", "⭐", 0),
        ]
        for item in seed_currencies:
            conn.execute(
                "INSERT OR IGNORE INTO currencies(code, name, symbol, decimals) VALUES (?, ?, ?, ?)",
                item,
            )
        if not row(conn.execute("SELECT id FROM categories LIMIT 1")):
            conn.execute(
                "INSERT INTO categories(parent_id, name, kind) VALUES (NULL, 'Telegram', 'income')"
            )
            parent_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            for name in ("Инвайт", "Накрутка ботов", "Продажа групп", "Продажа аккаунтов"):
                conn.execute(
                    "INSERT INTO categories(parent_id, name, kind) VALUES (?, ?, 'income')",
                    (parent_id, name),
                )
            for name in ("Еда", "Транспорт", "Жильё", "Связь", "Прочее"):
                conn.execute(
                    "INSERT INTO categories(parent_id, name, kind) VALUES (NULL, ?, 'life')",
                    (name,),
                )
            conn.execute(
                "INSERT INTO categories(parent_id, name, kind) VALUES (NULL, 'Хотелка', 'wants')"
            )
            conn.execute(
                "INSERT INTO categories(parent_id, name, kind) VALUES (NULL, 'Рабочий расход', 'work')"
            )


def get_setting(key: str, default: str = "") -> str:
    with db() as conn:
        item = row(conn.execute("SELECT value FROM settings WHERE key = ?", (key,)))
        return item["value"] if item else default


def set_setting(key: str, value: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_settings() -> dict:
    with db() as conn:
        data = {r["key"]: r["value"] for r in rows(conn.execute("SELECT key, value FROM settings"))}
    data["days_off"] = json.loads(data.get("days_off") or "[6]")
    for key in ("alloc_work", "alloc_life", "alloc_wants", "reminder_before_min", "tz_offset"):
        data[key] = int(float(data.get(key) or 0))
    return data


def save_draft(draft_id: str, payload: dict) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO ai_drafts(id, payload, created_at) VALUES (?, ?, ?)",
            (draft_id, json.dumps(payload, ensure_ascii=False), iso_now()),
        )


def get_draft(draft_id: str) -> dict | None:
    with db() as conn:
        item = row(conn.execute("SELECT payload FROM ai_drafts WHERE id = ?", (draft_id,)))
        return json.loads(item["payload"]) if item else None


def pop_draft(draft_id: str) -> dict | None:
    with db() as conn:
        item = row(conn.execute("SELECT payload FROM ai_drafts WHERE id = ?", (draft_id,)))
        if not item:
            return None
        conn.execute("DELETE FROM ai_drafts WHERE id = ?", (draft_id,))
        return json.loads(item["payload"])
