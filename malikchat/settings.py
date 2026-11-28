"""Overlay settings schema: defaults + strict sanitising (nothing unknown is stored)."""
import copy, re
from .models import PLATFORMS

DEFAULTS = {
    "platforms": list(PLATFORMS),            # which platforms this overlay shows
    "platform_overrides": {},                # {platform: {icon_visible, username_color, layout}}
    # typography
    "font_family": "Inter, 'Segoe UI', Arial, sans-serif", "font_size": 22, "font_weight": 500,
    "username_size": 22, "message_size": 22, "username_weight": 800, "line_height": 1.25, "text_align": "left",
    # colors
    "username_color": "#ffffff", "message_color": "#ffffff", "use_platform_colors": False,
    "platform_colors": {}, "use_user_colors": True,
    "outline_color": "#000000", "outline_width": 2, "shadow": "0 2px 4px rgba(0,0,0,.8)",
    # messages
    "max_messages": 8, "message_spacing": 8, "lifetime": 0, "anim_in": "slide", "anim_out": "fade", "anim_speed": 250,
    "show_avatar": False, "show_badges": True, "show_platform_name": False, "show_icon": True, "show_timestamp": False,
    "show_test_label": True, "hide_commands": False,
    # icons
    "icon_size": 26, "icon_spacing": 8, "icon_mode": "color", "icon_mono_color": "#ffffff", "icon_position": "before",
    # layout
    "layout": "vertical", "max_width": 900, "max_height": 700, "align": "left", "position": "bottom-left", "margin": 24,
    "custom_css": "", "visible": True,
}
ENUMS = {"text_align": {"left", "center", "right"}, "anim_in": {"none", "slide", "fade", "pop", "zoom"},
         "anim_out": {"none", "fade", "slide"}, "icon_mode": {"color", "mono"}, "icon_position": {"before", "after"},
         "layout": {"vertical", "horizontal"}, "align": {"left", "center", "right"},
         "position": {"top-left", "top-right", "bottom-left", "bottom-right", "top-center", "bottom-center", "center"}}
RANGES = {"font_size": (8, 120), "username_size": (8, 120), "message_size": (8, 120), "font_weight": (100, 900),
          "username_weight": (100, 900), "line_height": (0.8, 3), "outline_width": (0, 12), "max_messages": (1, 50),
          "message_spacing": (0, 100), "lifetime": (0, 3600), "anim_speed": (0, 3000), "icon_size": (8, 128),
          "icon_spacing": (0, 64), "max_width": (100, 4000), "max_height": (50, 4000), "margin": (0, 400)}
BOOLS = {"use_platform_colors", "use_user_colors", "show_avatar", "show_badges", "show_platform_name", "show_icon",
         "show_timestamp", "show_test_label", "hide_commands", "visible"}
COLORS = {"username_color", "message_color", "outline_color", "icon_mono_color"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
SAFE_FONT = re.compile(r"^[\w\s,'\"\-\.]{1,200}$")
SAFE_SHADOW = re.compile(r"^[\w\s#\.,\(\)%\-]{0,200}$")

def sanitize_css(css: str) -> str:
    css = css[:20000]
    css = re.sub(r"</", "<\\/", css)                       # cannot close the <style> tag
    css = re.sub(r"@import[^;]*;?", "", css, flags=re.I)    # no remote stylesheets
    css = re.sub(r"expression\s*\(|javascript:", "", css, flags=re.I)
    return css

def sanitize(inp: dict, base: "dict | None" = None) -> dict:
    out = copy.deepcopy(base if base is not None else DEFAULTS)
    for k, v in (inp or {}).items():
        if k not in DEFAULTS: continue
        try:
            if k == "platforms": out[k] = [p for p in v if p in PLATFORMS]
            elif k == "platform_overrides":
                out[k] = {p: {kk: vv for kk, vv in o.items() if kk in ("icon_visible", "username_color", "layout", "show_platform_name")
                              and (kk == "icon_visible" and isinstance(vv, bool) or kk == "show_platform_name" and isinstance(vv, bool)
                                   or kk == "username_color" and isinstance(vv, str) and HEX.match(vv) or kk == "layout" and vv in ENUMS["layout"])}
                          for p, o in v.items() if p in PLATFORMS and isinstance(o, dict)}
            elif k == "platform_colors": out[k] = {p: c for p, c in v.items() if p in PLATFORMS and isinstance(c, str) and HEX.match(c)}
            elif k in ENUMS: out[k] = v if v in ENUMS[k] else out[k]
            elif k in RANGES: lo, hi = RANGES[k]; out[k] = min(hi, max(lo, float(v) if isinstance(DEFAULTS[k], float) else int(float(v))))
            elif k in BOOLS: out[k] = bool(v)
            elif k in COLORS: out[k] = v if isinstance(v, str) and HEX.match(v) else out[k]
            elif k == "font_family": out[k] = v if isinstance(v, str) and SAFE_FONT.match(v) else out[k]
            elif k == "shadow": out[k] = v if isinstance(v, str) and SAFE_SHADOW.match(v) else out[k]
            elif k == "custom_css": out[k] = sanitize_css(str(v))
        except (ValueError, TypeError, AttributeError):
            continue
    return out

PRESETS = {  # created on first start; one per platform plus main/horizontal/vertical
    "main": ("Main (all platforms)", {}),
    "horizontal": ("Horizontal canvas", {"layout": "vertical", "max_width": 900, "position": "bottom-left"}),
    "vertical": ("Vertical canvas", {"layout": "vertical", "max_width": 520, "font_size": 26, "username_size": 26, "message_size": 26, "position": "bottom-center", "align": "center"}),
}
for _p in PLATFORMS: PRESETS[_p] = (f"{_p} only", {"platforms": [_p]})
