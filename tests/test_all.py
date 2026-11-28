import asyncio, hashlib, hmac, json, os, tempfile, time, unittest
from helpers import *
from malikchat.pipeline import Pipeline
from malikchat import settings as S
from malikchat.adapters.twitch import TwitchAdapter
from malikchat.adapters.kick import KickAdapter, parse_kick
from malikchat.models import PLATFORMS

class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_dedupe_order_and_rate(self):
        p = Pipeline(per_platform_rate=5); got = []; p.subscribers.add(got.append); t = asyncio.ensure_future(p.run())
        for i in range(3): p.submit({"platform": "twitch", "username": "a", "text": f"m{i}", "platform_msg_id": f"id{i}"})
        self.assertIsNone(p.submit({"platform": "twitch", "username": "a", "text": "m0", "platform_msg_id": "id0"}))      # duplicate
        for i in range(30): p.submit({"platform": "kick", "username": "b", "text": f"k{i}", "platform_msg_id": f"k{i}"})   # rate limit
        await asyncio.sleep(0.1); t.cancel()
        self.assertEqual([m.seq for m in got], list(range(1, len(got) + 1)))
        self.assertEqual([m.text for m in got[:3]], ["m0", "m1", "m2"])
        self.assertEqual(p.dropped["duplicate"], 1); self.assertGreater(p.dropped["rate_limited"], 0)
        self.assertEqual(p.counts["twitch"], 3)
    async def test_rejects_invalid(self):
        p = Pipeline()
        self.assertIsNone(p.submit({"platform": "nope", "username": "a", "text": "x"}))
        self.assertIsNone(p.submit({"platform": "twitch", "username": "", "text": "x"}))
    async def test_simulated_not_counted_as_real(self):
        p = Pipeline(); t = asyncio.ensure_future(p.run())
        p.submit({"platform": "twitch", "username": "a", "text": "x", "simulated": True}); await asyncio.sleep(0.05); t.cancel()
        self.assertEqual(sum(p.counts.values()), 0)

class SettingsTests(unittest.TestCase):
    def test_sanitize(self):
        s = S.sanitize({"font_size": 99999, "username_color": "red", "bogus": 1, "platforms": ["twitch", "x"], "custom_css": "@import url(//e.com/x.css);</style><script>"})
        self.assertEqual(s["font_size"], 120); self.assertEqual(s["username_color"], "#ffffff"); self.assertNotIn("bogus", s)
        self.assertEqual(s["platforms"], ["twitch"]); self.assertNotIn("@import", s["custom_css"]); self.assertNotIn("</style", s["custom_css"])
    def test_every_platform_has_icon_file(self):
        for p in PLATFORMS: self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(__file__), "..", "assets", "platform-icons", p + ".svg")), p)

