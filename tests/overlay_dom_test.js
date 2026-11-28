// Runs frontend/static/overlay.js against a minimal DOM shim and checks what it renders.
const fs = require("fs"), path = require("path"), assert = require("assert");
class Node_ {
  constructor(tag) { this.tag = tag; this.children = []; this.parentNode = null; this.style = {setProperty: (k, v) => (this.style["_" + k] = v)}; this.dataset = {}; this.attrs = {}; this._text = ""; this.listeners = {};
    const self = this; this._cls = new Set(); this.classList = {add: c => self._cls.add(c), remove: c => self._cls.delete(c), contains: c => self._cls.has(c), toggle: c => self._cls.has(c) ? self._cls.delete(c) : self._cls.add(c)}; }
  set className(v) { this._cls = new Set(v.split(/\s+/).filter(Boolean)); this.classList.add = c => this._cls.add(c); this.classList.contains = c => this._cls.has(c); this.classList.remove = c => this._cls.delete(c); }
  get className() { return [...this._cls].join(" "); }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  remove() { if (this.parentNode) { this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; } }
  setAttribute(k, v) { this.attrs[k] = v; } addEventListener(ev, fn) { this.listeners[ev] = fn; }
  set textContent(v) { this._text = String(v); this.children = []; } get textContent() { return this._text + this.children.map(c => c.textContent).join(""); }
}
class Text_ { constructor(t) { this.text = t; this.parentNode = null; } get textContent() { return this.text; } remove() {} }
const stage = new Node_("div"), custom = new Node_("style");
let sock = null;
global.document = {getElementById: id => (id === "stage" ? stage : custom), createElement: t => new Node_(t), createTextNode: t => new Text_(t)};
global.location = {pathname: "/overlay/main", search: "", protocol: "http:", host: "x", origin: "http://x", reload() {}};
global.window = {addEventListener() {}};
global.WebSocket = class { constructor(u) { this.url = u; sock = this; setTimeout(() => this.onopen && this.onopen(), 0); } send() {} close() {} };
global.setInterval = () => 0; global.clearInterval = () => {};
const realST = global.setTimeout; global.setTimeout = (f, ms) => realST(f, Math.min(ms || 0, 5));
eval(fs.readFileSync(path.join(__dirname, "..", "frontend", "static", "overlay.js"), "utf8"));

const PLATFORMS = ["soop", "nimo", "kick", "youtube", "tiktok", "rumble", "twitch", "instagram"];
const base = JSON.parse(require("child_process").execSync(`python3 -c "import sys,json; sys.path.insert(0,'..'); from malikchat.settings import DEFAULTS; print(json.dumps(DEFAULTS))"`, {cwd: __dirname}));
const send = d => sock.onmessage({data: JSON.stringify(d)});
const msg = (p, extra = {}) => ({type: "message", message: Object.assign({platform: p, username: "User_" + p, text: "hi " + p, timestamp: Date.now() / 1000, badges: [], emotes: []}, extra)});
const find = (n, f, out = []) => { if (f(n)) out.push(n); (n.children || []).forEach(c => find(c, f, out)); return out; };
const reset = (s) => { send({type: "clear"}); send({type: "settings", settings: Object.assign({}, base, s)}); };
const msgs = () => stage.children;
const head = m => m.children[0].children[0];            // .body > .hd

send({type: "hello", settings: base, backlog: []});
assert(String(stage.style.display) === "flex", "stage visible");

// 1. every platform -> correct icon file, placed immediately before the username
PLATFORMS.forEach(p => {
  send(msg(p)); const m = msgs()[msgs().length - 1]; const kids = head(m).children;
  const iconIdx = kids.findIndex(k => k.className.includes("ico")), nameIdx = kids.findIndex(k => k.className.includes("nm"));
  assert(iconIdx >= 0, p + ": icon rendered"); assert.strictEqual(iconIdx + 1, nameIdx, p + ": icon is immediately before username");
  assert(kids[iconIdx].style.backgroundImage.includes(`/assets/platform-icons/${p}.svg`), p + ": icon URL maps to platform: " + kids[iconIdx].style.backgroundImage);
  assert.strictEqual(kids[iconIdx].attrs["aria-label"].length > 0, true);
});
console.log("ok  icon-to-platform mapping and placement (8 platforms)");

