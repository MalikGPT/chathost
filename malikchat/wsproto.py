"""Minimal RFC 6455 WebSocket server + client on asyncio (stdlib only)."""
import asyncio, base64, hashlib, os, struct, ssl as _ssl
from urllib.parse import urlsplit

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME = 1 << 20

class WSClosed(Exception):
    pass

def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()

class WebSocket:
    def __init__(self, reader, writer, mask: bool):
        self.r, self.w, self.mask, self.closed = reader, writer, mask, False
        self._lock = asyncio.Lock()

    async def _send(self, opcode: int, payload: bytes):
        if self.closed:
            raise WSClosed()
        hdr = bytearray([0x80 | opcode])
        m = 0x80 if self.mask else 0
        n = len(payload)
        if n < 126: hdr.append(m | n)
        elif n < 65536: hdr += bytes([m | 126]) + struct.pack(">H", n)
        else: hdr += bytes([m | 127]) + struct.pack(">Q", n)
        if self.mask:
            key = os.urandom(4)
            hdr += key
            payload = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
        async with self._lock:
            try:
                self.w.write(bytes(hdr) + payload)
                await self.w.drain()
            except (ConnectionError, OSError):
                self.closed = True
                raise WSClosed()

    async def send_text(self, text: str): await self._send(0x1, text.encode())

    async def recv(self) -> str | bytes:
        """Return next text/binary message; handles ping/pong/close/fragments."""
        buf, first = b"", None
        while True:
            try:
                b1, b2 = await self.r.readexactly(2)
                fin, op, masked, n = b1 & 0x80, b1 & 0x0F, b2 & 0x80, b2 & 0x7F
                if n == 126: n = struct.unpack(">H", await self.r.readexactly(2))[0]
                elif n == 127: n = struct.unpack(">Q", await self.r.readexactly(8))[0]
                if n > MAX_FRAME:
                    await self.close(1009); raise WSClosed()
                key = await self.r.readexactly(4) if masked else None
                data = await self.r.readexactly(n)
            except (asyncio.IncompleteReadError, ConnectionError, OSError):
                self.closed = True
                raise WSClosed()
            if key: data = bytes(b ^ key[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                await self.close(); raise WSClosed()
            if op == 0x9:
                await self._send(0xA, data); continue
            if op == 0xA: continue
            if op in (0x1, 0x2) and first is None: first = op
            buf += data
            if fin:
                return buf.decode() if first == 0x1 else buf

    async def close(self, code: int = 1000):
        if not self.closed:
            try: await self._send(0x8, struct.pack(">H", code))
            except WSClosed: pass
            self.closed = True
        try: self.w.close()
        except Exception: pass

async def server_handshake(reader, writer, headers: dict) -> "WebSocket | None":
    key = headers.get("sec-websocket-key")
    if headers.get("upgrade", "").lower() != "websocket" or not key:
        return None
    writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                  "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept_key(key)).encode())
    await writer.drain()
    return WebSocket(reader, writer, mask=False)

async def connect(url: str, headers: "dict | None" = None, timeout: float = 15) -> WebSocket:
    u = urlsplit(url)
    tls = u.scheme == "wss"
    port = u.port or (443 if tls else 80)
    ctx = _ssl.create_default_context() if tls else None
    r, w = await asyncio.wait_for(asyncio.open_connection(u.hostname, port, ssl=ctx), timeout)
    key = base64.b64encode(os.urandom(16)).decode()
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    h = {"Host": u.netloc, "Upgrade": "websocket", "Connection": "Upgrade",
         "Sec-WebSocket-Key": key, "Sec-WebSocket-Version": "13", **(headers or {})}
    w.write((f"GET {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n").encode())
    await w.drain()
    status = (await asyncio.wait_for(r.readline(), timeout)).decode()
    if " 101 " not in status:
        w.close(); raise ConnectionError("WebSocket handshake failed: " + status.strip())
    while (await r.readline()) not in (b"\r\n", b""):
        pass
    return WebSocket(r, w, mask=True)
