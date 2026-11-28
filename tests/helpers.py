import asyncio, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from malikchat.app import App
from malikchat import wsproto

async def http(port, method, path, body=None, headers=None, raw_body=None):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else b"")
    h = {"Host": f"127.0.0.1:{port}", "Content-Length": str(len(data)), "Connection": "close", **(headers or {})}
    w.write((f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n").encode() + data)
    await w.drain()
    raw = await r.read(); w.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n"); status = int(lines[0].split()[1])
    hdrs = {k.lower(): v for k, v in (l.split(": ", 1) for l in lines[1:] if ": " in l)}
    try: js = json.loads(payload)
    except Exception: js = None
    return status, hdrs, js, payload

async def make_app(data_dir=None, **kw):
    app = App(data_dir=data_dir or tempfile.mkdtemp(), admin_password=kw.pop("admin_password", "pw"), api_token=kw.pop("api_token", "tok"), **kw)
    port = await app.start("127.0.0.1", 0)
    return app, port

AUTH = {"Authorization": "Bearer tok"}

async def ws_open(port, path, headers=None):
    return await wsproto.connect(f"ws://127.0.0.1:{port}{path}", headers)

async def ws_next(ws, typ="message", timeout=3):
    while True:
        d = json.loads(await asyncio.wait_for(ws.recv(), timeout))
        if d.get("type") == typ: return d
