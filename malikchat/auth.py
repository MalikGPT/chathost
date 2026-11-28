"""Dashboard login (scrypt password + HMAC-signed session cookie) and API bearer token."""
import base64, hashlib, hmac, os, secrets, time

SESSION_TTL = 7 * 24 * 3600

def hash_password(pw: str, salt: "bytes | None" = None) -> str:
    salt = salt or os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()

def check_password(pw: str, stored: str) -> bool:
    try: s, h = stored.split("$"); salt = base64.b64decode(s)
    except Exception: return False
    return hmac.compare_digest(hash_password(pw, salt), stored)

class Auth:
    def __init__(self, db, admin_password: str, api_token: str, data_dir: str):
        self.db, self.api_token = db, api_token
        key = db.kv_get("session_key")
        if not key: key = secrets.token_hex(32); db.kv_set("session_key", key)   # persisted: sessions survive restarts
        self.key = key.encode()
        if admin_password:
            stored = db.kv_get("admin_hash")
            if not stored or not check_password(admin_password, stored): db.kv_set("admin_hash", hash_password(admin_password))
        self.fail = {}

    def login(self, ip: str, pw: str) -> "str | None":
        now = time.time(); n, t = self.fail.get(ip, (0, now))
        if now - t > 60: n, t = 0, now
        if n >= 5: return None
        stored = self.db.kv_get("admin_hash")
        if stored and check_password(pw, stored):
            self.fail.pop(ip, None); return self.make_token()
        self.fail[ip] = (n + 1, t); return None

    def locked(self, ip): n, t = self.fail.get(ip, (0, 0)); return n >= 5 and time.time() - t <= 60

    def make_token(self) -> str:
        body = f"{int(time.time()) + SESSION_TTL}.{secrets.token_hex(8)}"
        return body + "." + hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()

    def valid_token(self, tok: str) -> bool:
        try:
            body, sig = tok.rsplit(".", 1); exp = int(body.split(".")[0])
        except Exception: return False
        good = hmac.compare_digest(hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest(), sig)
        return good and exp > time.time()

    def bearer_ok(self, header: str) -> bool:
        return bool(self.api_token) and header.startswith("Bearer ") and hmac.compare_digest(header[7:].encode(), self.api_token.encode())
