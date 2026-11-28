"""Unified chat message format shared by every platform adapter."""
import time, uuid
from dataclasses import dataclass, field, asdict

PLATFORMS = ["soop", "nimo", "kick", "youtube", "tiktok", "rumble", "twitch", "instagram"]
PLATFORM_NAMES = {"soop": "SOOP", "nimo": "Nimo TV", "kick": "Kick", "youtube": "YouTube",
                  "tiktok": "TikTok", "rumble": "Rumble", "twitch": "Twitch", "instagram": "Instagram"}

@dataclass
class Message:
    platform: str
    username: str
    text: str
    platform_msg_id: str = ""          # id given by the platform (used for de-dup)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    avatar: str = ""
    timestamp: float = field(default_factory=time.time)   # seconds since epoch
    badges: list = field(default_factory=list)            # [{"name":..., "image":...}]
    is_mod: bool = False
    is_verified: bool = False
    is_member: bool = False            # subscriber / member
    color: str = ""
    emotes: list = field(default_factory=list)            # [{"start":i,"end":j,"url":...}] over text
    event: str = "chat"                # chat | superchat | gift | sub | system
    meta: dict = field(default_factory=dict)
    simulated: bool = False            # True only for test messages
    seq: int = 0                       # assigned by the pipeline (global ordering)

    def to_dict(self): return asdict(self)

def clean_text(s: str, limit: int = 500) -> str:
    s = "".join(ch for ch in str(s) if ch.isprintable() or ch in " \n").strip()
    return s[:limit]

def validate(d: dict) -> Message:
    """Validate + normalise an adapter-supplied dict into a Message."""
    if d.get("platform") not in PLATFORMS: raise ValueError("unknown platform")
    user, text = clean_text(d.get("username", ""), 60), clean_text(d.get("text", ""))
    if not user or (not text and d.get("event", "chat") == "chat"): raise ValueError("empty message")
    allowed = {k: d[k] for k in ("platform_msg_id", "avatar", "timestamp", "badges", "is_mod", "is_verified",
               "is_member", "color", "emotes", "event", "meta", "simulated") if k in d}
    m = Message(platform=d["platform"], username=user, text=text, **allowed)
    m.badges = [b for b in m.badges if isinstance(b, dict)][:10]
    m.emotes = [e for e in m.emotes if isinstance(e, dict)][:100]
    m.avatar = m.avatar if str(m.avatar).startswith(("https://", "http://", "/")) else ""
    return m
