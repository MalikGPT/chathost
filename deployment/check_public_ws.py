#!/usr/bin/env python3
"""Verify that the PUBLIC URL (e.g. a Daytona preview URL) really passes HTTPS and secure WebSockets.
Usage: python3 deployment/check_public_ws.py https://<public-base-url> [overlay-id] [overlay-key]
Exit code 0 = /health OK and a wss:// overlay socket delivered its hello frame."""
import asyncio, json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from malikchat import wsproto

async def main(base, oid, key):
    base = base.rstrip("/")
    with urllib.request.urlopen(base + "/health", timeout=15) as r:
        print("health:", r.status, r.read().decode()[:120])
    ws = await wsproto.connect(base.replace("http", "ws", 1) + f"/ws/overlay/{oid}" + (f"?key={key}" if key else ""))
    hello = json.loads(await asyncio.wait_for(ws.recv(), 10)); await ws.close()
    print("websocket:", "OK" if hello.get("type") == "hello" else "unexpected frame", "| overlay:", hello.get("overlay"))
    return 0 if hello.get("type") == "hello" else 1

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "main", sys.argv[3] if len(sys.argv) > 3 else "")))