// 2. icon after username, mono mode, sizing
reset({icon_position: "after", icon_mode: "mono", icon_size: 40, icon_spacing: 12}); send(msg("kick"));
let kids = head(msgs()[0]).children; let ii = kids.findIndex(k => k.className.includes("ico")), ni = kids.findIndex(k => k.className.includes("nm"));
assert(ii === ni + 1, "icon after name"); assert(kids[ii].className.includes("mono")); assert(kids[ii].style["_--src"].includes("kick.svg")); assert.strictEqual(kids[ii].style.width, "40px"); assert.strictEqual(kids[ii].style.height, "40px");
assert.strictEqual(kids[ii].style.marginLeft, "12px"); console.log("ok  icon position after / monochrome / size / spacing");

// 3. global + per-platform icon toggles
reset({show_icon: false}); send(msg("twitch")); assert(!head(msgs()[0]).children.some(k => k.className.includes("ico")), "global off");
reset({platform_overrides: {youtube: {icon_visible: false}}}); send(msg("youtube")); send(msg("twitch"));
assert(!head(msgs()[0]).children.some(k => k.className.includes("ico"))); assert(head(msgs()[1]).children.some(k => k.className.includes("ico")));
console.log("ok  global and per-platform icon visibility");

// 4. platform filtering (client side), disabling one doesn't affect others
reset({platforms: ["twitch", "kick"]}); PLATFORMS.forEach(p => send(msg(p))); assert.deepStrictEqual(msgs().map(m => m.dataset.platform), ["kick", "twitch"]); console.log("ok  platform filter");

// 5. max messages
reset({max_messages: 3, anim_out: "none"}); for (let i = 0; i < 10; i++) send(msg("twitch", {text: "n" + i})); assert.strictEqual(msgs().length, 3); assert(msgs()[2].textContent.includes("n9")); assert(!msgs()[0].textContent.includes("n6")); console.log("ok  max visible messages (newest kept)");

// 6. XSS: markup in username/text stays text; unsafe URLs rejected
reset({show_avatar: true}); send(msg("twitch", {username: "<img src=x onerror=alert(1)>", text: "<script>alert(1)</script>", avatar: "javascript:alert(1)", emotes: [{start: 0, end: 2, url: "javascript:alert(1)"}]}));
const m6 = msgs()[0]; assert.strictEqual(find(m6, n => n.tag === "img").length, 0, "no img elements created from hostile data"); assert(m6.textContent.includes("<script>alert(1)</script>")); console.log("ok  hostile username/text/avatar/emote rendered inertly");

// 7. emotes become images at the right place
reset({}); send(msg("twitch", {text: "Kappa hi", emotes: [{start: 0, end: 4, url: "https://static-cdn.jtvnw.net/emoticons/v2/25/default/dark/2.0"}]}));
const em = find(msgs()[0], n => n.tag === "img"); assert.strictEqual(em.length, 1); assert.strictEqual(em[0].alt, "Kappa"); assert(msgs()[0].textContent.endsWith(" hi")); console.log("ok  emote rendering");

// 8. TEST label only on simulated; colors; hidden; username color priority
reset({}); send(msg("twitch", {simulated: true})); send(msg("twitch"));
assert(find(msgs()[0], n => (n.className||"").includes("tag")).length === 1); assert(find(msgs()[1], n => (n.className||"").includes("tag")).length === 0); console.log("ok  simulated messages labelled TEST, real ones not");
reset({use_platform_colors: true, platform_colors: {kick: "#00ff00"}, username_color: "#ffffff"}); send(msg("kick")); send(msg("twitch"));
const nmc = m => find(m, n => n.className === "nm")[0].style.color; assert.strictEqual(nmc(msgs()[0]), "#00ff00"); assert.strictEqual(nmc(msgs()[1]), "#ffffff"); console.log("ok  platform-specific username colors");
reset({visible: false}); send(msg("twitch")); assert.strictEqual(msgs().length, 0); assert.strictEqual(stage.style.display, "none"); console.log("ok  hidden overlay shows nothing");

// 9. transparency: stage never sets a background / border
reset({}); ["background", "backgroundColor", "border", "boxShadow"].forEach(k => assert(!stage.style[k], "stage must not set " + k)); console.log("ok  stage sets no background/border");
// 10. layout + position
reset({layout: "horizontal", position: "top-right", margin: 10}); assert.strictEqual(stage.style.flexDirection, "row"); assert.strictEqual(stage.style.top, "10px"); assert.strictEqual(stage.style.right, "10px"); console.log("ok  horizontal layout and positioning");
// 11. reconnect scheduled on close
let before = sock; sock.onclose(); realST(() => { assert(sock !== before, "reconnected"); console.log("ok  overlay reconnects after socket close"); }, 1300);
