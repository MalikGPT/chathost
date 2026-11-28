"""Twitch chat via IRC-over-TLS (official, documented). Anonymous read works without credentials."""
import asyncio, ssl
from .base import Adapter, NotConfigured

def parse_tags(raw: str) -> dict:
    out = {}
    for kv in raw.split(";"):
        k, _, v = kv.partition("="); out[k] = v.replace("\\s", " ").replace("\\:", ";").replace("\\\\", "\\")
    return out

def parse_privmsg(line: str):
    """'@tags :nick!nick@nick.tmi.twitch.tv PRIVMSG #chan :text' -> (tags, nick, text) or None"""
    if not line.startswith("@"): return None
    tags_raw, _, rest = line[1:].partition(" ")
    parts = rest.split(" ", 3)
    if len(parts) < 4 or parts[1] != "PRIVMSG": return None
    text = parts[3][1:] if parts[3].startswith(":") else parts[3]
    return parse_tags(tags_raw), parts[0].lstrip(":").split("!")[0], text

class TwitchAdapter(Adapter):
    platform = "twitch"
    status_label = "implemented_untested_live"
    notes = ("Official IRC chat interface. Anonymous (read-only) works with just a channel name; an OAuth token is only needed "
             "for an authenticated connection. Profile pictures and badge images need the Helix API (not implemented). "
             "BTTV/7TV third-party emotes are not implemented.")
    fields = [{"key": "channel", "label": "Channel name", "placeholder": "your_channel"},
              {"key": "username", "label": "Bot/account username (optional)"},
              {"key": "oauth", "label": "OAuth token (optional)", "secret": True}]

    async def run(self):
        chan = self.config.get("channel", "").strip().lstrip("#").lower()
        if not chan: raise NotConfigured("Twitch channel name is not set")
        host, port, tls = self.config.get("host", "irc.chat.twitch.tv"), int(self.config.get("port", 6697)), self.config.get("tls", True)
        tok, user = self.secrets.get("oauth", ""), self.config.get("username", "")
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port, ssl=ssl.create_default_context() if tls else None), 15)
        try:
            if tok and user: w.write(f"PASS {'oauth:' + tok.removeprefix('oauth:')}\r\nNICK {user.lower()}\r\n".encode())
            else: w.write(b"PASS SCHMOOPIIE\r\nNICK justinfan48213\r\n")
            w.write(f"CAP REQ :twitch.tv/tags twitch.tv/commands\r\nJOIN #{chan}\r\n".encode()); await w.drain()
            while True:
                raw = await asyncio.wait_for(r.readline(), 420)     # Twitch pings every ~5 min
                if not raw: return
                line = raw.decode("utf8", "replace").rstrip("\r\n")
                if line.startswith("PING"): w.write(("PONG" + line[4:] + "\r\n").encode()); await w.drain(); continue
                if "NOTICE" in line and "Login authentication failed" in line: raise PermissionError("Twitch rejected the OAuth token")
                if " 366 " in line or " ROOMSTATE " in line or "GLOBALUSERSTATE" in line: self.connected() if self.state != "connected" else None
                p = parse_privmsg(line)
                if not p: continue
                if self.state != "connected": self.connected()
                tags, nick, text = p
                action = text.startswith("\x01ACTION ")
                if action: text = text[8:].rstrip("\x01")
                badges = [{"name": b.split("/")[0], "version": b.split("/")[-1]} for b in tags.get("badges", "").split(",") if b]
                emotes = []
                for e in filter(None, tags.get("emotes", "").split("/")):
                    eid, _, spans = e.partition(":")
                    for sp in spans.split(","):
                        s, _, en = sp.partition("-")
                        emotes.append({"start": int(s), "end": int(en), "url": f"https://static-cdn.jtvnw.net/emoticons/v2/{eid}/default/dark/2.0"})
                names = {b["name"] for b in badges}
                self.push(platform_msg_id=tags.get("id", ""), username=tags.get("display-name") or nick, text=text, color=tags.get("color", ""),
                          badges=badges, is_mod=tags.get("mod") == "1" or "moderator" in names or "broadcaster" in names,
                          is_member=tags.get("subscriber") == "1", is_verified="partner" in names,
                          emotes=sorted(emotes, key=lambda e: e["start"]), timestamp=int(tags.get("tmi-sent-ts", 0) or 0) / 1000 or None or __import__("time").time(),
                          meta={"vip": "vip" in names, "action": action, "user_id": tags.get("user-id", "")})
        finally:
            w.close()
