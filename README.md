# MalikGPT Combined Chat

Collects live chat from up to eight platforms into one stream, serves it to transparent browser overlays over WebSockets,
and gives your MalikGPT Streaming Server an API to control those overlays. It does no video encoding and no RTMP.

- **Backend:** Python 3.10+, **standard library only** (own HTTP + RFC 6455 WebSocket server on asyncio). Nothing to `pip install` for the core.
  Chosen because the build sandbox had no network access: this way every core feature could be tested, and a Daytona sandbox needs no dependency step.
- **Storage:** SQLite in `MALIKCHAT_DATA_DIR` (settings, overlays, credentials, enabled platforms, event log). Credentials are never returned by the API.
- **Frontend:** plain HTML/CSS/JS, no build step, no frameworks. The overlay is CSS-animated and keeps at most `max_messages` DOM nodes.

## Quick start
```bash
cp .env.example .env            # set MALIKCHAT_ADMIN_PASSWORD and MALIKCHAT_API_TOKEN
./deployment/start.sh           # then open http://localhost:8080  (dashboard)
pip install -r requirements-optional.txt   # only if you use YouTube / TikTok
./tests/run_all.sh              # 24 Python tests + 13 overlay rendering checks
```
If you set no password/token, they are generated into `data/initial_admin_password.txt` and `data/api_token.txt` (mode 0600), never printed.

Overlay URLs: `/overlay/main`, `/horizontal`, `/vertical`, and one per platform (`/overlay/youtube`, `/twitch`, `/kick`, `/instagram`, `/soop`, `/nimo`, `/rumble`, `/tiktok`).
Create, rename, duplicate and delete more in the dashboard. All overlays share one connection per platform.

## Honest status of each integration
Nothing below is marked "working and tested live", because no platform could be contacted from the build sandbox (no internet).
What *was* tested is each adapter's parsing and reconnect logic against local fake servers (Twitch, Kick) or unit-level checks.

| Platform | Status | How | Main caveat |
|---|---|---|---|
| Twitch | Implemented, not tested live | Official IRC over TLS; anonymous read works with just a channel name | No profile pictures, badge images, or BTTV/7TV emotes yet |
| Kick | Implemented, not tested live | Kick's public Pusher socket (unofficial) | Chatroom-id lookup is often blocked by Cloudflare: paste the id manually. No avatars |
| YouTube | Implemented, not tested live | **Unofficial, no API key**, via `pytchat-ng`/`pytchat` | Library compatibility unverified; YouTube can break it any time |
| TikTok | Implemented, not tested live | Unofficial `TikTokLive` library | Not a TikTok-sanctioned API; may be blocked from datacenter IPs |
| Rumble | Implemented, not tested live | Polls your account's Live Stream API URL | Response schema written from memory, unverified |
| Instagram | Requires permissions | Meta `live_comments` webhook at `/webhooks/instagram` (signature-verified) | Needs a Meta app, professional account and App Review; payload parsing unverified |
| SOOP | Requires external collector | `POST /api/ingest/soop` | No documented public chat API found; nothing guessed |
| Nimo TV | Requires external collector | `POST /api/ingest/nimo` | Same |

An integration never shows "Connected" unless a real connection exists; external-collector platforms show "Waiting for collector" until real data arrives.
Details and limits: `docs/INTEGRATIONS.md`.

## What is and is not done versus your spec
Done and tested offline: unified message model, de-duplication, strict ordering, per-platform rate limiting, bounded queues, WebSocket fan-out,
supervised reconnect with backoff, graceful shutdown, persistence and restart recovery, dashboard login (scrypt + signed cookie, lockout, CSRF origin check),
bearer-token API, multiple overlays with independent settings, platform filters, per-platform icon/color/placement overrides, live preview, test messages (always tagged TEST and never counted as real).

**Not done / needs you:**
- **Official logos:** the SVGs in `assets/platform-icons/` are simplified stand-ins I drew (SOOP and Nimo are generic placeholders). Replace with official files of the same names. See that folder's README.
- **Custom font uploads and custom image assets:** not implemented. Use installed fonts via the font-family field.
- **Twitch/Kick profile pictures, Twitch third-party emotes (BTTV/7TV):** not implemented.
- **Visual browser testing:** no browser was available. Overlay logic is tested under Node with a DOM shim; real pixel rendering and OBS/CEF behavior are untested.
- **Daytona deployment:** not performed. See `docs/DAYTONA.md`.
- Only one dashboard user (single admin password).

## Layout
```
malikchat/   app.py (wiring+routes) httpd.py wsproto.py pipeline.py models.py settings.py db.py auth.py
  adapters/  base.py twitch.py kick.py youtube.py tiktok.py rumble.py external.py (soop, nimo, instagram)
frontend/    dashboard.html  overlay.html  static/{dashboard,overlay}.{js,css}
assets/platform-icons/   one SVG per platform (local, no external image URLs)
deployment/  start.sh  supervise.sh  check_public_ws.py        tests/  test_all.py  overlay_dom_test.js  run_all.sh
```
To change one platform, edit only its file in `malikchat/adapters/`.
