"""Rumble via the Live Stream API URL from your Rumble account (polling). Response schema handled defensively."""
import asyncio, json, urllib.request
from urllib.parse import urlsplit
from .base import Adapter, NotConfigured

def fetch_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MalikGPT-Combined-Chat"}), timeout=15) as r: return json.load(r)

def extract_messages(data):
    """Find chat message dicts anywhere under livestreams[*].chat.recent_messages (tolerant of schema changes)."""
    out = []
    for ls in (data.get("livestreams") or ([data] if "chat" in data else [])):
        chat = ls.get("chat") or {}
        out += [m for m in chat.get("recent_messages", []) if isinstance(m, dict)]
    return out

class RumbleAdapter(Adapter):
    platform = "rumble"
    status_label = "implemented_untested_live"
    notes = ("Rumble has no public chat socket. This adapter polls the per-account Live Stream API URL that Rumble gives you "
             "(Rumble account > Settings > Live Stream API) and reads chat from its response. The response schema was written from memory of Rumble's "
             "documentation and has NOT been verified against a live account. Anything else (public channel URLs without that key) must use the external ingest endpoint.")
    fields = [{"key": "api_url", "label": "Rumble Live Stream API URL", "secret": True, "placeholder": "https://rumble.com/-livestream-api/get-data?key=..."}]

    async def run(self):
        url = self.secrets.get("api_url") or self.config.get("api_url", "")
        if not url: raise NotConfigured("Rumble Live Stream API URL is not set")
        if urlsplit(url).scheme not in ("https", "http"): raise NotConfigured("invalid Rumble API URL")
        loop = asyncio.get_running_loop()
        while True:
            data = await loop.run_in_executor(None, fetch_json, url)
            if self.state != "connected": self.connected()
            for m in extract_messages(data):
                u = m.get("user") or {}
                name = m.get("username") or u.get("username") or ""
                self.push(platform_msg_id=str(m.get("id", "")), username=name, text=m.get("text", ""), avatar=u.get("picture", "") or "",
                          badges=[{"name": b if isinstance(b, str) else b.get("label", "")} for b in (m.get("badges") or u.get("badges") or [])],
                          meta={"raw_keys": sorted(m.keys())[:12]})
            await asyncio.sleep(3)
