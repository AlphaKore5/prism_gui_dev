// The WhatsApp dashboard on the web: shared pieces. Every word from a customer goes in as text, never as HTML.
"use strict";

// ── talking to the WhatsApp service (the same calls the desktop add-on makes) ──
async function api(route, data = {}) {
  if (HELD.size && !READS.test(route)) await commitDeletes();          // a held delete happens before the next change, never after it
  return hideHeld(route, await call(route, data));
}
async function call(route, data) {
  const r = await fetch("/wa/" + route, { method: "POST", headers: { "X-Prism": TOKEN, "Content-Type": "application/json" },
                                          body: JSON.stringify(data) });
  if (r.status === 403) throw new Error("Your session ended. Open Prism again and sign in.");
  const j = await r.json();
  if (!j.ok) {
    const e = new Error(j.error || "That did not work.");
    e.reason = j.reason; e.detail = j.detail || {};
    if (j.reason === "sso_required" && !api.signing) {           // the workspace asks everyone to sign in with the company account
      api.signing = true;
      ssoSignIn().then(who => { api.signing = false; if (who) go(current); });
    }
    if (j.reason === "plan_feature" || j.reason === "plan_limit") offerPlan(e.message, { ...(j.detail || {}), reason: j.reason });
    throw e;
  }
  return j.reply;
}

// run one call; say what went wrong in words. Returns undefined on failure.
async function act(route, data, done) {
  const held = holdDelete(route, data);
  if (held) return held;
  const upto = EDITS;
  try { const r = await api(route, data); if (/^(flows|forms|autos)\/(create|update|delete)$/.test(route) && upto === EDITS) { UNSAVED = false; savedWords("Saved " + timeNow()); } if (done) toast(done); return r; }
  catch (e) { toast(e.message, true); }
}

// ── Undo: a delete waits six seconds before it is sent, and until then the lists simply leave the item out ──
// route -> [the id we send, the field that holds it in the list, the list it leaves]
const UNDO = { "contacts/delete": ["contact_ids", "id", "contacts/list"], "segments/delete": ["segment_id", "id", "segments/list"], "tags/delete": ["name", "name", "tags/list"],
  "attributes/delete": ["key", "key", "attributes/list"], "templates/delete": ["template_id", "id", "templates/list"], "flows/delete": ["flow_id", "id", "flows/list"],
  "ai/agents/delete": ["agent_id", "id", "ai/agents/list"], "inbox/canned/delete": ["shortcut", "shortcut", "inbox/canned/list"], "autos/delete": ["auto_id", "id", "autos/list"],
  "inbox/resolve": ["conversation_id", "id", "inbox/threads"], "forms/delete": ["form_id", "id", "forms/list"], "catalog/delete": ["product_id", "id", "catalog/list"], "media/delete": ["asset_id", "id", "media/list"] };
