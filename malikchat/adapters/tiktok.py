"""TikTok LIVE via the unofficial TikTokLive library (optional dependency)."""
import asyncio
from .base import Adapter, NotConfigured

class TikTokAdapter(Adapter):
    platform = "tiktok"
    status_label = "implemented_untested_live"
    notes = ("Unofficial: uses the community `TikTokLive` package (pip install TikTokLive), which is not a TikTok-sanctioned API and can break or be "
             "rate-limited, especially from datacenter IPs such as cloud sandboxes. Only works while the account is live. Gifts and chat are parsed; other events are ignored.")
    fields = [{"key": "username", "label": "TikTok @username", "placeholder": "@username"}]

    async def run(self):
        name = self.config.get("username", "").strip()
        if not name: raise NotConfigured("TikTok username is not set")
        try:
            from TikTokLive import TikTokLiveClient
            from TikTokLive.events import CommentEvent, ConnectEvent, GiftEvent, LiveEndEvent
        except ImportError: raise NotConfigured("TikTokLive is not installed (pip install TikTokLive)")
        client = TikTokLiveClient(unique_id=name if name.startswith("@") else "@" + name)
        def av(u):
            try: return u.avatar_thumb.urls[0]
            except Exception: return ""
        async def on_connect(_): self.connected()
        async def on_comment(e):
            u = e.user; self.push(platform_msg_id=str(getattr(e, "msg_id", "") or ""), username=getattr(u, "nickname", "") or getattr(u, "unique_id", "?"),
                                  text=e.comment, avatar=av(u), meta={"unique_id": getattr(u, "unique_id", "")})
        async def on_gift(e):
            try:
                if e.gift.streakable and e.streaking: return       # count only the final gift of a streak
            except Exception: pass
            u = e.user; self.push(username=getattr(u, "nickname", "?"), text=f"sent {getattr(e.gift, 'name', 'a gift')} x{getattr(e, 'repeat_count', 1)}",
                                  avatar=av(u), event="gift", meta={"gift": getattr(e.gift, "name", "")})
        client.add_listener(ConnectEvent, on_connect); client.add_listener(CommentEvent, on_comment)
        client.add_listener(GiftEvent, on_gift)
        try: await client.connect()
        finally:
            try: await client.disconnect()
            except Exception: pass
