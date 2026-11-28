"use strict";
(function () {
  var id = location.pathname.split("/").filter(Boolean).pop();
  var q = new URLSearchParams(location.search), key = q.get("key") || "", preview = q.get("preview") === "1";
  var stage = document.getElementById("stage"), custom = document.getElementById("custom");
  var S = null, ws = null, retry = 1000, pingT = null, shown = [];
  var NAMES = {soop: "SOOP", nimo: "Nimo TV", kick: "Kick", youtube: "YouTube", tiktok: "TikTok", rumble: "Rumble", twitch: "Twitch", instagram: "Instagram"};

  function px(n) { return n + "px"; }
  function apply(s) {
    S = s; var st = stage.style, m = px(s.margin), p = s.position.split("-");
    st.cssText = "";
    var v = p[0] === "center" ? "center" : p[0], h = p[1] || "center";
    if (v === "top") st.top = m; else if (v === "bottom") st.bottom = m; else { st.top = "50%"; st.transform = "translateY(-50%)"; }
    if (h === "left") st.left = m; else if (h === "right") st.right = m; else { st.left = "50%"; st.transform = (st.transform ? st.transform + " " : "") + "translateX(-50%)"; }
    st.width = px(s.max_width); st.maxWidth = "calc(100vw - " + (s.margin * 2) + "px)"; st.maxHeight = px(s.max_height);
    st.fontFamily = s.font_family; st.lineHeight = s.line_height; st.textAlign = s.text_align;
    st.flexDirection = s.layout === "horizontal" ? "row" : "column"; st.flexWrap = s.layout === "horizontal" ? "wrap" : "nowrap";
    st.justifyContent = v === "top" ? "flex-start" : "flex-end"; if (v === "center") st.justifyContent = "center";
    st.alignItems = s.layout === "horizontal" ? "flex-end" : (s.align === "right" ? "flex-end" : s.align === "center" ? "center" : "flex-start");
    if (s.layout === "horizontal") st.alignContent = v === "top" ? "flex-start" : "flex-end";
    st.gap = px(s.message_spacing); st.display = s.visible ? "flex" : "none";
    var vars = {"--anim": s.anim_speed + "ms", "--uw": s.username_weight, "--us": px(s.username_size), "--ms": px(s.message_size), "--fw": s.font_weight,
                "--lh": s.line_height, "--is": px(s.icon_size), "--mono": s.icon_mono_color};
    for (var k in vars) st.setProperty(k, vars[k]);
    st.color = s.message_color;
    var o = s.outline_width, oc = s.outline_color, sh = [];
    if (o > 0) for (var a = 0; a < 8; a++) sh.push((Math.round(Math.cos(a * Math.PI / 4) * o * 100) / 100) + "px " + (Math.round(Math.sin(a * Math.PI / 4) * o * 100) / 100) + "px 0 " + oc);
    if (s.shadow) sh.push(s.shadow);
    st.textShadow = sh.join(",");
    custom.textContent = s.custom_css || "";
    trim();
  }

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function safeUrl(u) { return typeof u === "string" && /^(https:\/\/|\/)/.test(u) ? u : ""; }

  function renderText(m) {                                 // text nodes + emote images; never innerHTML
    var span = el("span", "tx"), t = m.text || "", em = (m.emotes || []).filter(function (e) { return safeUrl(e.url); }).sort(function (a, b) { return a.start - b.start; }), pos = 0;
    var chars = Array.from(t);                              // code-point indexes, as platforms count them
    em.forEach(function (e) {
      if (e.start < pos || e.end >= chars.length) return;
      if (e.start > pos) span.appendChild(document.createTextNode(chars.slice(pos, e.start).join("")));
      var img = el("img", "em"); img.src = e.url; img.alt = chars.slice(e.start, e.end + 1).join(""); img.loading = "eager"; span.appendChild(img); pos = e.end + 1;
    });
    if (pos < chars.length) span.appendChild(document.createTextNode(chars.slice(pos).join("")));
    return span;
  }

  function build(m) {
    var s = S, ov = (s.platform_overrides || {})[m.platform] || {};
    var d = el("div", "msg in-" + s.anim_in + (s.align === "right" ? " right" : "")); d.dataset.platform = m.platform;
    if (ov.layout === "horizontal" || ov.layout === "vertical") { if (ov.layout === "vertical") d.classList.add("above"); }
    if (m.event === "superchat" || m.event === "gift") d.classList.add("sc");
    var iconOn = s.show_icon && ov.icon_visible !== false, icon = null;
    if (iconOn) {
      icon = el("span", "ico" + (s.icon_mode === "mono" ? " mono" : "")); var u = "/assets/platform-icons/" + m.platform + ".svg";
      icon.style.width = icon.style.height = px(s.icon_size); icon.setAttribute("role", "img"); icon.setAttribute("aria-label", NAMES[m.platform] || m.platform);
      if (s.icon_mode === "mono") icon.style.setProperty("--src", "url(" + u + ")"); else icon.style.backgroundImage = "url(" + u + ")";
      if (s.icon_position === "before") icon.style.marginRight = px(s.icon_spacing); else icon.style.marginLeft = px(s.icon_spacing);
    }
    var body = el("div", "body");
    var head = el("span", "hd");
    if (s.show_timestamp) head.appendChild(el("span", "ts", new Date((m.timestamp || Date.now() / 1000) * 1000).toTimeString().slice(0, 5)));
    if (s.show_avatar && safeUrl(m.avatar)) { var av = el("img", "av"); av.src = m.avatar; av.referrerPolicy = "no-referrer"; head.appendChild(av); }
    if (s.show_badges) {
      if (m.is_mod) head.appendChild(el("span", "bdt", "MOD"));
      if (m.is_member) head.appendChild(el("span", "bdt", "MEMBER"));
      if (m.is_verified) head.appendChild(el("span", "bdt", "✓"));
      (m.badges || []).forEach(function (b) { if (safeUrl(b.image)) { var bi = el("img", "bd"); bi.src = b.image; head.appendChild(bi); } });
    }
    var showName = ov.show_platform_name != null ? ov.show_platform_name : s.show_platform_name;
    if (showName) head.appendChild(el("span", "pn", NAMES[m.platform] || m.platform));
    var nm = el("span", "nm", m.username);
    var c = s.username_color;
    if (s.use_platform_colors && (s.platform_colors || {})[m.platform]) c = s.platform_colors[m.platform];
    if (s.use_user_colors && /^#[0-9a-fA-F]{6}$/.test(m.color || "")) c = m.color;
    if (ov.username_color) c = ov.username_color;
    nm.style.color = c;
    if (m.simulated && s.show_test_label) head.appendChild(el("span", "tag", "TEST"));
    if (icon && s.icon_position === "before") head.appendChild(icon);   // icon sits immediately before the username
    head.appendChild(nm);
    if (icon && s.icon_position === "after") head.appendChild(icon);
    body.appendChild(head); body.appendChild(el("span", "sep", d.classList.contains("above") ? "" : ": "));
    if (d.classList.contains("above")) head.style.display = "block";
    body.appendChild(renderText(m));
    d.appendChild(body); return d;
  }

  function remove(node) {
    if (!node.parentNode) return;
    var s = S; shown = shown.filter(function (x) { return x !== node; });
    if (s.anim_out === "none" || !s.anim_speed) return node.remove();
    node.classList.remove("in-" + s.anim_in); node.classList.add("out-" + s.anim_out);
    node.addEventListener("animationend", function () { node.remove(); }, {once: true}); setTimeout(function () { node.remove(); }, s.anim_speed + 100);
  }
  function trim() { if (!S) return; while (shown.length > S.max_messages) remove(shown[0]); }

  function add(m, instant) {
    if (!S || !S.visible || S.platforms.indexOf(m.platform) < 0) return;
    if (S.hide_commands && /^[!\/]/.test(m.text || "")) return;
    var n = build(m); if (instant) n.style.animation = "none";
    stage.appendChild(n); shown.push(n); trim();
    if (S.lifetime > 0) setTimeout(function () { remove(n); }, S.lifetime * 1000);
  }

  function handle(d) {
    if (d.type === "hello") { if (!preview || !S) apply(d.settings); var now = Date.now() / 1000; (d.backlog || []).forEach(function (m) { if (!S.lifetime || now - m.timestamp < S.lifetime) add(m, true); }); }
    else if (d.type === "message") add(d.message, false);
    else if (d.type === "settings") { if (!preview) apply(d.settings); }
    else if (d.type === "reload") location.reload();
    else if (d.type === "clear") { shown.slice().forEach(function (n) { n.remove(); }); shown = []; }
  }

  function connect() {
    var proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(proto + "//" + location.host + "/ws/overlay/" + encodeURIComponent(id) + (key ? "?key=" + encodeURIComponent(key) : ""));
    ws.onopen = function () { retry = 1000; clearInterval(pingT); pingT = setInterval(function () { try { ws.send("ping"); } catch (e) {} }, 25000); };
    ws.onmessage = function (ev) { try { handle(JSON.parse(ev.data)); } catch (e) {} };
    ws.onclose = function () { clearInterval(pingT); setTimeout(connect, retry); retry = Math.min(retry * 2, 15000); };   // OBS / browser source keeps running through restarts
    ws.onerror = function () { try { ws.close(); } catch (e) {} };
  }

  if (preview) window.addEventListener("message", function (ev) {       // dashboard live preview (same origin only)
    if (ev.origin !== location.origin) return;
    if (ev.data && ev.data.type === "preview-settings") apply(ev.data.settings);
    if (ev.data && ev.data.type === "preview-message") add(ev.data.message, false);
    if (ev.data && ev.data.type === "clear") handle({type: "clear"});
  });
  connect();
})();
