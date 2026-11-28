# Integration notes and external-collector contract

All adapters implement `Adapter.run()` (see `malikchat/adapters/base.py`); the supervisor handles errors and exponential backoff (2 s doubling to 120 s, reset after 60 s healthy).
A clean close (stream ended) retries after `ended_retry` seconds (5 s; 30 s for YouTube).

## External collectors (SOOP, Nimo TV, anything else)
Connect the platform in the dashboard first (state "Waiting for collector"), then:
```bash
curl -X POST https://HOST/api/ingest/soop -H "Authorization: Bearer $MALIKCHAT_INGEST_TOKEN" -H "Content-Type: application/json" \
  -d '{"messages":[{"platform_msg_id":"abc123","username":"viewer","text":"hello","avatar":"https://...","is_mod":false,"badges":[{"name":"fan"}]}]}'
```
Up to 100 messages per call. `platform_msg_id` should be stable so retries are de-duplicated. `platform`, `simulated`, `seq`, `id` are ignored/overwritten.
Only use collectors that your account and the platform's terms permit. This project ships none for SOOP or Nimo because I found no documented public chat API for either.

## Instagram
Needs: an Instagram professional account, a Meta app with the Instagram API and the permissions for Live comments, and App Review approval.
Set the webhook callback to `https://HOST/webhooks/instagram`, enter the verify token and app secret in the dashboard (or `MALIKCHAT_INSTAGRAM_*`), subscribe to `live_comments`.
Requests are rejected unless the `X-Hub-Signature-256` HMAC matches. Eligibility and the exact payload shape must be checked against Meta's current docs: the parser is written from memory.
Alternatively post comments from an authorised external collector to `/api/ingest/instagram`.

## YouTube
Unofficial. Install `pytchat-ng` (or `pytchat`). Accepts a watch/live/youtu.be URL, an 11-character id, or a channel URL (`/@handle`, `/channel/UC...`); for channels it finds the current live stream and retries every 30 s when offline.
Extracts name, text, avatar, member, moderator, verified, Super Chat events. Custom emotes are delivered as text by this library. Not covered: anything the library does not expose.
To switch libraries, rewrite only `adapters/youtube.py` (emit via `self.push(...)`).

## Twitch / Kick / TikTok / Rumble
See the README table. Twitch needs no credentials to read; supply username + OAuth token for an authenticated connection (stored server-side, masked in the API, deletable).
