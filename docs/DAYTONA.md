# Deploying on Daytona

**Nothing here has been run on Daytona.** The facts below come from Daytona's public docs as read on 2026-11-28; check them against your plan.

## What the docs say that matters
- A sandbox's **filesystem persists through stop/start** (container sandboxes keep it on the runner). Put `MALIKCHAT_DATA_DIR` inside the sandbox filesystem or on a Daytona **volume** to also survive deletion.
- **Processes do not persist.** Memory/processes exist only while the sandbox runs. Either set the **auto-stop interval to 0** (never auto-stop) or relaunch the app after every start.
- Lifecycle policies exist per sandbox: auto-stop (idle minutes), auto-archive (minutes stopped), auto-delete. The default auto-stop has been reported as 15 minutes: set it explicitly.
- Each port gets a **preview URL**; it is private (token required) unless the sandbox preview is set public.

## What I could not confirm (verify before relying on it)
- Whether your plan allows **auto-stop = 0 / always-on** sandboxes, and any resource or runtime limits.
- Whether the preview proxy passes **WebSocket upgrades**, for how long, and whether open sockets count as "activity" that prevents auto-stop.
- Whether a **private** preview URL can be used by your streaming server (it needs the preview token) or the sandbox must be public. Even when public, the dashboard and API still require your password/token; overlays are open unless you set `MALIKCHAT_OVERLAY_KEY`.

Test the last two in one command once deployed:
```bash
python3 deployment/check_public_ws.py https://<your-preview-url> main
```
It checks `/health` over HTTPS and a `wss://` overlay socket. If it fails, WebSockets are not reaching the app.

## Steps
1. Create a Linux sandbox; set auto-stop to 0 if your plan allows it. Upload/clone this folder.
2. `cp .env.example .env`; set `MALIKCHAT_ADMIN_PASSWORD`, `MALIKCHAT_API_TOKEN`, `MALIKCHAT_PUBLIC_URL` (the preview URL for port 8080). Keep the real values out of git.
3. `pip install -r requirements-optional.txt` if you use YouTube/TikTok.
4. Start detached: `nohup ./deployment/supervise.sh >> data/app.log 2>&1 &` (restarts on crash).
5. Expose port 8080 (preview URL). Open it, sign in, connect platforms.

## After a sandbox restart
Run step 4 again (or have whatever starts the sandbox run it). The database restores your overlays, credentials, session secret and every platform that was connected, and reconnects them automatically.
While the sandbox is stopped, **no chat is collected**: messages sent then are lost, since the app cannot fetch history.

## Operations
- Restart: `pkill -f run.py` (supervise.sh relaunches it) or stop supervise.sh and start again. Shutdown on SIGTERM is graceful.
- Logs: `data/app.log`; platform errors also in the dashboard and `GET /api/events`. Secrets are never logged.
- Health: `GET /health` (200 = database reachable).
- Backup: copy `data/malikchat.db` while stopped (it contains credentials: treat it as secret).
- Troubleshooting: *Overlay blank* -> check the URL id and `?key=`; *"Waiting for collector"* -> expected for SOOP/Nimo/Instagram until something posts data;
  *Kick error about chatroom id* -> paste it manually; *YouTube "pytchat is not installed"* -> install optional requirements; *dashboard login loops* -> open the HTTPS URL (the cookie is Secure behind HTTPS).
