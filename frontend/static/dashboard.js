"use strict";
(function () {
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var COLORS = {twitch: "#9146FF", kick: "#53FC18", youtube: "#FF0000", tiktok: "#FE2C55", rumble: "#85C742", soop: "#0A5CFF", nimo: "#FFC800", instagram: "#D62976"};
  var ORDER = ["soop", "nimo", "kick", "youtube", "tiktok", "rumble", "twitch", "instagram"];
  var LABELS = {working_tested_live: "Working, tested live", implemented_untested_live: "Implemented, not tested live", awaiting_credentials: "Awaiting credentials",
                requires_permissions: "Needs platform permissions", requires_external_adapter: "Needs an external collector", not_supported: "Not supported"};
  var STATES = {disconnected: "Disconnected", connecting: "Connecting…", connected: "Connected", error: "Error", live_ended: "Stream ended, retrying", waiting_collector: "Waiting for collector"};
  var platforms = [], overlays = [], cur = null, draft = null, dirty = false, tab = "platforms", ws = null;

  function h(tag, attrs) {
    var e = document.createElement(tag);
    for (var k in (attrs || {})) { var v = attrs[k]; if (k === "class") e.className = v; else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v); else if (v === true) e.setAttribute(k, ""); else if (v !== false && v != null) e.setAttribute(k, v); }
    for (var i = 2; i < arguments.length; i++) { var c = arguments[i]; if (c == null || c === false) continue; e.appendChild(typeof c === "object" ? c : document.createTextNode(c)); }
    return e;
  }
  function toast(t) { var e = $("#toast"); e.textContent = t; e.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(function () { e.classList.remove("show"); }, 2500); }
  function api(method, path, body) {
    return fetch(path, {method: method, credentials: "same-origin", headers: body ? {"Content-Type": "application/json"} : {}, body: body ? JSON.stringify(body) : undefined}).then(function (r) {
      if (r.status === 401) { showLogin(); throw new Error("Please sign in"); }
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.statusText); return j; });
    });
  }
  function fail(e) { toast(e.message || String(e)); }
  function icon(p, cls) { return h("img", {src: "/assets/platform-icons/" + p + ".svg", alt: "", class: cls || ""}); }

  /* ---------- login ---------- */
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; }
  $("#loginForm").addEventListener("submit", function (ev) {
    ev.preventDefault(); $("#loginErr").textContent = "";
    api("POST", "/api/login", {password: $("#pw").value}).then(function () { $("#pw").value = ""; boot(); }).catch(function (e) { $("#loginErr").textContent = e.message; });
  });
  $("#logout").addEventListener("click", function () { api("POST", "/api/logout", {}).finally(function () { location.reload(); }); });

  /* ---------- tabs ---------- */
  function setTab(t) {
    tab = t;
    document.querySelectorAll("#tabs button[data-tab]").forEach(function (b) { b.classList.toggle("on", b.dataset.tab === t); });
    ["platforms", "overlays", "live", "api"].forEach(function (n) { $("#t-" + n).hidden = n !== t; });
    if (t === "platforms") renderPlatforms(); if (t === "overlays") renderOverlays(); if (t === "api") renderApi();
  }
  document.querySelectorAll("#tabs button[data-tab]").forEach(function (b) { b.addEventListener("click", function () { setTab(b.dataset.tab); }); });

  /* ---------- source bus ---------- */
  function renderBus() {
    var bus = $("#bus"); bus.textContent = "";
    ORDER.forEach(function (p) {
      var s = platforms.find(function (x) { return x.platform === p; }); if (!s) return;
      var sub = s.state === "connected" ? s.messages_last_minute + "/min · " + s.messages_total + " total" : (STATES[s.state] || s.state);
      var b = h("button", {class: "ch s-" + s.state, role: "listitem", style: "--c:" + COLORS[p], title: s.error || "", onclick: function () { setTab("platforms"); var c = $("#card-" + p); if (c) c.scrollIntoView({block: "center"}); }},
        icon(p), h("b", {}, h("span", {class: "lamp"}), s.name), h("small", {}, sub));
      bus.appendChild(b);
    });
  }

  /* ---------- platforms ---------- */
  function renderPlatforms() {
    var root = $("#t-platforms"); root.textContent = "";
    var cards = h("div", {class: "cards"}); root.appendChild(cards);
    ORDER.forEach(function (p) {
      var s = platforms.find(function (x) { return x.platform === p; }); if (!s) return;
      var inputs = {};
      var fields = s.fields.map(function (f) {
        var inp = h("input", {type: f.secret ? "password" : "text", autocomplete: "off", placeholder: f.secret ? (s.secrets_set[f.key] ? "•••••• saved (type to replace)" : (f.placeholder || "")) : (f.placeholder || ""), value: f.secret ? "" : (s.config[f.key] || "")});
        inputs[f.key] = {el: inp, secret: !!f.secret};
        return h("label", {class: "f"}, f.label, inp);
      });
      function save() {
        var cfg = {}, sec = {}; for (var k in inputs) (inputs[k].secret ? sec : cfg)[k] = inputs[k].el.value;
        return api("PUT", "/api/platforms/" + p + "/config", {config: cfg, secrets: sec}).then(function () { toast(s.name + " settings saved"); return refresh(); });
      }
      var card = h("div", {class: "card", id: "card-" + p, style: "--c:" + COLORS[p]},
        h("h3", {}, icon(p), s.name, h("span", {class: "chip " + (s.status_label === "working_tested_live" ? "ok" : "warn")}, LABELS[s.status_label] || s.status_label)),
        h("div", {class: "row", "data-status": p}, h("span", {class: "lamp s-" + s.state, style: "margin:0"}), h("span", {"data-f": "state"}), h("span", {class: "muted", "data-f": "counts"})),
        h("div", {class: "err", "data-f": "error"}),
        h("details", {}, h("summary", {}, "Limitations and requirements"), h("p", {}, s.notes)),
        fields.length ? h("div", {class: "grid2"}, fields) : null,
        h("div", {class: "row"},
          h("button", {onclick: function () { save().catch(fail); }}, "Save settings"),
          h("button", {class: "primary", onclick: function () { save().then(function () { return api("POST", "/api/platforms/" + p + "/connect", {}); }).then(refresh).catch(fail); }}, "Connect"),
          h("button", {onclick: function () { api("POST", "/api/platforms/" + p + "/disconnect", {}).then(refresh).catch(fail); }}, "Disconnect"),
          Object.keys(s.secrets_set).some(function (k) { return s.secrets_set[k]; }) ? h("button", {class: "danger", onclick: function () { if (confirm("Delete saved credentials for " + s.name + "?")) api("DELETE", "/api/platforms/" + p + "/credentials").then(refresh).catch(fail); }}, "Delete credentials") : null,
          h("button", {onclick: function () { api("POST", "/api/test-message", {platform: p, text: "Simulated " + s.name + " message"}).then(function () { toast("Simulated test message sent (labelled TEST)"); }).catch(fail); }}, "Send test message")));
      cards.appendChild(card);
    });
    updateStatusParts();
  }
  function updateStatusParts() {
    platforms.forEach(function (s) {
      var c = $("#card-" + s.platform); if (!c) return;
      var st = STATES[s.state] || s.state; if (s.state === "connected" && !s.received) st = "Connected, no messages yet";
      $('[data-f="state"]', c).textContent = st; $('[data-f="counts"]', c).textContent = s.messages_total + " real messages · " + s.messages_last_minute + "/min";
      $('[data-f="error"]', c).textContent = s.error || ""; $(".lamp", c).className = "lamp s-" + s.state;
    });
  }
  function refresh() { return api("GET", "/api/platforms").then(function (p) { platforms = p; renderBus(); if (tab === "platforms") renderPlatforms(); }); }

  /* ---------- overlays ---------- */
  var G = [
    ["Typography", [["font_family", "Font family", "text"], ["font_size", "Base font size", "num", 8, 120], ["font_weight", "Message weight", "num", 100, 900], ["username_size", "Username size", "num", 8, 120], ["message_size", "Message size", "num", 8, 120], ["username_weight", "Username weight", "num", 100, 900], ["line_height", "Line spacing", "num", 0.8, 3, 0.05], ["text_align", "Text alignment", "sel", ["left", "center", "right"]]]],
    ["Colors", [["username_color", "Username color", "color"], ["message_color", "Message color", "color"], ["use_user_colors", "Use each viewer's own color when the platform gives one", "bool"], ["use_platform_colors", "Use platform username colors (set below)", "bool"], ["outline_color", "Text outline color", "color"], ["outline_width", "Text outline width", "num", 0, 12], ["shadow", "Text shadow (CSS)", "text"]]],
    ["Messages", [["max_messages", "Maximum visible messages", "num", 1, 50], ["message_spacing", "Message spacing (px)", "num", 0, 100], ["lifetime", "Message lifetime (s, 0 = stay)", "num", 0, 3600], ["anim_in", "Entrance animation", "sel", ["none", "slide", "fade", "pop", "zoom"]], ["anim_out", "Exit animation", "sel", ["none", "fade", "slide"]], ["anim_speed", "Animation speed (ms)", "num", 0, 3000],
      ["show_avatar", "Profile pictures", "bool"], ["show_badges", "Badges (mod / member / verified)", "bool"], ["show_platform_name", "Platform name", "bool"], ["show_icon", "Platform icon", "bool"], ["show_timestamp", "Timestamp", "bool"], ["show_test_label", "Label test messages with TEST", "bool"], ["hide_commands", "Hide messages starting with ! or /", "bool"]]],
    ["Platform icons", [["icon_size", "Icon size (px)", "num", 8, 128], ["icon_spacing", "Icon spacing (px)", "num", 0, 64], ["icon_mode", "Icon style", "sel", ["color", "mono"]], ["icon_mono_color", "Monochrome icon color", "color"], ["icon_position", "Icon position", "sel", ["before", "after"]]]],
    ["Layout", [["layout", "Layout", "sel", ["vertical", "horizontal"]], ["max_width", "Maximum width (px)", "num", 100, 4000], ["max_height", "Maximum height (px)", "num", 50, 4000], ["align", "Message alignment", "sel", ["left", "center", "right"]], ["position", "Position", "sel", ["top-left", "top-right", "bottom-left", "bottom-right", "top-center", "bottom-center", "center"]], ["margin", "Margin (px)", "num", 0, 400]]],
    ["Advanced", [["custom_css", "Custom CSS (no @import; applies to .msg .nm .tx .ico .av)", "area"]]]
  ];
  function curOverlay() { return overlays.find(function (o) { return o.id === cur; }); }
  function loadOverlays() { return api("GET", "/api/overlays").then(function (o) { overlays = o; if (!cur || !curOverlay()) cur = overlays.length ? overlays[0].id : null; }); }

  function renderOverlays() {
    var root = $("#t-overlays"); root.textContent = "";
    var list = h("div", {class: "list"});
    overlays.forEach(function (o) { list.appendChild(h("button", {class: o.id === cur ? "on" : "", onclick: function () { if (dirty && !confirm("Discard unsaved changes?")) return; cur = o.id; renderOverlays(); }}, o.name, h("br"), h("small", {class: "muted"}, "/overlay/" + o.id))); });
    list.appendChild(h("button", {onclick: function () {
      var id = prompt("New overlay id (a-z, 0-9, -):"); if (!id) return; var name = prompt("Display name:", id) || id;
      api("POST", "/api/overlays", {id: id, name: name}).then(function () { cur = id.toLowerCase(); return loadOverlays(); }).then(renderOverlays).catch(fail);
    }}, "+ New overlay"));
    var o = curOverlay(); var right = h("div", {class: "panel"});
    root.appendChild(h("div", {class: "split"}, list, right));
    if (!o) { right.appendChild(h("p", {}, "No overlays yet.")); return; }
    draft = JSON.parse(JSON.stringify(o.settings)); dirty = false;
    var frame = h("iframe", {title: "Overlay preview", src: "/overlay/" + o.id + "?preview=1" + (new URL(o.overlay_url).search.indexOf("key=") >= 0 ? "&key=" + new URL(o.overlay_url).searchParams.get("key") : "")});
    frame.addEventListener("load", pushPreview);
    var saveBtn = h("button", {class: "primary", onclick: save}, "Save changes");
    right.appendChild(h("div", {class: "row"}, h("strong", {}, o.name),
      h("button", {onclick: function () { var n = prompt("Rename overlay:", o.name); if (n) api("PUT", "/api/overlays/" + o.id, {name: n}).then(loadOverlays).then(renderOverlays).catch(fail); }}, "Rename"),
      h("button", {onclick: function () { var id = prompt("Id for the copy:", o.id + "-copy"); if (id) api("POST", "/api/overlays/" + o.id + "/duplicate", {id: id}).then(function () { cur = id.toLowerCase(); return loadOverlays(); }).then(renderOverlays).catch(fail); }}, "Duplicate"),
      h("button", {class: "danger", onclick: function () { if (confirm("Delete overlay " + o.id + "?")) api("DELETE", "/api/overlays/" + o.id).then(function () { cur = null; return loadOverlays(); }).then(renderOverlays).catch(fail); }}, "Delete")));
    right.appendChild(urlRow("Overlay URL (browser source / external renderer)", o.overlay_url));
    right.appendChild(h("div", {class: "row"},
      h("button", {onclick: function () { api("POST", "/api/overlays/" + o.id + "/reload", {}).then(function (r) { toast("Reload sent to " + r.clients + " client(s)"); }).catch(fail); }}, "Reload live clients"),
      h("button", {onclick: function () { api("POST", "/api/overlays/" + o.id + "/clear", {}).catch(fail); }}, "Clear live clients"),
      h("button", {onclick: function () { api("POST", "/api/overlays/" + o.id + "/visibility", {visible: !o.settings.visible}).then(loadOverlays).then(renderOverlays).catch(fail); }}, o.settings.visible ? "Hide overlay" : "Show overlay"),
      h("button", {onclick: function () { if (confirm("Reset to defaults?")) api("POST", "/api/overlays/" + o.id + "/reset", {}).then(loadOverlays).then(renderOverlays).catch(fail); }}, "Reset to default")));
    right.appendChild(h("div", {}, h("div", {class: "row", style: "margin-bottom:6px"}, h("strong", {}, "Live preview"), h("span", {class: "muted"}, "(checkerboard = transparent)"),
      h("button", {onclick: function () { sendPreview("twitch"); }}, "Preview message"),
      h("button", {onclick: function () { ORDER.forEach(function (p, i) { setTimeout(function () { sendPreview(p); }, i * 180); }); }}, "Preview all 8 platforms"),
      h("button", {onclick: function () { frame.contentWindow.postMessage({type: "clear"}, location.origin); }}, "Clear preview"),
      h("button", {onclick: function () { api("POST", "/api/test-message", {platform: "twitch", overlay: o.id, text: "Test to live overlay"}).then(function () { toast("Test message sent to this overlay's live clients"); }).catch(fail); }}, "Send test to live overlay")),
      h("div", {class: "preview"}, frame)));
    right.appendChild(h("div", {class: "row"}, saveBtn, h("span", {class: "muted", id: "dirty"}, "")));
    right.appendChild(platformTable());
    G.forEach(function (g) { right.appendChild(h("div", {class: "group"}, h("h4", {}, g[0]), h("div", {class: "fields"}, g[1].map(control)))); });
    right.appendChild(h("div", {class: "row"}, saveBtn.cloneNode(true)));
    right.lastChild.firstChild.addEventListener("click", save);
    function save() { api("PUT", "/api/overlays/" + o.id, {settings: draft}).then(function (r) { Object.assign(o, r); dirty = false; $("#dirty").textContent = ""; toast("Saved; live overlays updated"); }).catch(fail); }
  }
  var SAMPLE = {twitch: ["Bob", "Hello from Twitch!", {is_mod: true, color: "#1E90FF"}], kick: ["KickFan", "Kick chat is live", {}], youtube: ["Alex", "YouTube checking in", {is_member: true}], tiktok: ["tt_user", "TikTok hearts!", {}],
    rumble: ["RumbleRider", "Rumble here", {}], soop: ["SOOPer", "SOOP viewer", {}], nimo: ["NimoFan", "Nimo TV hello", {}], instagram: ["ig_user", "Instagram live comment", {is_verified: true}]};
  function sendPreview(p) {
    var f = $(".preview iframe"); if (!f || !f.contentWindow) return; var s = SAMPLE[p] || SAMPLE.twitch;
    f.contentWindow.postMessage({type: "preview-message", message: Object.assign({platform: p, username: s[0], text: s[1], simulated: true, timestamp: Date.now() / 1000, badges: [], emotes: []}, s[2])}, location.origin);
  }
  function pushPreview() { var f = $(".preview iframe"); if (f && f.contentWindow && draft) f.contentWindow.postMessage({type: "preview-settings", settings: draft}, location.origin); }
  function changed() { dirty = true; var d = $("#dirty"); if (d) d.textContent = "Unsaved changes"; pushPreview(); }
  function control(f) {
    var k = f[0], label = f[1], type = f[2], el;
    if (type === "bool") { el = h("input", {type: "checkbox"}); el.checked = !!draft[k]; el.addEventListener("change", function () { draft[k] = el.checked; changed(); }); return h("label", {class: "f chk"}, el, label); }
    if (type === "num") { el = h("input", {type: "number", min: f[3], max: f[4], step: f[5] || 1}); el.value = draft[k]; el.addEventListener("input", function () { if (el.value !== "") { draft[k] = parseFloat(el.value); changed(); } }); }
    else if (type === "sel") { el = h("select", {}, f[3].map(function (o) { return h("option", {value: o}, o); })); el.value = draft[k]; el.addEventListener("change", function () { draft[k] = el.value; changed(); }); }
    else if (type === "color") { el = h("input", {type: "color"}); el.value = draft[k]; el.addEventListener("input", function () { draft[k] = el.value; changed(); }); }
    else if (type === "area") { el = h("textarea", {spellcheck: "false"}); el.value = draft[k]; el.addEventListener("input", function () { draft[k] = el.value; changed(); }); }
    else { el = h("input", {type: "text"}); el.value = draft[k]; el.addEventListener("input", function () { draft[k] = el.value; changed(); }); }
    var wrap = h("label", {class: "f", style: type === "area" ? "grid-column:1/-1" : ""}, label, el); return wrap;
  }
  function platformTable() {
    var t = h("table", {}, h("thead", {}, h("tr", {}, ["Platform", "Show", "Icon", "Platform name", "Username color", "Name placement"].map(function (x) { return h("th", {}, x); }))));
    var tb = h("tbody"); t.appendChild(tb);
    ORDER.forEach(function (p) {
      draft.platform_overrides[p] = draft.platform_overrides[p] || {};
      var ov = draft.platform_overrides[p];
      var show = h("input", {type: "checkbox"}); show.checked = draft.platforms.indexOf(p) >= 0;
      show.addEventListener("change", function () { draft.platforms = draft.platforms.filter(function (x) { return x !== p; }); if (show.checked) draft.platforms.push(p); changed(); });
      var ic = h("input", {type: "checkbox"}); ic.checked = ov.icon_visible !== false; ic.addEventListener("change", function () { ov.icon_visible = ic.checked; changed(); });
      var nm = h("select", {}, [["", "default"], ["show", "show"], ["hide", "hide"]].map(function (o) { return h("option", {value: o[0]}, o[1]); }));
      nm.value = ov.show_platform_name === true ? "show" : ov.show_platform_name === false ? "hide" : ""; nm.addEventListener("change", function () { if (nm.value === "") delete ov.show_platform_name; else ov.show_platform_name = nm.value === "show"; changed(); });
      var col = h("input", {type: "color", value: ov.username_color || (draft.platform_colors[p] || draft.username_color)});
      var clr = h("button", {title: "Clear override", onclick: function () { delete ov.username_color; delete draft.platform_colors[p]; col.value = draft.username_color; changed(); }}, "×");
      col.addEventListener("input", function () { ov.username_color = col.value; draft.platform_colors[p] = col.value; changed(); });
      var pl = h("select", {}, [["", "default"], ["horizontal", "inline"], ["vertical", "name above text"]].map(function (o) { return h("option", {value: o[0]}, o[1]); }));
      pl.value = ov.layout || ""; pl.addEventListener("change", function () { if (pl.value === "") delete ov.layout; else ov.layout = pl.value; changed(); });
      tb.appendChild(h("tr", {}, h("td", {}, icon(p), p), h("td", {}, show), h("td", {}, ic), h("td", {}, nm), h("td", {}, h("div", {class: "row"}, col, clr)), h("td", {}, pl)));
    });
    return h("div", {class: "group"}, h("h4", {}, "Platform filters and per-platform settings"), t);
  }
  function urlRow(label, url) {
    var inp = h("input", {type: "text", readonly: true, value: url});
    return h("label", {class: "f"}, label, h("div", {class: "url"}, inp, h("button", {onclick: function () { navigator.clipboard.writeText(url).then(function () { toast("Copied"); }, function () { inp.select(); }); }}, "Copy"), h("button", {onclick: function () { window.open(url, "_blank", "noopener"); }}, "Open")));
  }

  /* ---------- live feed ---------- */
  function feedAdd(m) {
    var f = $("#feed"); var atEnd = f.scrollTop + f.clientHeight >= f.scrollHeight - 30;
    f.appendChild(h("div", {class: "fm"}, icon(m.platform), m.simulated ? h("span", {class: "tag"}, "TEST") : null, h("b", {style: /^#[0-9a-f]{6}$/i.test(m.color || "") ? "color:" + m.color : ""}, m.username), h("span", {}, m.text)));
    while (f.children.length > 300) f.removeChild(f.firstChild); if (atEnd) f.scrollTop = f.scrollHeight;
  }
  $("#liveClear").addEventListener("click", function () { $("#feed").textContent = ""; });
  function connectWs() {
    ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/admin"); var retry = 1000;
    ws.onmessage = function (ev) {
      var d = JSON.parse(ev.data);
      if (d.type === "hello") (d.history || []).forEach(feedAdd); else if (d.type === "message") feedAdd(d.message);
      else if (d.type === "status") { platforms = d.platforms; renderBus(); updateStatusParts(); }
    };
    ws.onclose = function () { setTimeout(function () { if (!$("#app").hidden) connectWs(); }, retry); retry = Math.min(retry * 2, 15000); };
  }

  /* ---------- streaming server API ---------- */
  function renderApi() {
    var base = location.origin, root = $("#t-api"); root.textContent = "";
    var eps = [["GET /health", "Public health check (HTTP 200 = database reachable)."], ["GET /api/overlays", "List overlays with their overlay_url and ws_url."], ["GET /api/overlays/{id}", "One overlay, including settings."],
      ["PUT /api/overlays/{id}", "Change name and/or settings: {\"settings\": {...}}. Pushed to live overlays instantly."], ["POST /api/overlays/{id}/reload", "Reload every browser showing the overlay."],
      ["POST /api/overlays/{id}/visibility", "{\"visible\": true|false}: show or hide."], ["POST /api/overlays/{id}/clear", "Clear messages currently on screen."],
      ["PUT /api/canvases/{canvas}", "{\"overlay\": \"vertical\"}: record which overlay a canvas uses (stored for your streaming server to read)."], ["GET /api/canvases", "Canvas to overlay selections."],
      ["GET /api/status", "Full status: platforms, overlay clients, queue depth, dropped counts."], ["GET /api/platforms", "Per-platform state, errors, counts."], ["GET /api/activity", "Messages per minute and totals per platform."],
      ["POST /api/test-message", "Simulated message (labelled TEST, never counted as real chat)."], ["POST /api/ingest/{platform}", "Authorised external collectors push real messages (SOOP, Nimo, Instagram)."]];
    root.appendChild(h("div", {class: "panel"}, h("h3", {style: "margin:0"}, "Streaming server integration"),
      h("p", {}, "Authenticate with the API token: ", h("code", {}, "Authorization: Bearer <MALIKCHAT_API_TOKEN>"), ". The token is in the sandbox environment (or data/api_token.txt if it was generated); it is never shown in this dashboard."),
      h("p", {}, "Point your renderer at an overlay URL and it receives live chat over its own WebSocket. No OBS needed."),
      h("pre", {}, "curl -H \"Authorization: Bearer $TOKEN\" " + base + "/api/overlays\ncurl -X POST -H \"Authorization: Bearer $TOKEN\" -H \"Content-Type: application/json\" -d '{\"visible\":false}' " + base + "/api/overlays/vertical/visibility"),
      h("table", {}, h("tbody", {}, eps.map(function (e) { return h("tr", {}, h("td", {}, h("code", {}, e[0])), h("td", {}, e[1])); })))));
  }

  /* ---------- boot ---------- */
  function boot() {
    api("GET", "/api/me").then(function (m) {
      if (!m.authenticated) return showLogin();
      $("#login").hidden = true; $("#app").hidden = false;
      return Promise.all([refresh(), loadOverlays()]).then(function () { setTab(tab); connectWs(); setInterval(function () { api("GET", "/health").then(function (j) { $("#uptime").textContent = "up " + Math.floor(j.uptime_s / 60) + " min · v" + j.version; }).catch(function () {}); }, 15000); });
    }).catch(function () { showLogin(); });
  }
  window.addEventListener("beforeunload", function (e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  boot();
})();