const READS = /\/(list|get|threads|thread|changes|count|notes\/list|plan|journey|download|limits|dashboard|stats|preview|check|preflight|search)$/;
const HELD = new Set();
function holdDelete(route, data) {
  const u = UNDO[route];
  if (!u || data[u[0]] == null) return null;                           // "everyone who matches" is not a list of ids: that one asks and goes at once
  const ids = [].concat(data[u[0]]).map(String), one = { route, data, field: u[1], list: u[2], ids: new Set(ids) }, solved = route === "inbox/resolve";
  HELD.add(one); if (!solved) UNSAVED = false;
  one.timer = setTimeout(() => commitDeletes(one), 6000);
  toast(solved ? "Resolved." : ids.length > 1 ? ids.length + " deleted." : "Deleted.", false, () => { if (!HELD.delete(one)) return toast("Too late, it is already " + (solved ? "resolved." : "deleted."), true); clearTimeout(one.timer); toast(solved ? "Open again." : "Kept."); go(current, lastArgs); });
  return { ok: true, held: true };
}
async function commitDeletes(only) {
  for (const one of only ? [only] : [...HELD]) {
    if (!HELD.has(one)) continue;
    clearTimeout(one.timer);
    try { await call(one.route, one.data); HELD.delete(one); }
    catch (e) { HELD.delete(one); toast((one.route === "inbox/resolve" ? "It could not be resolved: " : "It could not be deleted: ") + e.message, true); if (!UNSAVED && !document.querySelector("dialog[open]")) go(current, lastArgs); }
  }
}
function hideHeld(route, reply) {
  for (const one of HELD) if (one.route === "inbox/resolve") for (const c of (route === one.list ? (reply || {}).conversations : route === "inbox/thread" && [(reply || {}).conversation]) || []) {          // it stays in the list, already marked
    if (!c || !one.ids.has(String(c.id))) continue;
    if (route === one.list) { one.seen = one.seen || c.last_active_at; if (c.last_active_at !== one.seen) { HELD.delete(one); clearTimeout(one.timer); toast("They wrote again, so the chat stays open."); continue; } }
    c.status = "closed"; }
  else if (one.list === route && reply) for (const [k, v] of Object.entries(reply)) if (Array.isArray(v)) {
    const left = v.filter(x => !(x && one.ids.has(String(x[one.field]))));
    if (left.length !== v.length) { if (typeof reply.total === "number") reply.total -= v.length - left.length; reply[k] = left; }
  }
  return reply;
}
window.addEventListener("pagehide", () => { for (const one of HELD) fetch("/wa/" + one.route, { method: "POST", keepalive: true, headers: { "X-Prism": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify(one.data) }); HELD.clear(); });

// ── work that is not saved: the flow, form and automatic-message editors, and any dialog someone typed in ──
let UNSAVED = false, EDITING = false, EDITS = 0, AUTO = null, autoTimer = 0;
// an editor calls this once it is on the page; `save` (quiet) makes it save itself, a moment after the last change
const editing = (save = null) => { EDITING = true; UNSAVED = false; AUTO = save; clearTimeout(autoTimer); };
const edited_ = () => { if (!EDITING) return; UNSAVED = true; EDITS++; if (AUTO) { savedWords("Saving…"); clearTimeout(autoTimer); autoTimer = setTimeout(autoSave, 1500); } };
const timeNow = () => new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const savedWords = (text, bad) => { const n = document.getElementById("saved"); if (n) { n.textContent = text; n.className = "small " + (bad ? "errtext" : "mute"); } };
const savedNote = () => h("span", { id: "saved", class: "small mute", role: "status" });
// saves go one after another, so an older one can never land on top of a newer one
let LINE = Promise.resolve();
const inLine = job => LINE = LINE.catch(() => {}).then(job);
async function autoSave() {
  clearTimeout(autoTimer);
  const save = AUTO, upto = EDITS;
  if (!save || !UNSAVED) return true;
  let words; try { words = await inLine(save); } catch (e) { if (AUTO === save) savedWords("Not saved: " + e.message, true); return false; }
  if (AUTO === save && upto === EDITS) { UNSAVED = false; savedWords(typeof words === "string" ? words : "Saved " + timeNow()); }
  return true;
}
// what someone wrote but has not sent yet, kept in this browser and apart for each Prism key
const keepKey = name => "wa-" + (typeof WHO === "string" ? WHO : "") + "-" + name;
function keep(name, value) { try { value == null ? localStorage.removeItem(keepKey(name)) : localStorage.setItem(keepKey(name), JSON.stringify(value)); return true; } catch (e) { return false; } }
function kept(name) { try { return JSON.parse(localStorage.getItem(keepKey(name)) || "null"); } catch (e) { return null; } }
const leaveOk = async () => !(EDITING && UNSAVED) || (AUTO && await autoSave() && !UNSAVED) || confirmIt("Leave without saving?", "What you changed here is not saved yet.", "Leave", "danger");
window.addEventListener("beforeunload", e => { if ((EDITING && UNSAVED) || document.querySelector("dialog[open][data-typed]")) e.preventDefault(); });

// ── what is wrong, in words right under the field it is about ──
let whys = 0;
function under(input, text, cls = "") {
  const box = input.closest("label") || input.closest(".f") || (input.matches("div") ? input : null), id = "why" + ++whys, say = h("small", { class: "why " + cls, id }, text), aim = input.matches("input,select,textarea") ? input : input.querySelector("input,select,textarea,button") || input;
  if (cls !== "soft") aim.setAttribute("aria-invalid", "true"); aim.setAttribute("aria-describedby", id);
  box ? box.append(say) : input.after(say);
  return () => { say.remove(); aim.removeAttribute("aria-invalid"); aim.removeAttribute("aria-describedby"); };
}
// said when a button is pressed: goes to the field, and leaves again as soon as it is changed. Returns undefined, which keeps a dialog open.
function fieldErr(input, text) {
  if (input._why) input._why();
  const off = under(input, text), aim = input.matches("input,select,textarea") ? input : input.querySelector("input,select,textarea,button") || input;
  const gone = input._why = () => { off(); input._why = null; for (const e of ["input", "change"]) input.removeEventListener(e, gone); };
  for (const e of ["input", "change"]) input.addEventListener(e, gone);
  aim.focus(); aim.scrollIntoView({ block: "nearest" });
}

// ── one set of small line pictures, in place of emoji that look different on every computer ──
const DRAW = { camera: '<path d="M4 8h3.500L9 5.500h6L16.500 8H20v11H4z"/><circle cx="12" cy="13" r="3.300"/>', chat: '<path d="M21 12a8 8 0 0 1-8 8H4l1.8-3A8 8 0 1 1 21 12z"/>', people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.500-6s6 2 6.500 6M16 5a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.200 2.600 3.500 5.500"/>',
  person: '<circle cx="12" cy="8" r="4"/><path d="M4 21c.6-4.500 3.600-7 8-7s7.400 2.500 8 7"/>', filter: '<path d="M4 6h16M7 12h10M10 18h4"/>', target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.500"/><circle cx="12" cy="12" r=".6"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>', clip: '<path d="M20 11.500 12 19.500a5 5 0 0 1-7-7l8.500-8.500a3.300 3.300 0 0 1 4.700 4.700L9.700 17.200a1.600 1.600 0 0 1-2.300-2.300l7.600-7.600"/>',
  robot: '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 8V4M9 13v2M15 13v2"/>', bag: '<path d="M5 8h14l-1 12H6zM9 8a3 3 0 0 1 6 0"/>', list: '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 9h6M9 13h6M9 17h4"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', spark: '<path d="M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z"/>', picture: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.500" cy="10" r="1.500"/><path d="m4 18 5.500-5 3.500 3 3-2.500 4.500 4"/>',
  video: '<rect x="3" y="6" width="12" height="12" rx="2"/><path d="m15 10.500 6-3.500v10l-6-3.500"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.500 2"/>', upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>', flow: '<circle cx="5" cy="12" r="2.500"/><circle cx="19" cy="5" r="2.500"/><circle cx="19" cy="19" r="2.500"/><path d="M7.500 11 16.500 6M7.500 13l9 5"/>',
  bulb: '<path d="M9 18h6M10 21h4M12 3a6.500 6.500 0 0 0-4 11.500c.7.600 1 1.500 1 2.500h6c0-1 .3-1.900 1-2.500A6.500 6.500 0 0 0 12 3z"/>', calendar: '<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>', mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  smile: '<circle cx="12" cy="12" r="9"/><path d="M8 14c1 1.700 2.400 2.500 4 2.500s3-.8 4-2.500M9 9.500v.5M15 9.500v.5"/>', search: '<circle cx="11" cy="11" r="6.500"/><path d="m20 20-4.200-4.200"/>', note: '<path d="M5 4h14v11l-5 5H5zM14 20v-5h5"/>', copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 9V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h4"/>',
  pin: '<path d="M12 21s7-6.500 7-11.500a7 7 0 0 0-14 0C5 14.500 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.300"/>', bill: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6"/>', mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>', grid: '<rect x="4" y="4" width="7" height="7" rx="1.500"/><rect x="13" y="4" width="7" height="7" rx="1.500"/><rect x="4" y="13" width="7" height="7" rx="1.500"/><path d="M16.500 13.500v6M13.500 16.500h6"/>',
  file: '<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 13h6M9 17h6"/>', x: '<path d="m6 6 12 12M18 6 6 18"/>', out: '<path d="M8 16 17 7M10 7h7v7"/>', call: '<path d="M6 3h3l2 5-2.500 1.500a11 11 0 0 0 6 6L16 13l5 2v3a3 3 0 0 1-3 3A15 15 0 0 1 3 6a3 3 0 0 1 3-3z"/>', reply: '<path d="M9 7 4 12l5 5M4 12h10a6 6 0 0 1 6 6"/>',
  back: '<path d="m14 6-6 6 6 6"/>', up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>', megaphone: '<path d="M4 10v4h3l9 5V5l-9 5zM19 9.500a4 4 0 0 1 0 5M8 14l1 6h2"/>' };
const GLYPH = { "📷": "camera", "💬": "chat", "👥": "people", "👤": "person", "⚲": "filter", "🎯": "target", "🔒": "lock", "📎": "clip", "🤖": "robot", "🛍": "bag", "📋": "list", "☰": "menu", "✦": "spark", "✧": "spark", "🖼": "picture", "🎬": "video", "🕓": "clock",
  "⇪": "upload", "🔀": "flow", "💡": "bulb", "📅": "calendar", "🎤": "mic", "🙂": "smile", "🔍": "search", "⌕": "search", "🗒": "note", "⧉": "copy", "📍": "pin", "🧾": "bill", "✉": "mail", "⊞": "grid", "📄": "file", "✕": "x", "↗": "out", "✆": "call", "↩": "reply", "‹": "back", "↑": "up", "↓": "down", "📣": "megaphone" };
const SAYS = { x: "Remove", up: "Move up", down: "Move down", back: "Back", clip: "Attach a file" };       // a button that is only a picture still needs a name
function icon(name) { const s = h("span", { class: "ico", "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.700" stroke-linecap="round" stroke-linejoin="round">${DRAW[name]}</svg>`; return s; }
// our own labels start with one of the signs above; swap it for the drawing. Never used on a customer's words.
function iconed(label) { const c = typeof label === "string" ? [...label][0] : null, name = c && Object.hasOwn(GLYPH, c) ? GLYPH[c] : null; if (!name) return [label];
  const words = label.slice(c.length).replace(/^\uFE0F/, "").trim(), pic = icon(name); if (!words) pic.classList.add("solo"); return [pic, words]; }

// ── Find: one box that opens anything ──
// a row is [words, what it is, open]; `names` is a promise of more rows, more(words) looks further on the server
function findBox(hint, places, first, { names, more, keys }) {
  const q = h("input", { type: "search", class: "search", placeholder: hint, "aria-label": "Find" }), out = h("div", { class: "found" });
  let rows = [], cur = 0, turn = 0, timer = 0, known = [];
  names.then(l => { known = l; if (q.value.trim()) look(); }).catch(() => {});
  const pick = i => { const r = rows[i]; if (!r) return; const d = q.closest("dialog"); d.close(); d.remove(); r[2](); };
  const draw = () => { cur = Math.max(0, Math.min(cur, rows.length - 1));
    out.replaceChildren(rows.length ? rows.map(([l, kind], i) => h("button", { type: "button", class: i === cur ? "cur" : "", onclick: () => pick(i) }, h("span", { class: "grow ell" }, l), h("small", { class: "mute" }, kind))) : h("p", { class: "mute" }, "Nothing found. Try another word."));
    const c = out.querySelector(".cur"); if (c) c.scrollIntoView({ block: "nearest" }); };
  const look = () => {
    const w = q.value.trim().toLowerCase(), mine = ++turn, hit = l => l.filter(x => String(x[0]).toLowerCase().includes(w));
    rows = w ? [...hit(places), ...hit(known).slice(0, 12)] : places.slice(0, first); cur = 0; draw(); clearTimeout(timer);
    if (w.length > 1) timer = setTimeout(() => more(w).then(found => { if (mine === turn) { rows = [...rows, ...found]; draw(); } }).catch(() => {}), 250);
  };
  q.oninput = look;
  q.addEventListener("keydown", e => { if (e.key === "ArrowDown") { cur++; draw(); } else if (e.key === "ArrowUp") { cur--; draw(); } else if (e.key === "Enter") pick(cur); else return; e.preventDefault(); });
  look();
  modal("Find anything", h("div", null, q, out), [["Shortcuts", () => { setTimeout(keys, 0); return null; }], ["Close", null]]); q.focus();
}
const keyList = list => info("Keyboard shortcuts", ...list.map(([k, w]) => h("div", { class: "kvr" }, h("b", null, k), h("span", null, w))));

const compactRows = on => { keep("dense", on ? 1 : null); document.body.classList.toggle("dense", on); };

// ── building the page ──
// the screens pass "maybe" parts (cond ? node : null) straight to replaceChildren; skip the empty ones there too, as h() does
const _replace = Element.prototype.replaceChildren;
Element.prototype.replaceChildren = function (...kids) { return _replace.apply(this, kids.flat(Infinity).filter(k => k != null && k !== false)); };

function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (typeof v !== "string" && (k in n || k[0] === "_")) n[k] = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) n.append(kid instanceof Node ? kid : String(kid));
  return n;
}
// the red plus means "make something new"; Save, Send and Close are plain
const MAKES = /^(\+|New|Add|Connect|Make|Upload|Start|Import|Create|Ready-made)/;
const btn = (label, onclick, cls = "") => h("button", { class: cls + (/\bprimary\b/.test(cls) && !MAKES.test(label) ? " plain" : ""), onclick, type: "button", "aria-label": typeof label === "string" && [...label].length === 1 ? SAYS[GLYPH[label]] || null : null }, iconed(label));
const pill = (text, kind = "") => h("span", { class: "pill " + kind }, text);
const empty = (text, ...more) => h("div", { class: "empty" }, h("p", null, text), ...more);
const note = (text, kind = "") => h("div", { class: "note " + kind }, text);
const loading = text => text ? h("p", { class: "mute" }, text) : h("div", { role: "status", "aria-label": "Loading" }, h("div", { class: "skel" }), h("div", { class: "skel" }), h("div", { class: "skel" }));

let toastTimer = 0;
function toast(text, bad = false, undo = null) {
  const t = document.getElementById("toast");
  t.setAttribute("role", "status");
  t.replaceChildren(text, undo ? h("button", { type: "button", class: "undo", onclick: undo }, "Undo") : null); t.className = bad ? "bad" : ""; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, bad || undo ? 6000 : 2800);
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso), s = (Date.now() - d) / 1000;
  if (s > -60 && s < 60) return "just now";
  if (s > 0 && s < 3600) return Math.round(s / 60) + " min ago";
  if (s > 0 && s < 86400) return Math.round(s / 3600) + " h ago";
  return d.toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
const money = (paise, cur = "INR") => (cur === "INR" ? "₹" : cur + " ") + ((paise || 0) / 100).toLocaleString("en-IN", { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 });
const rupees = n => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const phone = p => p ? "+" + String(p).replace(/^\+/, "") : "";
const STATUS_KIND = { APPROVED: "good", done: "good", active: "good", captured: "good", paid: "good", live: "good", ACTIVE: "good", CONNECTED: "good",
  published: "good", delivered: "good", read: "good", PENDING: "warn", pending: "warn", scheduled: "info", sending: "info", draft: "", paused: "warn",
  awaiting_payment: "warn", REJECTED: "bad", failed: "bad", cancelled: "bad", expired: "bad", requesting: "warn", intervened: "info", PAUSED: "warn" };
const CAMPAIGN_WORDS = { draft: ["Draft", ""], scheduled: ["Scheduled", "info"], sending: ["Sending", "info"], paused: ["Paused", "warn"], done: ["Sent", "good"], cancelled: ["Cancelled", ""], failed: ["Failed", "bad"] };
const campaignPill = s => pill(...(CAMPAIGN_WORDS[s] || [s || "—", ""]));
const capital = s => String(s || "").replace(/_/g, " ").toLowerCase().replace(/^./, c => c.toUpperCase());
const status = s => pill(capital(s), STATUS_KIND[s] || "");
const quality = q => { const [w, k] = { GREEN: ["High", "good"], YELLOW: ["Medium", "warn"], RED: ["Low", "bad"] }[String(q || "").toUpperCase()] || ["Not rated yet", ""]; return pill(w, k); };
const dateTime = iso => new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const dayWords = d => new Date(d + "T00:00").toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });

function chips(options, current, onchange) {
  const box = h("div", { class: "chips" });
  for (const [key, label] of options)
    box.append(h("button", { type: "button", class: key === current ? "cur" : "", "aria-pressed": String(key === current), onclick: () => onchange(key) }, label));
  return box;
}

// a row that opens something can also be reached and opened from the keyboard
const rowKeys = { tabindex: "0", onkeydown: e => { if (e.key === "Enter" && e.target === e.currentTarget) e.currentTarget.click(); } };
// a table: cols = [[label, row => text|Node], ...]
function table(cols, rows, onRow, selected) {
  if (!rows.length) return empty("Nothing here yet.");
  return h("table", { class: "cards" },          // on a phone each row is a card, with the column name beside each value
    h("thead", null, h("tr", null, cols.map(c => h("th", null, c[0])))),
    h("tbody", null, rows.map(r => h("tr", { class: (onRow ? "click " : "") + (selected && selected(r) ? "sel" : ""),
                                             ...(onRow ? rowKeys : {}), onclick: onRow ? e => { if (!e.target.closest("button,input,a,select")) onRow(r); } : null },
      cols.map(c => { const v = c[1](r); return h("td", { "data-label": c[0] || null, class: c[0] ? null : "acts" }, v == null ? "" : v); })))));
}

// ── dialogs ──
function modal(title, body, buttons) {
  return new Promise(resolve => {
    const d = h("dialog", null, h("div", { class: "head" }, title), h("div", { class: "body" }, body), h("div", { class: "foot" }));
    const close = v => { d.close(); d.remove(); resolve(v); };
    const cancels = buttons.length && buttons[0][0] === "Cancel";
    // more than a word or two typed, then Cancel or Esc: ask first
    d.addEventListener("input", e => { if (cancels && !d.querySelector("[data-keeps]") && e.target.matches("textarea, input:not([type=search]):not([type=checkbox]):not([type=radio])") && d.querySelectorAll("textarea, input, select").length > 2) d.dataset.typed = "1"; });
    const giveUp = async v => { if (!d.dataset.typed || await confirmIt("Throw this away?", "What you typed here is not saved.", "Throw it away", "danger")) close(v); };
    for (const [label, value, cls] of buttons) d.querySelector(".foot").append(btn(label, async () => {
      if (typeof value === "function") { const v = await value(d); if (v !== undefined) close(v); } else if (label === "Cancel") giveUp(value); else close(value);
    }, cls || ""));
    d.addEventListener("cancel", e => { e.preventDefault(); giveUp(null); });
    d.setAttribute("aria-label", typeof title === "string" ? title : "");
    document.body.append(d); d.showModal();
  });
}
const confirmIt = (title, text, yes = "Yes", cls = "primary") => modal(title, h("p", null, text), [["Cancel", false], [yes, true, cls]]);
function info(title, ...body) { return modal(title, h("div", null, ...body), [["Close", null, "primary"]]); }

// fields: [{key, label, type: text|number|textarea|select|check|date|datetime|tags|file, value, options:[[v,l]], hint, required}]
function field(f) {
  let input;
  if (f.type === "textarea") input = h("textarea", { name: f.key, rows: f.rows || 4, placeholder: f.placeholder || "" }, f.value || "");
  else if (f.type === "select") {
    input = h("select", { name: f.key }, (f.options || []).map(([v, l]) => h("option", { value: v }, l)));
    if (f.value != null) input.value = f.value;
  } else if (f.type === "check") {
    input = h("input", { type: "checkbox", name: f.key, checked: !!f.value });
    return h("label", { class: "check" }, input, f.label, f.hint ? h("small", { class: "mute" }, " — " + f.hint) : null);
  } else if (f.type === "file") input = h("input", { type: "file", name: f.key, accept: f.accept || "" });
  else input = h("input", { name: f.key, type: { number: "number", date: "date", datetime: "datetime-local", password: "password", time: "time" }[f.type] || "text",
                            value: f.value == null ? "" : (f.type === "tags" && Array.isArray(f.value) ? f.value.join(", ") : f.value),
                            placeholder: f.placeholder || "", min: f.min, max: f.max, step: f.step });
  return h("label", { class: "f" }, h("span", null, f.label + (f.required ? " *" : "")), input, f.hint ? h("small", null, f.hint) : null);
}
function readFields(root, fields) {
  const out = {};
  for (const f of fields) {
    const el = root.querySelector(`[name="${f.key}"]`);
    if (!el) continue;
    if (f.type === "check") out[f.key] = el.checked;
    else if (f.type === "number") out[f.key] = el.value === "" ? null : Number(el.value);
    else if (f.type === "tags") out[f.key] = el.value.split(/[,\n]/).map(s => s.trim()).filter(Boolean);
    else if (f.type === "file") out[f.key] = el.files[0] || null;
    else out[f.key] = el.value.trim();
  }
  return out;
}
// ask for values; `save(values)` may return an error string to keep the dialog open
function form(title, fields, okLabel = "Save", save, intro) {
  const body = h("div", null, intro ? h("p", { class: "mute" }, intro) : null, fields.map(field), h("div", { class: "err" }));
  return modal(title, body, [["Cancel", null], [okLabel, async d => {
    const v = readFields(d, fields);
    const missing = fields.filter(f => f.required && (v[f.key] == null || v[f.key] === "" || (Array.isArray(v[f.key]) && !v[f.key].length)));
    const err = d.querySelector(".err"), at = key => d.querySelector(`[name="${key}"]`);
    err.replaceChildren();
    for (const f of missing.reverse()) fieldErr(at(f.key), f.label + " is needed.");          // the first one last, so it has the cursor
    if (missing.length) return undefined;
    if (!save) return v;
    const b = d.querySelector(".foot button:last-child"); b.disabled = true;
    try { const r = await save(v); if (r && r.wrong) { b.disabled = false; return fieldErr(at(r.wrong[0]), r.wrong[1]); } if (typeof r === "string") { err.replaceChildren(note(r, "bad")); b.disabled = false; return undefined; } return r ?? v; }
    catch (e) { err.replaceChildren(note(e.message, "bad")); b.disabled = false; return undefined; }
  }, "primary"]]);
}

function download(name, text, type = "text/csv") {
  const a = h("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a); a.click(); a.remove();
}
const fileText = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsText(f); });
const fileB64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(f); });
const openOutside = url => window.open(url, "_blank", "noopener");

// a small bar chart, drawn as SVG
function bars(days, keys) {
  const W = 760, H = 180, pad = 22, max = Math.max(1, ...days.flatMap(d => keys.map(([k]) => d[k] || 0)));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H - pad}`); svg.setAttribute("class", "chart"); svg.setAttribute("preserveAspectRatio", "none");
  const step = (W - pad) / Math.max(1, days.length), bw = Math.min(26, Math.max(2, step / (keys.length + 1)));          // one busy day must not become a wall of red
  days.forEach((d, i) => keys.forEach(([k, , colour], j) => {
    const v = d[k] || 0, bh = (H - pad) * v / max, r = document.createElementNS(svg.namespaceURI, "rect");
    r.setAttribute("x", pad + i * step + j * bw); r.setAttribute("y", H - pad - bh); r.setAttribute("width", bw - 1); r.setAttribute("height", bh);
    r.setAttribute("fill", colour); const t = document.createElementNS(svg.namespaceURI, "title"); t.textContent = `${d.day}: ${v} ${k}`; r.append(t); svg.append(r);
  }));
  // the scale and the dates sit outside the drawing, so stretching it never stretches the letters
  const day = d => /^\d{4}-\d\d-\d\d$/.test(d) ? new Date(d + "T12:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : String(d ?? "");
  const every = Math.max(1, Math.ceil(days.length / 6)), marks = days.filter((d, i) => i % every === 0).map((d, i) => [day(d.day), Math.min(every, days.length - i * every)]);
  const top = max >= 1000 ? Math.round(max).toLocaleString("en-IN") : String(Math.round(max));
  return h("div", { class: "chartbox" }, h("small", { class: "mute" }, "Highest: " + top), svg, h("div", { class: "axis small mute" }, marks.map(([m, n]) => h("span", { style: `flex:${n} 0 0` }, m))), h("div", { class: "row small mute" }, keys.map(([, label, colour]) => h("span", null, h("span", { style: `color:${colour}` }, "■ "), label))));
}

// ── plan: a locked feature offers the bigger plan, as the desktop does ──
async function offerPlan(message) {
  if (await confirmIt("Not in your plan", message + " See the plans?", "See plans")) go("settings", { section: "plan" });
}

// ── the tabs, and the way Prism Today drives this page ──
const PAGES = {};          // key -> {title, feature, render(root, args)}
const ORDER = ["inbox", "contacts", "templates", "campaigns", "automations", "ads", "shop", "forms", "analytics", "settings"];
let PLAN = { features: [] }, current = "", lastArgs = {};
const HELP = { inbox: "Reply to customers. Chats from the last 24 hours are under Live.",
  contacts: "Everyone you can message. Add people one by one or import a CSV.",
  templates: "Messages Meta approves first. You need one to start a chat or send a campaign.",
  campaigns: "Send one approved template to many people at once, now, later, or on repeat.",
  automations: "Let Prism answer by itself: chat flows, an AI agent, birthday and follow-up messages.",
  ads: "Facebook and Instagram ads that open a WhatsApp chat with you.",
  shop: "Sell inside WhatsApp: products, orders and payment links.",
  forms: "Forms that open inside the chat — enquiries, bookings, feedback.",
  analytics: "How your messages, campaigns and team are doing.",
  settings: "Your number, team, quick replies, opt-outs and everything else." };
// a round picture with someone's initials, in a colour that stays the same for them
function avatar(name, size = 34) {
  const s = String(name || "?").trim(), ini = (s.match(/\b\w/g) || ["?"]).slice(0, 2).join("").toUpperCase();
  const hue = [...s].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  return h("span", { class: "avatar", style: `width:${size}px;height:${size}px;background:hsl(${hue} 45% 88%);color:hsl(${hue} 45% 28%)` }, ini);
}
// "Start here": the four things a new customer does first; ticks itself off from the real data
async function drawGuide() {
  const box = document.getElementById("guide");
  if (current !== "inbox" || localStorage.getItem("wa-guide-hidden")) return box.replaceChildren();
  const ok = async (route, test) => { try { return test(await api(route, route === "contacts/list" ? { filter: { all: [] }, limit: 1 } : {})); } catch (e) { return false; } };
  const steps = [["Connect your WhatsApp number", await ok("numbers/list", r => (r.numbers || []).some(n => /CONNECTED/i.test(n.status || ""))), () => go("settings", { section: "connection" })],
    ["Get a template approved", await ok("templates/list", r => (r.templates || []).some(t => t.status === "APPROVED")), () => go("templates")],
    ["Add your contacts", await ok("contacts/list", r => (r.contacts || []).length > 0), () => go("contacts")],
    ["Send your first campaign", await ok("campaigns/list", r => (r.campaigns || []).some(c => c.status !== "draft" && c.status !== "cancelled")), () => newCampaign()]];
  const done = steps.filter(x => x[1]).length;
  if (done === steps.length || current !== "inbox") return box.replaceChildren();
  box.replaceChildren(h("div", { class: "guide" }, h("div", { class: "row" }, h("b", { class: "grow" }, "Start here · " + done + " of " + steps.length + " done"),
      btn("Hide", () => { localStorage.setItem("wa-guide-hidden", "1"); box.replaceChildren(); }, "small link")),
    h("div", { class: "guide-steps" }, steps.map(([label, isDone, open], i) => h("button", { type: "button", class: isDone ? "done" : "", onclick: open },
      h("span", { class: "tick" }, isDone ? "✓" : String(i + 1)), label)))));
}

// the connection pill at the right of the tabs: Live, Demo data, or unreachable
function setConn(state) {
  if (MODE === "demo") state = "demo";
  const [text, kind] = { checking: ["Connecting…", ""], live: ["Live", "good"], demo: ["Demo data", "warn"], offline: ["Can't reach WhatsApp data", "bad"] }[state] || ["", ""];
  const c = document.getElementById("conn"); if (c) { c.textContent = text; c.className = "pill " + kind; }
}
// every place has an address, so Back, Forward, a bookmark and a reload all land where you were
const OPENS = { inbox: "conversation_id", contacts: "contact_id", campaigns: "campaign_id", forms: "form_id" };
function addressOf(tab, args) {
  const parts = OPENS[tab] ? [args[OPENS[tab]]] : [args.section || args.sub, tab === "automations" ? args.flow_id || args.agent_id : null];
  return "#" + [tab, ...parts.filter(Boolean).map(x => encodeURIComponent(x))].join("/");
}
function placeOf(hash) {
  let [tab, a, b] = ["", "", ""]; try { [tab, a, b] = hash.slice(1).split("/").map(decodeURIComponent); } catch (e) { /* not one of ours */ }
  if (!PAGES[tab]) return null;
  return [tab, !a ? {} : OPENS[tab] ? { [OPENS[tab]]: a } : { section: a, sub: a, ...(b ? { [a === "agents" ? "agent_id" : "flow_id"]: b } : {}) }];
}
function setAddress(hash, how = "pushState") {
  if (location.hash !== hash) history[how](null, "", hash);
  try { localStorage.setItem("wa-last", hash); } catch (e) { /* only a convenience */ }
}
async function wentBack() {
  const place = placeOf(location.hash);
  if (!place) return;
  if (!await leaveOk()) return history.pushState(null, "", addressOf(current, lastArgs));
  UNSAVED = false;
  document.querySelectorAll("dialog").forEach(d => d.dispatchEvent(new Event("cancel", { cancelable: true })));
  if (place[0] === "inbox" && !place[1].conversation_id) IB.cur = null;
  go(place[0], place[1], "replaceState");
}
function go(tab, args = {}, how = "pushState") {
  if (EDITING && UNSAVED) return void leaveOk().then(ok => { if (ok) { UNSAVED = false; go(tab, args, how); } });
  if (!PAGES[tab]) tab = "inbox";
  EDITING = false; AUTO = null; clearTimeout(autoTimer); current = tab; lastArgs = args;
  setAddress(addressOf(tab, args), how);
  document.querySelectorAll("#tabs button, #bottom button").forEach(b => { const on = b.dataset.tab === tab || (b.dataset.tab === "more" && !["inbox", "contacts", "campaigns"].includes(tab)); b.classList.toggle("cur", on); b.toggleAttribute("aria-current", on); });
  document.getElementById("where").textContent = PAGES[tab].title;
  document.getElementById("newCampaign").hidden = tab === "campaigns";          // that page has its own
  const tabs = document.getElementById("tabs"), cur = tabs.querySelector(".cur");
  if (cur) tabs.scrollLeft = cur.offsetLeft - tabs.offsetLeft - 40;
  const main = document.getElementById("main");
  clearInterval(window.pollTimer);
  main.replaceChildren(loading());
  Promise.resolve(PAGES[tab].render(main, args)).catch(e => main.replaceChildren(note(e.message, "bad")));
  drawGuide();
  if (EMBEDDED) parent.postMessage({ wa: "opened", tab }, location.origin);
}

// Prism Today (the page around this one) can open any tab or run one action:
//   {wa: "go", tab: "campaigns", args: {...}}   {wa: "call", id, route, data} -> {wa: "result", id, ok, reply|error}
window.addEventListener("message", async e => {
  if (e.origin !== location.origin || !e.data || !e.data.wa) return;
  const m = e.data;
  if (m.wa === "go") go(m.tab, m.args || {});
  if (m.wa === "call") {
    try { e.source.postMessage({ wa: "result", id: m.id, ok: true, reply: await api(m.route, m.data || {}) }, location.origin); }
    catch (err) { e.source.postMessage({ wa: "result", id: m.id, ok: false, error: err.message }, location.origin); }
  }
});
window.PrismWA = { go, api, PAGES };

async function start() {
  setConn(MODE === "demo" ? "demo" : "checking");
  try { PLAN = await api("usage/plan"); } catch (e) { /* the tabs still open; a locked action explains itself */ }
  // plans live in Settings, Plan and usage; the button up here comes only when a limit is nearly used up
  const near = PLAN.next_plan && (PLAN.limits || []).some(l => l.limit && l.key !== "mps" && (l.used || 0) / l.limit >= .9);
  document.getElementById("plans").hidden = !near; if (near) document.getElementById("plans").replaceChildren(iconed("✧ Nearly at your limit · Upgrade"));
  document.body.classList.toggle("dense", !!kept("dense"));
  const has = f => !f || !PLAN.features || !PLAN.features.length || PLAN.features.includes(f);
  const tabs = document.getElementById("tabs");
  for (const key of ORDER) {
    const p = PAGES[key];
    tabs.append(h("button", { type: "button", "data-tab": key, onclick: () => go(key), title: has(p.feature) ? "" : "Not part of your plan." },
      has(p.feature) ? null : h("i", { title: "Not part of your plan" }, icon("lock")), p.title, key === "inbox" ? h("span", { class: "count" }) : null));
  }
  // on a phone: the three used all day, and everything else under More
  document.getElementById("bottom").replaceChildren(...[["inbox", "💬"], ["contacts", "👥"], ["campaigns", "📣"]].map(([k, g]) => h("button", { type: "button", "data-tab": k, onclick: () => go(k) }, iconed(g + " " + PAGES[k].title), k === "inbox" ? h("span", { class: "count" }) : null)),
    h("button", { type: "button", "data-tab": "more", "aria-haspopup": "true", onclick: e => popMenu(e.currentTarget, ORDER.filter(k => !["inbox", "contacts", "campaigns"].includes(k)).map(k => [(has(PAGES[k].feature) ? "" : "🔒 ") + PAGES[k].title, () => go(k)])) }, iconed("☰ More")));
  document.getElementById("aitools").replaceChildren(iconed("⊞ AI tools")); document.getElementById("find").replaceChildren(iconed("🔍 Find"));
  document.getElementById("find").onclick = () => findAnything();
  for (const e of ["input", "change"]) document.getElementById("main").addEventListener(e, ev => { if (ev.target.type !== "search") edited_(); });
  window.addEventListener("popstate", wentBack);
  document.getElementById("plans").onclick = () => comparePlans();
  document.getElementById("aitools").onclick = () => go("automations", { sub: "agents" });
  document.getElementById("newCampaign").onclick = () => newCampaign();
  const back = document.getElementById("back");
  if (EMBEDDED) { back.hidden = false; back.onclick = () => parent.postMessage({ wa: "back" }, location.origin); }
  else if (BETA) { back.hidden = false; back.textContent = "← Prism"; back.title = "The rest of Prism, in beta testing, and Log out"; back.onclick = () => location.assign("/"); }
  let last = ""; try { last = localStorage.getItem("wa-last") || ""; } catch (e) { /* start at the Inbox */ }
  const [tab, args] = placeOf(location.hash) || placeOf(last) || ["inbox", {}];
  go(tab, args, "replaceState");
}
