"""MalikGPT Combined Chat: application wiring (hub, adapter manager, HTTP + WebSocket routes)."""
import asyncio, collections, hashlib, hmac, json, os, re, secrets, signal, sys, time
from .models import PLATFORMS, PLATFORM_NAMES, Message
from .pipeline import Pipeline
from .db import DB
from .auth import Auth
from . import settings as S
from .httpd import Server, HTTPError, resp, jresp
from .adapters import REGISTRY
from .adapters.external import ExternalAdapter
from .wsproto import WSClosed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
VERSION = "1.0.0"

def write_secret_file(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")

class Client:
    def __init__(self, ws, overlay_id=None):
        self.ws, self.overlay_id, self.q = ws, overlay_id, asyncio.Queue(maxsize=300)
    def offer(self, text):
        if self.q.full():
            try: self.q.get_nowait()          # slow client: drop oldest rather than grow memory
            except asyncio.QueueEmpty: pass
        self.q.put_nowait(text)

class App:
    def __init__(self, data_dir=None, admin_password=None, api_token=None, overlay_key=None, adapter_overrides=None):
        env = os.environ.get
        self.data_dir = data_dir or env("MALIKCHAT_DATA_DIR", os.path.join(ROOT, "data"))
        self.db = DB(self.data_dir)
        ap = admin_password if admin_password is not None else env("MALIKCHAT_ADMIN_PASSWORD", "")
        tok = api_token if api_token is not None else env("MALIKCHAT_API_TOKEN", "")
        if not ap and not self.db.kv_get("admin_hash"):
            ap = secrets.token_urlsafe(12); write_secret_file(os.path.join(self.data_dir, "initial_admin_password.txt"), ap)
            print(f"[malikchat] no MALIKCHAT_ADMIN_PASSWORD set: generated one in {self.data_dir}/initial_admin_password.txt", file=sys.stderr)
        if not tok:
            tok = self.db.kv_get("api_token")
            if not tok:
                tok = secrets.token_urlsafe(32); self.db.kv_set("api_token", tok); write_secret_file(os.path.join(self.data_dir, "api_token.txt"), tok)
                print(f"[malikchat] no MALIKCHAT_API_TOKEN set: generated one in {self.data_dir}/api_token.txt", file=sys.stderr)
        self.auth = Auth(self.db, ap, tok, self.data_dir)
        self.ingest_token = env("MALIKCHAT_INGEST_TOKEN", "") or tok
        self.overlay_key = overlay_key if overlay_key is not None else env("MALIKCHAT_OVERLAY_KEY", "")
        self.pipeline = Pipeline()
        self.pipeline.subscribers.add(self.on_message)
        self.adapter_classes = {**REGISTRY, **(adapter_overrides or {})}
        self.adapters = {}
        self.overlay_clients: "dict[str, set]" = collections.defaultdict(set)
        self.admin_clients: set = set()
        self.overlay_cache = {}
        self.rate = collections.defaultdict(lambda: collections.deque(maxlen=500))
        self.started = time.time()
        self.tasks = []
        self.seed_overlays()
        self.server = Server({"/assets/": os.path.join(ROOT, "assets"), "/static/": os.path.join(ROOT, "frontend", "static")})
        self.routes()

    # ---- overlays -------------------------------------------------------------------------------------------------
    def seed_overlays(self):
        if not self.db.overlay_list():
            for oid, (name, over) in S.PRESETS.items(): self.db.overlay_put(oid, name, S.sanitize(over))
        self.refresh_cache()
    def refresh_cache(self): self.overlay_cache = {o["id"]: o for o in self.db.overlay_list()}

    # ---- message fan-out ---------------------------------------------------------------------------------------------
    def on_message(self, m: Message):
        d = m.to_dict(); payload = json.dumps({"type": "message", "message": d})
        if not m.simulated:
            self.rate[m.platform].append(time.time())
        target = m.meta.get("target_overlay")
        for oid, clients in self.overlay_clients.items():
            o = self.overlay_cache.get(oid)
            if not o or (target and target != oid) or m.platform not in o["settings"]["platforms"]: continue
            for c in clients: c.offer(payload)
        for c in self.admin_clients: c.offer(payload)

    def broadcast_overlay(self, oid, obj):
        t = json.dumps(obj)
        for c in self.overlay_clients.get(oid, ()): c.offer(t)

    def backlog_for(self, oid, n):
        o = self.overlay_cache[oid]["settings"]
        return [m.to_dict() for m in self.pipeline.history if m.platform in o["platforms"] and not m.simulated and not m.meta.get("target_overlay")][-n:]

    # ---- adapters ---------------------------------------------------------------------------------------------------
    def _log(self, level, source, msg): self.db.log(level, source, msg)

    def adapter_inputs(self, p):
        rec = self.db.platform_get(p); cls = self.adapter_classes[p]
        cfg, sec = dict(rec["config"]), dict(rec["secrets"])
        for f in cls.fields:                       # environment variables win: MALIKCHAT_<PLATFORM>_<KEY>
            v = os.environ.get(f"MALIKCHAT_{p.upper()}_{f['key'].upper()}")
            if v: (sec if f.get("secret") else cfg)[f["key"]] = v
        return cfg, sec

    async def connect_platform(self, p):
        if p not in self.adapter_classes: raise HTTPError(404, "unknown platform")
        await self.disconnect_platform(p, persist=False)
        cfg, sec = self.adapter_inputs(p)
        a = self.adapter_classes[p](self.pipeline.submit, cfg, sec, self._log)
        self.adapters[p] = a; a.start(); self.db.platform_put(p, enabled=True)
        return a
    async def disconnect_platform(self, p, persist=True):
        a = self.adapters.pop(p, None)
        if a: await a.stop()
        if persist: self.db.platform_put(p, enabled=False)

    def platform_status(self, p):
        cls = self.adapter_classes[p]; rec = self.db.platform_get(p); a = self.adapters.get(p)
        base = a.info() if a else {"platform": p, "state": "disconnected", "error": "", "received": 0, "connected_at": 0, "last_message_at": 0}
        cutoff = time.time() - 60
        per_min = sum(1 for t in self.rate[p] if t > cutoff)
        sec_keys = {f["key"] for f in cls.fields if f.get("secret")}
        return {**base, "name": PLATFORM_NAMES[p], "enabled": rec["enabled"], "status_label": cls.status_label, "notes": cls.notes,
                "fields": cls.fields, "config": {k: v for k, v in rec["config"].items() if k not in sec_keys},
                "secrets_set": {k: bool(rec["secrets"].get(k)) for k in sec_keys}, "messages_total": self.pipeline.counts[p],
                "messages_last_minute": per_min, "icon": f"/assets/platform-icons/{p}.svg"}

    # ---- auth helpers -----------------------------------------------------------------------------------------------
    def is_authed(self, req):
        if self.auth.bearer_ok(req.headers.get("authorization", "")): return "bearer"
        t = req.cookies.get("mc_session")
        if t and self.auth.valid_token(t):
            if req.method not in ("GET", "HEAD", "OPTIONS"):     # CSRF: cookie-auth writes must be same-origin
                origin = req.headers.get("origin")
                host = req.headers.get("x-forwarded-host") or req.headers.get("host", "")
                if origin and origin.split("://", 1)[-1] != host: raise HTTPError(403, "cross-origin request refused")
            return "cookie"
        return None
    def need_auth(self, req):
        if not self.is_authed(req): raise HTTPError(401, "authentication required")
    def overlay_key_ok(self, req):
        return not self.overlay_key or hmac.compare_digest(req.query.get("key", "").encode(), self.overlay_key.encode()) or bool(self.is_authed(req))

    def overlay_urls(self, oid, req=None):
        base = os.environ.get("MALIKCHAT_PUBLIC_URL", "").rstrip("/")
        if not base and req: base = ("https" if req.https else "http") + "://" + req.headers.get("x-forwarded-host", req.headers.get("host", "localhost"))
        k = f"?key={self.overlay_key}" if self.overlay_key else ""
        return {"overlay_url": f"{base}/overlay/{oid}{k}", "ws_url": base.replace("http", "ws", 1) + f"/ws/overlay/{oid}{k}"}

    # ---- routes ----------------------------------------------------------------------------------------------------
    def routes(self):
        R, s = self.server.route, self.server
        def page(name):
            def h(req):
                with open(os.path.join(ROOT, "frontend", name), "rb") as f: data = f.read()
                return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, data
            return h
        R("GET", "/", page("dashboard.html"))
        def overlay_page(req):
            if req.params["id"] not in self.overlay_cache: raise HTTPError(404, "no such overlay")
            if not self.overlay_key_ok(req): raise HTTPError(403, "overlay key required")
            st, h, b = page("overlay.html")(req); return st, {**h, "Content-Security-Policy": "default-src 'self'; img-src * data:; style-src 'self' 'unsafe-inline'; font-src * data:; connect-src 'self' ws: wss:"}, b
        R("GET", r"/overlay/(?P<id>[a-z0-9-]+)", overlay_page)

        def health(req):
            ok = True
            try: self.db.q("SELECT 1")
            except Exception: ok = False
            return jresp({"ok": ok, "version": VERSION, "uptime_s": int(time.time() - self.started),
                          "platforms_connected": sum(1 for a in self.adapters.values() if a.state == "connected")}, 200 if ok else 503)
        R("GET", "/health", health)

        async def login(req):
            if self.auth.locked(req.ip): raise HTTPError(429, "too many attempts, wait a minute")
            tok = self.auth.login(req.ip, str(req.json().get("password", "")))
            if not tok: raise HTTPError(401, "wrong password")
            flags = "; HttpOnly; SameSite=Strict; Path=/; Max-Age=604800" + ("; Secure" if req.https or os.environ.get("MALIKCHAT_COOKIE_SECURE") == "1" else "")
            return jresp({"ok": True}, 200, {"Set-Cookie": f"mc_session={tok}{flags}"})
        R("POST", "/api/login", login)
        R("POST", "/api/logout", lambda req: jresp({"ok": True}, 200, {"Set-Cookie": "mc_session=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"}))
        R("GET", "/api/me", lambda req: jresp({"authenticated": bool(self.is_authed(req))}))

        # overlays
        def ov_view(o, req): return {**o, **self.overlay_urls(o["id"], req)}
        def ov_list(req): self.need_auth(req); return jresp([ov_view(o, req) for o in self.overlay_cache.values()])
        def ov_get(req):
            self.need_auth(req); o = self.overlay_cache.get(req.params["id"])
            if not o: raise HTTPError(404, "no such overlay")
            return jresp(ov_view(o, req))
        def ov_create(req):
            self.need_auth(req); b = req.json(); oid = str(b.get("id", "")).lower()
            if not SLUG.match(oid): raise HTTPError(400, "id must be a-z, 0-9, '-' (max 32)")
            if oid in self.overlay_cache: raise HTTPError(400, "overlay id already exists")
            self.db.overlay_put(oid, str(b.get("name", oid))[:60], S.sanitize(b.get("settings", {}))); self.refresh_cache()
            return jresp(ov_view(self.overlay_cache[oid], req), 201)
        def ov_update(req):
            self.need_auth(req); oid = req.params["id"]; o = self.overlay_cache.get(oid)
            if not o: raise HTTPError(404, "no such overlay")
            b = req.json(); new = S.sanitize(b.get("settings", {}), base=o["settings"]) if "settings" in b else o["settings"]
            self.db.overlay_put(oid, str(b.get("name", o["name"]))[:60], new); self.refresh_cache()
            self.broadcast_overlay(oid, {"type": "settings", "settings": new})
            return jresp(ov_view(self.overlay_cache[oid], req))
        def ov_delete(req):
            self.need_auth(req); oid = req.params["id"]
            if oid not in self.overlay_cache: raise HTTPError(404, "no such overlay")
            self.db.overlay_delete(oid); self.refresh_cache(); self.broadcast_overlay(oid, {"type": "reload"})
            return jresp({"ok": True})
        def ov_dup(req):
            self.need_auth(req); o = self.overlay_cache.get(req.params["id"])
            if not o: raise HTTPError(404, "no such overlay")
            new = str(req.json().get("id", "")).lower()
            if not SLUG.match(new) or new in self.overlay_cache: raise HTTPError(400, "invalid or duplicate id")
            self.db.overlay_put(new, str(req.json().get("name", o["name"] + " copy"))[:60], o["settings"]); self.refresh_cache()
            return jresp(ov_view(self.overlay_cache[new], req), 201)
        def ov_reset(req):
            self.need_auth(req); oid = req.params["id"]; o = self.overlay_cache.get(oid)
            if not o: raise HTTPError(404, "no such overlay")
            preset = S.PRESETS.get(oid, (o["name"], {}))[1]
            self.db.overlay_put(oid, o["name"], S.sanitize(preset)); self.refresh_cache()
            self.broadcast_overlay(oid, {"type": "settings", "settings": self.overlay_cache[oid]["settings"]})
            return jresp(ov_view(self.overlay_cache[oid], req))
        def ov_cmd(kind):
            def h(req):
                self.need_auth(req); oid = req.params["id"]; o = self.overlay_cache.get(oid)
                if not o: raise HTTPError(404, "no such overlay")
                if kind == "visibility":
                    vis = bool(req.json().get("visible", True)); new = {**o["settings"], "visible": vis}
                    self.db.overlay_put(oid, o["name"], new); self.refresh_cache(); self.broadcast_overlay(oid, {"type": "settings", "settings": new})
                else: self.broadcast_overlay(oid, {"type": kind})
                return jresp({"ok": True, "clients": len(self.overlay_clients.get(oid, ()))})
            return h
        R("GET", "/api/overlays", ov_list); R("POST", "/api/overlays", ov_create)
        R("GET", r"/api/overlays/(?P<id>[a-z0-9-]+)", ov_get); R("PUT", r"/api/overlays/(?P<id>[a-z0-9-]+)", ov_update)
        R("DELETE", r"/api/overlays/(?P<id>[a-z0-9-]+)", ov_delete)
        R("POST", r"/api/overlays/(?P<id>[a-z0-9-]+)/duplicate", ov_dup); R("POST", r"/api/overlays/(?P<id>[a-z0-9-]+)/reset", ov_reset)
        R("POST", r"/api/overlays/(?P<id>[a-z0-9-]+)/reload", ov_cmd("reload")); R("POST", r"/api/overlays/(?P<id>[a-z0-9-]+)/clear", ov_cmd("clear"))
        R("POST", r"/api/overlays/(?P<id>[a-z0-9-]+)/visibility", ov_cmd("visibility"))

        # canvases (streaming-server convenience: which overlay is selected for which canvas)
        def canv_get(req): self.need_auth(req); return jresp(self.db.kv_get("canvases", {}))
        def canv_put(req):
            self.need_auth(req); name, b = req.params["name"], req.json(); oid = b.get("overlay")
            if oid not in self.overlay_cache: raise HTTPError(400, "unknown overlay")
            c = self.db.kv_get("canvases", {}); c[name] = oid; self.db.kv_set("canvases", c)
            return jresp({"canvas": name, **self.overlay_urls(oid, req), "overlay": oid})
        R("GET", "/api/canvases", canv_get); R("PUT", r"/api/canvases/(?P<name>[\w-]{1,32})", canv_put)

        # platforms
        def pl_list(req): self.need_auth(req); return jresp([self.platform_status(p) for p in PLATFORMS])
        def pl_one(req):
            self.need_auth(req); p = req.params["p"]
            if p not in self.adapter_classes: raise HTTPError(404, "unknown platform")
            return jresp(self.platform_status(p))
        async def pl_connect(req):
            self.need_auth(req); await self.connect_platform(req.params["p"]); return jresp(self.platform_status(req.params["p"]))
        async def pl_disconnect(req):
            self.need_auth(req); p = req.params["p"]
            if p not in self.adapter_classes: raise HTTPError(404, "unknown platform")
            await self.disconnect_platform(p); return jresp(self.platform_status(p))
        def pl_config(req):
            self.need_auth(req); p = req.params["p"]
            if p not in self.adapter_classes: raise HTTPError(404, "unknown platform")
            b = req.json(); fields = {f["key"]: f for f in self.adapter_classes[p].fields}; rec = self.db.platform_get(p)
            cfg, sec = dict(rec["config"]), dict(rec["secrets"])
            for k, v in (b.get("config") or {}).items():
                if k in fields and not fields[k].get("secret") and isinstance(v, str): cfg[k] = v.strip()[:300]
            for k, v in (b.get("secrets") or {}).items():
                if k in fields and fields[k].get("secret") and isinstance(v, str) and v.strip():
                    if k == "api_url":
                        from urllib.parse import urlsplit
                        u = urlsplit(v.strip())
                        if u.scheme != "https" or not (u.hostname or "").endswith("rumble.com"): raise HTTPError(400, "Rumble API URL must be an https://*.rumble.com URL")
                    sec[k] = v.strip()[:500]
            self.db.platform_put(p, config=cfg, secrets=sec); return jresp(self.platform_status(p))
        def pl_delete_creds(req):
            self.need_auth(req); p = req.params["p"]
            if p not in self.adapter_classes: raise HTTPError(404, "unknown platform")
            self.db.platform_put(p, secrets={}); return jresp(self.platform_status(p))
        R("GET", "/api/platforms", pl_list); R("GET", r"/api/platforms/(?P<p>[a-z]+)", pl_one)
        R("POST", r"/api/platforms/(?P<p>[a-z]+)/connect", pl_connect); R("POST", r"/api/platforms/(?P<p>[a-z]+)/disconnect", pl_disconnect)
        R("PUT", r"/api/platforms/(?P<p>[a-z]+)/config", pl_config); R("DELETE", r"/api/platforms/(?P<p>[a-z]+)/credentials", pl_delete_creds)

        def status(req):
            self.need_auth(req)
            return jresp({"version": VERSION, "uptime_s": int(time.time() - self.started), "platforms": [self.platform_status(p) for p in PLATFORMS],
                          "overlay_clients": {o: len(c) for o, c in self.overlay_clients.items() if c}, "dropped": dict(self.pipeline.dropped),
                          "queue_depth": self.pipeline.queue.qsize(), "total_real_messages": sum(self.pipeline.counts.values())})
        def activity(req):
            self.need_auth(req); cutoff = time.time() - 60
            return jresp({"per_minute": {p: sum(1 for t in self.rate[p] if t > cutoff) for p in PLATFORMS},
                          "totals": {p: self.pipeline.counts[p] for p in PLATFORMS}, "last_activity": self.pipeline.last_activity})
        def events(req): self.need_auth(req); return jresp(self.db.events(100))
        R("GET", "/api/status", status); R("GET", "/api/activity", activity); R("GET", "/api/events", events)

        def test_msg(req):
            self.need_auth(req); b = req.json(); p = b.get("platform", "twitch")
            if p not in PLATFORMS: raise HTTPError(400, "unknown platform")
            m = self.pipeline.submit({"platform": p, "username": str(b.get("username", "TestUser"))[:30], "text": str(b.get("text", "This is a simulated test message"))[:200],
                                      "platform_msg_id": "test-" + secrets.token_hex(6), "simulated": True, "is_mod": bool(b.get("is_mod")), "is_member": bool(b.get("is_member")),
                                      "meta": {"test": True, **({"target_overlay": b["overlay"]} if b.get("overlay") in self.overlay_cache else {})}})
            return jresp({"ok": bool(m), "simulated": True})
        R("POST", "/api/test-message", test_msg)

        # external ingest (authorised collectors for SOOP / Nimo / Instagram / anything else)
        def ingest(req):
            tok = req.headers.get("authorization", "")
            if not (tok.startswith("Bearer ") and (hmac.compare_digest(tok[7:].encode(), self.ingest_token.encode()) or self.auth.bearer_ok(tok))): raise HTTPError(401, "bearer token required")
            p = req.params["p"]; a = self.adapters.get(p)
            if not a: raise HTTPError(409, f"{p} is not connected; connect it in the dashboard first")
            b = req.json(); items = b.get("messages", [b]); n = 0
            for it in items[:100]:
                if not isinstance(it, dict): continue
                it = {k: v for k, v in it.items() if k not in ("platform", "simulated", "seq", "id")}
                (a.ingest if isinstance(a, ExternalAdapter) else a.push)(**it) if it.get("username") else None; n += 1
            return jresp({"accepted": n})
        R("POST", r"/api/ingest/(?P<p>[a-z]+)", ingest)

        # Instagram live_comments webhook (Meta)
        def ig_verify(req):
            _, sec = self.adapter_inputs("instagram"); q = req.query
            if q.get("hub.mode") == "subscribe" and sec.get("verify_token") and hmac.compare_digest(q.get("hub.verify_token", "").encode(), sec["verify_token"].encode()):
                return resp(q.get("hub.challenge", ""))
            raise HTTPError(403, "verify token mismatch")
        def ig_event(req):
            _, sec = self.adapter_inputs("instagram"); secret = sec.get("app_secret", "")
            sig = req.headers.get("x-hub-signature-256", "")
            if not secret or not hmac.compare_digest(sig.encode(), ("sha256=" + hmac.new(secret.encode(), req.body, hashlib.sha256).hexdigest()).encode()): raise HTTPError(403, "bad signature")
            a = self.adapters.get("instagram")
            if a:
                for e in req.json().get("entry", []):
                    for ch in e.get("changes", []):
                        if ch.get("field") != "live_comments": continue
                        v = ch.get("value", {}); frm = v.get("from", {})
                        if frm.get("username") and v.get("text"): a.ingest(platform_msg_id=str(v.get("id", "")), username=frm["username"], text=v["text"], meta={"from_id": frm.get("id")})
            return jresp({"ok": True})
        R("GET", "/webhooks/instagram", ig_verify); R("POST", "/webhooks/instagram", ig_event)

        # WebSockets
        async def pump(req, handshake, client, hello):
            ws = await handshake()
            if not ws: return
            client.ws = ws
            try:
                await ws.send_text(json.dumps(hello))
                async def writer():
                    while True: await ws.send_text(await client.q.get())
                async def reader():
                    while True: await ws.recv()
                done, pend = await asyncio.wait([asyncio.ensure_future(writer()), asyncio.ensure_future(reader())], return_when=asyncio.FIRST_COMPLETED)
                for t in pend: t.cancel()
                for t in done:
                    try: t.exception()                 # mark retrieved (WSClosed on client disconnect is normal)
                    except asyncio.CancelledError: pass
            except (WSClosed, ConnectionError): pass
            finally: await ws.close()
        async def ws_overlay(req, handshake):
            oid = req.params["id"]
            if oid not in self.overlay_cache: return await _reject(handshake, 404)
            if not self.overlay_key_ok(req): return await _reject(handshake, 403)
            c = Client(None, oid); self.overlay_clients[oid].add(c)
            try: await pump(req, handshake, c, {"type": "hello", "overlay": oid, "settings": self.overlay_cache[oid]["settings"], "backlog": self.backlog_for(oid, 50), "server_time": time.time()})
            finally: self.overlay_clients[oid].discard(c)
        async def ws_admin(req, handshake):
            if not self.is_authed(req): return await _reject(handshake, 401)
            c = Client(None); self.admin_clients.add(c)
            try: await pump(req, handshake, c, {"type": "hello", "history": [m.to_dict() for m in list(self.pipeline.history)[-50:]]})
            finally: self.admin_clients.discard(c)
        async def _reject(handshake, code):
            ws = await handshake()
            if ws: await ws.close(4000 + code)
        s.ws(r"/ws/overlay/(?P<id>[a-z0-9-]+)", ws_overlay); s.ws(r"/ws/admin", ws_admin)

    # ---- lifecycle --------------------------------------------------------------------------------------------------------
    async def heartbeat(self):
        while True:
            await asyncio.sleep(5)
            if self.admin_clients:
                t = json.dumps({"type": "status", "platforms": [self.platform_status(p) for p in PLATFORMS]})
                for c in self.admin_clients: c.offer(t)

    async def start(self, host="0.0.0.0", port=8080):
        self.tasks = [asyncio.ensure_future(self.pipeline.run()), asyncio.ensure_future(self.heartbeat())]
        port = await self.server.start(host, port)
        for p in PLATFORMS:                                 # recover after sandbox restart: reconnect everything that was enabled
            if self.db.platform_get(p)["enabled"]:
                try: await self.connect_platform(p)
                except Exception as e: self._log("error", p, f"auto-start failed: {e}")
        return port

    async def stop(self):
        for p in list(self.adapters): await self.disconnect_platform(p, persist=False)   # keep 'enabled' so a restart resumes them
        for c in list(self.admin_clients) + [c for s in self.overlay_clients.values() for c in s]:
            if c.ws: await c.ws.close(1001)
        await self.server.stop()
        for t in self.tasks: t.cancel()

async def amain():
    host, port = os.environ.get("MALIKCHAT_HOST", "0.0.0.0"), int(os.environ.get("PORT", os.environ.get("MALIKCHAT_PORT", "8080")))
    app = App(); bound = await app.start(host, port)
    print(f"[malikchat] v{VERSION} listening on {host}:{bound}", file=sys.stderr)
    stop = asyncio.Event(); loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM): loop.add_signal_handler(sig, stop.set)
    await stop.wait(); print("[malikchat] shutting down", file=sys.stderr); await app.stop()

def main(): asyncio.run(amain())