class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self): self.app, self.port = await make_app()
    async def asyncTearDown(self): await self.app.stop()

    async def test_health_public_and_api_protected(self):
        st, _, js, _ = await http(self.port, "GET", "/health"); self.assertEqual((st, js["ok"]), (200, True))
        self.assertEqual((await http(self.port, "GET", "/api/overlays"))[0], 401)
        self.assertEqual((await http(self.port, "GET", "/api/overlays", headers={"Authorization": "Bearer wrong"}))[0], 401)
        st, _, js, _ = await http(self.port, "GET", "/api/overlays", headers=AUTH); self.assertEqual(st, 200)
        ids = {o["id"] for o in js}; self.assertTrue({"main", "horizontal", "vertical", *PLATFORMS} <= ids)

    async def test_login_cookie_and_lockout(self):
        self.assertEqual((await http(self.port, "POST", "/api/login", {"password": "bad"}))[0], 401)
        st, h, _, _ = await http(self.port, "POST", "/api/login", {"password": "pw"}); self.assertEqual(st, 200)
        cookie = h["set-cookie"].split(";")[0]; self.assertIn("HttpOnly", h["set-cookie"])
        self.assertEqual((await http(self.port, "GET", "/api/status", headers={"Cookie": cookie}))[0], 200)
        # cross-origin write with the cookie is refused (CSRF)
        st = (await http(self.port, "POST", "/api/test-message", {"platform": "twitch"}, headers={"Cookie": cookie, "Origin": "https://evil.example"}))[0]; self.assertEqual(st, 403)
        for _ in range(6): st = (await http(self.port, "POST", "/api/login", {"password": "bad2"}))[0]
        self.assertEqual(st, 429)

    async def test_overlay_websocket_filtering_and_test_label(self):
        yt = await ws_open(self.port, "/ws/overlay/youtube"); tw = await ws_open(self.port, "/ws/overlay/twitch"); main = await ws_open(self.port, "/ws/overlay/main")
        for w in (yt, tw, main): await ws_next(w, "hello")
        await http(self.port, "POST", "/api/test-message", {"platform": "twitch", "text": "hello"}, AUTH)
        m = (await ws_next(main))["message"]; self.assertEqual((m["platform"], m["simulated"], m["text"]), ("twitch", True, "hello"))
        self.assertEqual((await ws_next(tw))["message"]["platform"], "twitch")
        with self.assertRaises(asyncio.TimeoutError): await ws_next(yt, timeout=0.4)       # youtube overlay must not receive twitch
        self.assertEqual(sum(self.app.pipeline.counts.values()), 0)                       # tests are never counted as real chat
        for w in (yt, tw, main): await w.close()

    async def test_per_overlay_settings_and_live_push(self):
        main = await ws_open(self.port, "/ws/overlay/main"); await ws_next(main, "hello")
        await http(self.port, "PUT", "/api/overlays/main", {"settings": {"font_size": 40, "platforms": ["kick"], "icon_mode": "mono"}}, AUTH)
        d = await ws_next(main, "settings"); self.assertEqual((d["settings"]["font_size"], d["settings"]["platforms"]), (40, ["kick"]))
        other = (await http(self.port, "GET", "/api/overlays/vertical", headers=AUTH))[2]; self.assertNotEqual(other["settings"]["font_size"], 40)   # independent
        await http(self.port, "POST", "/api/test-message", {"platform": "twitch"}, AUTH)
        with self.assertRaises(asyncio.TimeoutError): await ws_next(main, timeout=0.4)
        await http(self.port, "POST", "/api/overlays/main/reset", None, AUTH)
        self.assertEqual((await http(self.port, "GET", "/api/overlays/main", headers=AUTH))[2]["settings"]["font_size"], 22)
        await main.close()

    async def test_overlay_crud(self):
        st, _, js, _ = await http(self.port, "POST", "/api/overlays", {"id": "custom1", "name": "Custom"}, AUTH); self.assertEqual(st, 201); self.assertIn("/overlay/custom1", js["overlay_url"])
        self.assertEqual((await http(self.port, "POST", "/api/overlays", {"id": "Bad Id!"}, AUTH))[0], 400)
        self.assertEqual((await http(self.port, "POST", "/api/overlays/custom1/duplicate", {"id": "custom2"}, AUTH))[0], 201)
        self.assertEqual((await http(self.port, "PUT", "/api/overlays/custom2", {"name": "Renamed"}, AUTH))[2]["name"], "Renamed")
        self.assertEqual((await http(self.port, "DELETE", "/api/overlays/custom2", None, AUTH))[0], 200)
        self.assertEqual((await http(self.port, "GET", "/overlay/custom2"))[0], 404)
        self.assertEqual((await http(self.port, "GET", "/overlay/custom1"))[0], 200)

    async def test_overlay_page_is_transparent_and_has_no_inline_script(self):
        _, h, _, body = await http(self.port, "GET", "/overlay/main"); html = body.decode()
        self.assertNotIn("<script>", html.replace('<script src="/static/overlay.js"></script>', ""))
        css = (await http(self.port, "GET", "/static/overlay.css"))[3].decode()
        self.assertIn("background:transparent", css); self.assertNotIn("border:", css.replace("border-left", "").replace("border-radius", ""))
        self.assertIn("default-src 'self'", h["content-security-policy"])
    async def test_icons_served_and_path_traversal_blocked(self):
        for p in PLATFORMS:
            st, h, _, body = await http(self.port, "GET", f"/assets/platform-icons/{p}.svg"); self.assertEqual((st, h["content-type"]), (200, "image/svg+xml")); self.assertIn(b"<svg", body)
        self.assertEqual((await http(self.port, "GET", "/assets/../malikchat/app.py"))[0], 404)
        self.assertEqual((await http(self.port, "GET", "/assets/%2e%2e/malikchat/app.py"))[0], 404)
    async def test_body_limit_and_bad_json(self):
        st = (await http(self.port, "POST", "/api/test-message", headers={**AUTH, "Content-Length": "999999999"}, raw_body=b"x"))[0]
        self.assertIn(st, (413,)) if st else None
        self.assertEqual((await http(self.port, "POST", "/api/test-message", headers=AUTH, raw_body=b"{not json"))[0], 400)

    async def test_overlay_key_enforced(self):
        await self.app.stop()
        self.app, self.port = await make_app(overlay_key="k3y")
        self.assertEqual((await http(self.port, "GET", "/overlay/main"))[0], 403); self.assertEqual((await http(self.port, "GET", "/overlay/main?key=k3y"))[0], 200)
        with self.assertRaises(Exception):
            w = await ws_open(self.port, "/ws/overlay/main"); await w.recv()

    async def test_secrets_never_returned_and_deletable(self):
        await http(self.port, "PUT", "/api/platforms/twitch/config", {"config": {"channel": "abc", "username": "bot"}, "secrets": {"oauth": "SUPERSECRET"}}, AUTH)
        st, _, js, raw = await http(self.port, "GET", "/api/platforms/twitch", headers=AUTH)
        self.assertNotIn(b"SUPERSECRET", raw); self.assertEqual(js["secrets_set"], {"oauth": True}); self.assertEqual(js["config"]["channel"], "abc")
        st, _, js, _ = await http(self.port, "DELETE", "/api/platforms/twitch/credentials", None, AUTH); self.assertEqual(js["secrets_set"], {"oauth": False})
        self.assertEqual((await http(self.port, "PUT", "/api/platforms/rumble/config", {"secrets": {"api_url": "https://evil.example/x"}}, AUTH))[0], 400)   # SSRF guard
        self.assertEqual((await http(self.port, "PUT", "/api/platforms/twitch/config", {"config": {"evil": "x"}}, AUTH))[2]["config"].get("evil"), None)       # unknown fields dropped

    async def test_unconfigured_platform_reports_error_not_connected(self):
        for p in ("twitch", "kick", "youtube", "tiktok", "rumble"):
            await http(self.port, "POST", f"/api/platforms/{p}/connect", None, AUTH)
        await asyncio.sleep(0.3)
        for p in ("twitch", "kick", "youtube", "tiktok", "rumble"):
            js = (await http(self.port, "GET", f"/api/platforms/{p}", headers=AUTH))[2]; self.assertEqual(js["state"], "error", p); self.assertTrue(js["error"], p); self.assertEqual(js["messages_total"], 0)

    async def test_external_ingest_flow(self):
        self.assertEqual((await http(self.port, "POST", "/api/ingest/soop", {"username": "u", "text": "hi"}))[0], 401)
        self.assertEqual((await http(self.port, "POST", "/api/ingest/soop", {"username": "u", "text": "hi"}, AUTH))[0], 409)     # not connected -> refused
        await http(self.port, "POST", "/api/platforms/soop/connect", None, AUTH); await asyncio.sleep(0.1)
        self.assertEqual((await http(self.port, "GET", "/api/platforms/soop", headers=AUTH))[2]["state"], "waiting_collector")   # NOT 'connected' without real data
        w = await ws_open(self.port, "/ws/overlay/soop"); await ws_next(w, "hello")
        st, _, js, _ = await http(self.port, "POST", "/api/ingest/soop", {"messages": [{"username": "u", "text": "hi", "platform_msg_id": "1"}, {"username": "u", "text": "hi", "platform_msg_id": "1"}]}, AUTH)
        self.assertEqual(js["accepted"], 2); m = (await ws_next(w))["message"]; self.assertEqual((m["platform"], m["simulated"]), ("soop", False))
        with self.assertRaises(asyncio.TimeoutError): await ws_next(w, timeout=0.4)                                                    # duplicate suppressed
        self.assertEqual((await http(self.port, "GET", "/api/platforms/soop", headers=AUTH))[2]["state"], "connected")
        await w.close()

    async def test_instagram_webhook_signature(self):
        await http(self.port, "PUT", "/api/platforms/instagram/config", {"secrets": {"verify_token": "vt", "app_secret": "sec"}}, AUTH)
        self.assertEqual((await http(self.port, "GET", "/webhooks/instagram?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=abc"))[3], b"abc")
        self.assertEqual((await http(self.port, "GET", "/webhooks/instagram?hub.mode=subscribe&hub.verify_token=no&hub.challenge=abc"))[0], 403)
        await http(self.port, "POST", "/api/platforms/instagram/connect", None, AUTH); await asyncio.sleep(0.1)
        body = json.dumps({"entry": [{"changes": [{"field": "live_comments", "value": {"id": "c1", "text": "hey", "from": {"id": "9", "username": "ig_user"}}}]}]}).encode()
        self.assertEqual((await http(self.port, "POST", "/webhooks/instagram", raw_body=body, headers={"X-Hub-Signature-256": "sha256=bad"}))[0], 403)
        sig = "sha256=" + hmac.new(b"sec", body, hashlib.sha256).hexdigest()
        self.assertEqual((await http(self.port, "POST", "/webhooks/instagram", raw_body=body, headers={"X-Hub-Signature-256": sig}))[0], 200)
        await asyncio.sleep(0.1); self.assertEqual(self.app.pipeline.counts["instagram"], 1)

    async def test_canvas_selection_and_status_api(self):
        st, _, js, _ = await http(self.port, "PUT", "/api/canvases/vertical-canvas", {"overlay": "vertical"}, AUTH); self.assertEqual(js["overlay"], "vertical")
        self.assertEqual((await http(self.port, "GET", "/api/canvases", headers=AUTH))[2], {"vertical-canvas": "vertical"})
        st, _, js, _ = await http(self.port, "GET", "/api/status", headers=AUTH); self.assertEqual(len(js["platforms"]), 8)
        w = await ws_open(self.port, "/ws/overlay/main"); await ws_next(w, "hello")
        r = (await http(self.port, "POST", "/api/overlays/main/reload", None, AUTH))[2]; self.assertEqual(r["clients"], 1); await ws_next(w, "reload")
        await http(self.port, "POST", "/api/overlays/main/visibility", {"visible": False}, AUTH); self.assertFalse((await ws_next(w, "settings"))["settings"]["visible"]); await w.close()

class PersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_settings_credentials_and_autostart_survive_restart(self):
        d = tempfile.mkdtemp(); app, port = await make_app(d)
        await http(port, "PUT", "/api/overlays/main", {"name": "Mine", "settings": {"font_size": 33}}, AUTH)
        await http(port, "PUT", "/api/platforms/twitch/config", {"config": {"channel": "x"}, "secrets": {"oauth": "tok123"}}, AUTH)
        await http(port, "PUT", "/api/platforms/soop/config", {"config": {"channel": "x"}}, AUTH)
        await http(port, "POST", "/api/platforms/soop/connect", None, AUTH); await app.stop()
        self.assertEqual(oct(os.stat(os.path.join(d, "malikchat.db")).st_mode & 0o777), "0o600")
        app2, port2 = await make_app(d)                                                       # simulated sandbox restart
        o = (await http(port2, "GET", "/api/overlays/main", headers=AUTH))[2]; self.assertEqual((o["name"], o["settings"]["font_size"]), ("Mine", 33))
        self.assertIn("soop", app2.adapters)                                                  # previously-enabled platform resumed automatically
        self.assertNotIn("twitch", app2.adapters)
        self.assertTrue((await http(port2, "GET", "/api/platforms/twitch", headers=AUTH))[2]["secrets_set"]["oauth"])
        # sessions survive too
        _, h, _, _ = await http(port2, "POST", "/api/login", {"password": "pw"}); await app2.stop()
        app3, port3 = await make_app(d); self.assertEqual((await http(port3, "GET", "/api/status", headers={"Cookie": h["set-cookie"].split(";")[0]}))[0], 200); await app3.stop()

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_twitch_adapter_against_fake_irc_incl_reconnect(self):
        conns = []
        async def irc(r, w):
            conns.append(1); seen = b""
            while b"JOIN" not in seen: seen += await r.readline()
            w.write(b":tmi.twitch.tv 366 justinfan #chan :End of /NAMES list\r\n")
            n = len(conns)
            w.write(f"@badges=moderator/1,subscriber/6;color=#1E90FF;display-name=Bob;emotes=25:0-4;id=msg{n};mod=1;subscriber=1;tmi-sent-ts=1700000000000;user-id=7 :bob!bob@bob.tmi.twitch.tv PRIVMSG #chan :Kappa hi\r\n".encode())
            w.write(b"PING :tmi.twitch.tv\r\n"); await w.drain()
            assert (await r.readline()).startswith(b"PONG")
            await asyncio.sleep(0.2); w.close()                                               # server drops the connection -> adapter must reconnect
        srv = await asyncio.start_server(irc, "127.0.0.1", 0); port = srv.sockets[0].getsockname()[1]
        got = []; a = TwitchAdapter(got.append, {"channel": "chan", "host": "127.0.0.1", "port": port, "tls": False}, {}, lambda *x: None); a.start()
        for _ in range(100):
            if len(got) >= 2: break
            await asyncio.sleep(0.1)
        await a.stop(); srv.close()
        self.assertGreaterEqual(len(got), 2, "adapter did not reconnect after the server dropped it")
        m = got[0]; self.assertEqual((m["platform"], m["username"], m["text"], m["is_mod"], m["is_member"], m["color"]), ("twitch", "Bob", "Kappa hi", True, True, "#1E90FF"))
        self.assertEqual(m["emotes"][0]["start"], 0); self.assertEqual({b["name"] for b in m["badges"]}, {"moderator", "subscriber"})
        self.assertNotEqual(got[0]["platform_msg_id"], got[1]["platform_msg_id"])

    async def test_twitch_requires_channel(self):
        a = TwitchAdapter(lambda m: None, {}, {}, lambda *x: None); a.start(); await asyncio.sleep(0.1); self.assertEqual(a.state, "error"); await a.stop()

    async def test_kick_adapter_against_fake_pusher(self):
        from malikchat import wsproto
        async def pusher(r, w):
            hdr = {}
            await r.readline()
            while True:
                l = (await r.readline()).decode().strip()
                if not l: break
                k, v = l.split(":", 1); hdr[k.lower()] = v.strip()
            ws = await wsproto.server_handshake(r, w, hdr)
            sub = json.loads(await ws.recv()); assert sub["data"]["channel"] == "chatrooms.42.v2"
            await ws.send_text(json.dumps({"event": "pusher_internal:subscription_succeeded", "channel": "chatrooms.42.v2", "data": "{}"}))
            await ws.send_text(json.dumps({"event": "pusher:ping", "data": {}})); assert json.loads(await ws.recv())["event"] == "pusher:pong"
            ev = {"id": "abc", "content": "hi [emote:37226:KEKW] there", "sender": {"id": 1, "username": "KickFan", "identity": {"color": "#00FF00", "badges": [{"type": "moderator", "text": "Moderator"}, {"type": "subscriber", "text": "Sub", "count": 3}]}}}
            await ws.send_text(json.dumps({"event": "App\\Events\\ChatMessageEvent", "channel": "chatrooms.42.v2", "data": json.dumps(ev)}))
            await asyncio.sleep(0.5)
        srv = await asyncio.start_server(pusher, "127.0.0.1", 0); port = srv.sockets[0].getsockname()[1]
        got = []; a = KickAdapter(got.append, {"channel": "x", "chatroom_id": "42", "ws_url": f"ws://127.0.0.1:{port}/app/key"}, {}, lambda *x: None); a.start()
        for _ in range(50):
            if got: break
            await asyncio.sleep(0.1)
        self.assertEqual(a.state, "connected"); await a.stop(); srv.close()
        m = got[0]; self.assertEqual((m["username"], m["text"], m["is_mod"], m["is_member"]), ("KickFan", "hi KEKW there", True, True))
        self.assertEqual((m["emotes"][0]["start"], m["emotes"][0]["end"]), (3, 6))

    def test_kick_parse(self): self.assertEqual(parse_kick({"id": 1, "content": "plain", "sender": {"username": "u", "identity": {}}})["text"], "plain")

if __name__ == "__main__": unittest.main(verbosity=2)
