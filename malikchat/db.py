"""SQLite persistence. The file lives under MALIKCHAT_DATA_DIR (must be on persistent storage)."""
import json, os, sqlite3, threading, time

SCHEMA = """
CREATE TABLE IF NOT EXISTS overlays (id TEXT PRIMARY KEY, name TEXT NOT NULL, settings TEXT NOT NULL, updated REAL);
CREATE TABLE IF NOT EXISTS platforms (platform TEXT PRIMARY KEY, enabled INTEGER DEFAULT 0, config TEXT DEFAULT '{}', secrets TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, level TEXT, source TEXT, message TEXT);
"""

class DB:
    def __init__(self, data_dir: str):
        os.makedirs(data_dir, mode=0o700, exist_ok=True)
        self.path = os.path.join(data_dir, "malikchat.db")
        new = not os.path.exists(self.path)
        self.c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        if new: os.chmod(self.path, 0o600)     # credentials live here: owner-only
        self.c.execute("PRAGMA journal_mode=WAL"); self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.executescript(SCHEMA)
        self.lock = threading.Lock()

    def q(self, sql, args=()):
        with self.lock: return self.c.execute(sql, args).fetchall()

    # key/value
    def kv_get(self, k, default=None):
        r = self.q("SELECT value FROM kv WHERE key=?", (k,)); return json.loads(r[0][0]) if r else default
    def kv_set(self, k, v): self.q("INSERT INTO kv VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))

    # overlays
    def overlay_list(self): return [{"id": i, "name": n, "settings": json.loads(s)} for i, n, s in self.q("SELECT id,name,settings FROM overlays ORDER BY id")]
    def overlay_get(self, oid):
        r = self.q("SELECT id,name,settings FROM overlays WHERE id=?", (oid,))
        return {"id": r[0][0], "name": r[0][1], "settings": json.loads(r[0][2])} if r else None
    def overlay_put(self, oid, name, settings):
        self.q("INSERT INTO overlays VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,settings=excluded.settings,updated=excluded.updated",
               (oid, name, json.dumps(settings), time.time()))
    def overlay_delete(self, oid): self.q("DELETE FROM overlays WHERE id=?", (oid,))

    # platforms (secrets kept in their own column, never returned by the API)
    def platform_get(self, p):
        r = self.q("SELECT enabled,config,secrets FROM platforms WHERE platform=?", (p,))
        return {"enabled": bool(r[0][0]), "config": json.loads(r[0][1]), "secrets": json.loads(r[0][2])} if r else {"enabled": False, "config": {}, "secrets": {}}
    def platform_put(self, p, enabled=None, config=None, secrets=None):
        cur = self.platform_get(p)
        if enabled is not None: cur["enabled"] = enabled
        if config is not None: cur["config"] = config
        if secrets is not None: cur["secrets"] = secrets
        self.q("INSERT INTO platforms VALUES(?,?,?,?) ON CONFLICT(platform) DO UPDATE SET enabled=excluded.enabled,config=excluded.config,secrets=excluded.secrets",
               (p, int(cur["enabled"]), json.dumps(cur["config"]), json.dumps(cur["secrets"])))

    # event log (errors etc.; callers must never pass tokens/passwords)
    def log(self, level, source, message):
        self.q("INSERT INTO events(ts,level,source,message) VALUES(?,?,?,?)", (time.time(), level, source, str(message)[:500]))
        self.q("DELETE FROM events WHERE id < (SELECT MAX(id)-500 FROM events)")
    def events(self, limit=100):
        return [{"ts": t, "level": l, "source": s, "message": m} for t, l, s, m in self.q("SELECT ts,level,source,message FROM events ORDER BY id DESC LIMIT ?", (limit,))]
