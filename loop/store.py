"""SQLite-tillstånd: append-only händelselogg och kostnadsbok. En fil per körning (audit/panel)."""
import json, sqlite3, threading
from datetime import datetime, timezone
from pathlib import Path

_lock = threading.Lock()

BASE = """
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts TEXT, step TEXT, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS cost_ledger(id INTEGER PRIMARY KEY, ts TEXT, step TEXT, model TEXT,
  input_tokens INT, cached_tokens INT, output_tokens INT, web_searches INT, cost_usd REAL);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """En SQLite-fil + hjälpare. Trådsäker för skrivningar via ett lås."""

    def __init__(self, path, schema=""):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript(BASE + schema)

    def connect(self):
        con = sqlite3.connect(self.path, timeout=60)
        con.row_factory = sqlite3.Row
        return con

    def q(self, sql, args=()):
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql, args)]

    def one(self, sql, args=()):
        with self.connect() as con:
            r = con.execute(sql, args).fetchone()
            return r[0] if r else None

    def exec(self, sql, args=()):
        with _lock, self.connect() as con:
            cur = con.execute(sql, args)
            con.commit()
            return cur.lastrowid

    def many(self, statements):
        """[(sql, args), ...] i en transaktion."""
        with _lock, self.connect() as con:
            for sql, args in statements:
                con.execute(sql, args)
            con.commit()

    # append-only logg
    def log(self, step, kind, **data):
        self.exec("INSERT INTO events(ts,step,kind,data) VALUES(?,?,?,?)",
                  (now(), step, kind, json.dumps(data, ensure_ascii=False)))

    def get(self, key, default=None):
        v = self.one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(v) if v is not None else default

    def put(self, key, value):
        self.exec("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))

    def spent(self):
        return self.one("SELECT COALESCE(SUM(cost_usd),0) FROM cost_ledger") or 0.0
