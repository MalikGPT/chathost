from .twitch import TwitchAdapter
from .kick import KickAdapter
from .youtube import YouTubeAdapter
from .tiktok import TikTokAdapter
from .rumble import RumbleAdapter
from .external import SoopAdapter, NimoAdapter, InstagramAdapter

REGISTRY = {c.platform: c for c in (TwitchAdapter, KickAdapter, YouTubeAdapter, TikTokAdapter, RumbleAdapter, SoopAdapter, NimoAdapter, InstagramAdapter)}
