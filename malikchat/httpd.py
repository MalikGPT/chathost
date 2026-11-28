"""Tiny asyncio HTTP/1.1 server with routing, static files and WebSocket upgrade (stdlib only)."""
import asyncio, json, mimetypes, os, re
from urllib.parse import urlsplit, parse_qs, unquote
from .wsproto import server_handshake, WSClosed

MAX_BODY = 2 * 1024 * 1024
REASONS = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found", 400: "Bad Request", 401: "Unauthorized",
           403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 413: "Payload Too Large", 429: "Too Many Requests", 500: "Internal Server Error"}

class Request:
    def __init__(self, method, path, query, headers, body, peer):
        self.method, self.path, self.query, self.headers, self.body, self.peer = method, path, query, headers, body, peer
        self.params = {}
        self.cookies = {}
        for part in headers.get("cookie", "").split(";"):
            if "=" in part: k, v = part.strip().split("=", 1); self.cookies[k] = v
    @property
    def ip(self):
        fwd = self.headers.get("x-forwarded-for")
        return (fwd.split(",")[0].strip() if fwd else self.peer) or "?"
    @property
    def https(self): return self.headers.get("x-forwarded-proto", "") == "https"
    def json(self):
        try: v = json.loads(self.body or b"{}")
        except ValueError: raise HTTPError(400, "invalid JSON")
        if not isinstance(v, dict): raise HTTPError(400, "JSON object expected")
        return v

class HTTPError(Exception):
    def __init__(self, status, msg=""): self.status, self.msg = status, msg

def resp(body=b"", status=200, ctype="text/plain; charset=utf-8", headers=None):
    if isinstance(body, str): body = body.encode()
    return status, {"Content-Type": ctype, **(headers or {})}, body

def jresp(obj, status=200, headers=None): return resp(json.dumps(obj), status, "application/json", headers)

class Server:
    def __init__(self, static_dirs: dict):
        self.routes, self.ws_routes, self.static_dirs = [], [], static_dirs
        self.srv = None
    def route(self, method, pattern, handler): self.routes.append((method, re.compile("^" + pattern + "$"), handler))
    def ws(self, pattern, handler): self.ws_routes.append((re.compile("^" + pattern + "$"), handler))

    async def start(self, host, port):
        self.srv = await asyncio.start_server(self._conn, host, port, limit=2**16)
        return self.srv.sockets[0].getsockname()[1]
    async def stop(self):
        if self.srv: self.srv.close(); await self.srv.wait_closed()

    async def _conn(self, r, w):
        peer = (w.get_extra_info("peername") or ("?",))[0]
        try:
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 15)
            lines = head.decode("latin1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            headers = {k.strip().lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:] if ":" in l)}
            u = urlsplit(target); path = unquote(u.path)
            query = {k: v[0] for k, v in parse_qs(u.query).items()}
            n = int(headers.get("content-length", 0) or 0)
            if n > MAX_BODY:
                await self._send(w, *resp("too large", 413)); return
            body = await asyncio.wait_for(r.readexactly(n), 15) if n else b""
            req = Request(method.upper(), path, query, headers, body, peer)
            if headers.get("upgrade", "").lower() == "websocket":
                for pat, h in self.ws_routes:
                    m = pat.match(path)
                    if m:
                        req.params = m.groupdict()
                        if not await h(req, lambda: server_handshake(r, w, headers)):
                            pass
                        return
                await self._send(w, *resp("no ws route", 404)); return
            await self._send(w, *await self._dispatch(req))
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.LimitOverrunError, ConnectionError, ValueError, UnicodeDecodeError):
            pass
        except Exception:
            try: await self._send(w, *resp("internal error", 500))
            except Exception: pass
        finally:
            try: w.close()
            except Exception: pass

    async def _dispatch(self, req):
        allowed = False
        for method, pat, h in self.routes:
            m = pat.match(req.path)
            if m:
                allowed = True
                if method == req.method or (method == "GET" and req.method == "HEAD"):
                    req.params = m.groupdict()
                    try:
                        out = h(req); out = await out if asyncio.iscoroutine(out) else out
                        return out
                    except HTTPError as e: return jresp({"error": e.msg or REASONS.get(e.status, "error")}, e.status)
        if req.method in ("GET", "HEAD"):
            f = self._static(req.path)
            if f: return f
        return jresp({"error": "method not allowed" if allowed else "not found"}, 405 if allowed else 404)

    def _static(self, path):
        for prefix, root in self.static_dirs.items():
            if path.startswith(prefix):
                rel = path[len(prefix):].lstrip("/")
                full = os.path.realpath(os.path.join(root, rel))
                if not full.startswith(os.path.realpath(root) + os.sep) or not os.path.isfile(full): continue
                ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
                if full.endswith(".svg"): ctype = "image/svg+xml"
                with open(full, "rb") as fh: data = fh.read()
                return 200, {"Content-Type": ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/javascript")) else ""),
                             "Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"}, data
        return None

    async def _send(self, w, status, headers, body):
        h = {"Content-Length": str(len(body)), "Connection": "close", "X-Content-Type-Options": "nosniff", **headers}
        w.write(f"HTTP/1.1 {status} {REASONS.get(status, 'OK')}\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in h.items()).encode() + b"\r\n" + body)
        await w.drain()
