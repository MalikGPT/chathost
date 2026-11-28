"""Kick chat via Kick's public Pusher WebSocket (unofficial/undocumented; can change without notice)."""
import asyncio, json, re, urllib.request
from .base import Adapter, NotConfigured
from .. import wsproto

PUSHER_URL = "wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0&flash=false"
EMOTE_RE = re.compile(r"\[emote:(\d+):([^\]]*)\]")

def parse_kick(data: dict):
    s = data.get("sender") or {}; ident = s.get("identity") or {}
    raw = str(data.get("content", "")); text, emotes = "", []
    pos = 0
    for m in EMOTE_RE.finditer(raw):            # replace [emote:id:name] with the emote name, record span
        text += raw[pos:m.start()]; start = len(text); text += m.group(2)
        emotes.append({"start": start, "end": len(text) - 1, "url": f"https://files.kick.com/emotes/{m.group(1)}/fullsize"}); pos = m.end()
    text += raw[pos:]
    badges = [{"name": b.get("type", ""), "text": b.get("text", "")} for b in ident.get("badges", []) if isinstance(b, dict)]
    names = {b["name"] for b in badges}
    return dict(platform_msg_id=str(data.get("id", "")), username=s.get("username", ""), text=text, color=ident.get("color", ""), badges=badges,
                is_mod="moderator" in names or "broadcaster" in names, is_member="subscriber" in names or "sub_gifter" in names,
                is_verified="verified" in names or "og" in names, emotes=emotes, meta={"user_id": s.get("id")})

def fetch_chatroom_id(slug: str) -> int:
    req = urllib.request.Request(f"https://kick.com/api/v2/channels/{slug}", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r: return int(json.load(r)["chatroom"]["id"])

class KickAdapter(Adapter):
    platform = "kick"
    status_label = "implemented_untested_live"
    notes = ("Uses Kick's public Pusher socket, which is not an officially documented chat API and may break. Looking up the chatroom id "
             "from the channel name is often blocked by Cloudflare; if it fails, paste the numeric chatroom id manually. "
             "Subscription events are parsed only if Kick sends them on the chat channel; profile pictures are not provided.")
    fields = [{"key": "channel", "label": "Channel slug", "placeholder": "channelname"}, {"key": "chatroom_id", "label": "Chatroom id (optional, numeric)"}]

    async def run(self):
        slug = self.config.get("channel", "").strip().lower()
        cid = str(self.config.get("chatroom_id", "")).strip()
        if not slug and not cid: raise NotConfigured("Kick channel (or chatroom id) is not set")
        if not cid:
            try: cid = str(await asyncio.get_running_loop().run_in_executor(None, fetch_chatroom_id, slug))
            except Exception as e: raise NotConfigured(f"Could not look up Kick chatroom id ({type(e).__name__}); enter it manually") from e
        ws = await wsproto.connect(self.config.get("ws_url", PUSHER_URL))
        try:
            await ws.send_text(json.dumps({"event": "pusher:subscribe", "data": {"auth": "", "channel": f"chatrooms.{cid}.v2"}}))
            while True:
                raw = await asyncio.wait_for(ws.recv(), 150)
                ev = json.loads(raw)
                name = ev.get("event", "")
                if name == "pusher:ping": await ws.send_text(json.dumps({"event": "pusher:pong", "data": {}}))
                elif name == "pusher_internal:subscription_succeeded": self.connected()
                elif name == "pusher:error": raise ConnectionError("Pusher error: " + str(ev.get("data"))[:120])
                elif name.endswith("ChatMessageEvent"):
                    d = ev["data"]; d = json.loads(d) if isinstance(d, str) else d
                    if self.state != "connected": self.connected()
                    self.push(**parse_kick(d))
                elif name.endswith("SubscriptionEvent"):
                    d = ev["data"]; d = json.loads(d) if isinstance(d, str) else d
                    self.push(username=d.get("username", "someone"), text="subscribed", event="sub", is_member=True, meta=d)
        finally:
            await ws.close()
