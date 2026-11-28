# Streaming-server API

Base: your public URL. Auth: `Authorization: Bearer $MALIKCHAT_API_TOKEN` (or the dashboard session cookie). All bodies are JSON. `GET /health` is public.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/overlays | List overlays; each has `overlay_url` and `ws_url` |
| POST | /api/overlays | Create `{id, name, settings?}` |
| GET/PUT/DELETE | /api/overlays/{id} | Read / change `{name?, settings?}` (pushed live) / delete |
| POST | /api/overlays/{id}/duplicate | `{id, name?}` |
| POST | /api/overlays/{id}/reload | Reload browsers showing it; returns client count |
| POST | /api/overlays/{id}/visibility | `{visible: bool}` |
| POST | /api/overlays/{id}/clear \| /reset | Clear on-screen messages / reset settings |
| GET | /api/canvases, PUT /api/canvases/{name} | `{overlay: id}`: stored overlay selection per canvas (for your server to read) |
| GET | /api/status | Platforms, overlay client counts, queue depth, drop counters |
| GET | /api/platforms, /api/platforms/{p} | State, error, counts, implementation status |
| POST | /api/platforms/{p}/connect \| /disconnect | Start / stop one platform (others unaffected) |
| PUT | /api/platforms/{p}/config | `{config:{}, secrets:{}}` |
| DELETE | /api/platforms/{p}/credentials | Remove saved secrets |
| GET | /api/activity, /api/events | Messages/minute + totals; recent errors |
| POST | /api/test-message | `{platform, text?, overlay?}` simulated, tagged TEST |
| POST | /api/ingest/{p} | External collector input (ingest token) |

Overlay page: `GET /overlay/{id}[?key=...]`. Socket: `/ws/overlay/{id}[?key=...]` sends `hello` (settings + backlog), `message`, `settings`, `reload`, `clear`.
Your renderer can load the overlay URL in any Chromium-compatible engine with a transparent background; no OBS needed. The overlay reconnects by itself.
Settings keys and ranges: `malikchat/settings.py`.
