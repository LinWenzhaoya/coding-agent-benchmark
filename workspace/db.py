# Database layer with connection pooling

import sqlite3
import config

_pool = {}


class Connection:
    """Wraps a sqlite3 connection with bookkeeping."""

    def __init__(self, name, db_path):
        self.name = name
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._ensure_tables()

    def _ensure_tables(self):
        cur = self._conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token TEXT UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at INTEGER,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY,
                display_name TEXT,
                bio TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        self._conn.commit()

    def execute(self, sql, params=None):
        cur = self._conn.cursor()
        cur.execute(sql, params or ())
        self._conn.commit()
        return cur

    def query(self, sql, params=None):
        cur = self._conn.cursor()
        cur.execute(sql, params or ())
        return cur.fetchall()

    def query_one(self, sql, params=None):
        cur = self._conn.cursor()
        cur.execute(sql, params or ())
        return cur.fetchone()


def get_connection(name="default"):
    """Return a named connection from the pool, creating it if needed."""
    if name not in _pool:
        _pool[name] = Connection(name, config.DATABASE_PATH)
    return _pool[name]


def reset_pool():
    """Drop all pooled connections (used in tests)."""
    _pool.clear()
