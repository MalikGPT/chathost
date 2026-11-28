"""YouTube LIVE chat WITHOUT the YouTube Data API, via the unofficial `pytchat` library (optional dependency)."""
import asyncio, re, urllib.request
from .base import Adapter, NotConfigured

VID = re.compile(r"(?:v=|youtu\.be/|/live/|/embed/)([\w-]{11})")
CANON = re.compile(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"')

def resolve_video_id(url: str) -> str:
    """Accepts a livestream URL / 11-char id directly, or a channel URL (/@handle, /channel/UC...) and finds its current live video."""
    url = url.strip()
    if re.fullmatch(r"[\w-]{11}", url): return url
    m = VID.search(url)
    if m: return m.group(1)
    if "youtube.com" in url:
        live = url.rstrip("/").split("?")[0]
        live = live if live.endswith("/live") else live + "/live"
        req = urllib.request.Request(live, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf8", "replace")
        c = CANON.search(html)
        if c and '"isLive":true' in html.replace(" ", ""): return c.group(1)
        raise LookupError("channel is not live right now")
    raise ValueError("not a YouTube URL or video id")

class YouTubeAdapter(Adapter):
    platform = "youtube"
    status_label = "implemented_untested_live"
    ended_retry = 30                             # poll for the stream restarting every 30 s
    notes = ("Default integration: unofficial, no YouTube Data API key. Uses a pytchat-style Python library that scrapes YouTube's internal chat endpoint "
             "(`pip install pytchat-ng`, an actively released fork of the original pytchat; the code only does `import pytchat`, so either works, but "
             "pytchat-ng compatibility was NOT verified here). YouTube can change its internals at any time and break any such library. "
             "To swap libraries, edit only this file. Stream end is detected; for channel URLs the adapter polls every 30 s until the channel is live.")
    fields = [{"key": "url", "label": "Livestream or channel URL", "placeholder": "https://www.youtube.com/@channel  or  watch?v=..."}]

    async def run(self):
        url = self.config.get("url", "")
        if not url: raise NotConfigured("YouTube livestream/channel URL is not set")
        try: import pytchat
        except ImportError: raise NotConfigured("pytchat is not installed (pip install pytchat)")
        loop = asyncio.get_running_loop()
        try: vid = await loop.run_in_executor(None, resolve_video_id, url)
        except LookupError as e: self.error = str(e); await asyncio.sleep(30); return
        chat = pytchat.create(video_id=vid, interruptable=False)
        self.connected()
        try:
            while chat.is_alive():
                items = await loop.run_in_executor(None, lambda: list(chat.get().sync_items()))
                for c in items:
                    a = c.author
                    badges = [{"name": "member"}] if getattr(a, "isChatSponsor", False) else []
                    ev = "superchat" if c.type in ("superChat", "superSticker") else "chat"
                    self.push(platform_msg_id=c.id, username=a.name, text=c.message or "", avatar=getattr(a, "imageUrl", "") or "",
                              badges=badges, is_mod=bool(getattr(a, "isChatModerator", False)), is_verified=bool(getattr(a, "isVerified", False)),
                              is_member=bool(getattr(a, "isChatSponsor", False)), event=ev,
                              meta={"amount": getattr(c, "amountString", ""), "type": c.type, "owner": bool(getattr(a, "isChatOwner", False))})
                await asyncio.sleep(1.5)
        finally:
            try: chat.terminate()
            except Exception: pass
