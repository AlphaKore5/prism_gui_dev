// The Inbox, the chat profile, the filter builder, alerts and unread marks — the desktop's inbox.py, thread.py,
// inbox_actions.py, profile_panel.py, filter_builder.py, readstate.py and notify.py, as one web page. Loaded after pages1-3.
"use strict";

// ═════════════ small pieces the desktop paints ═════════════
const HUES = ["#0f766e", "#4f46e5", "#b45309", "#be123c", "#0369a1", "#6d28d9", "#15803d", "#9a3412", "#0e7490", "#7e22ce"];
const avatarColour = (name, optedOut) => optedOut ? "#71717a" : HUES[[...String(name || "?")].reduce((a, c) => a + c.charCodeAt(0), 0) % HUES.length];
// a round picture with the first letter, in the person's own colour (the same in the list, the thread and the profile)
avatar = function (name, size = 44, optedOut = false) {
  const ini = (String(name || "?").trim()[0] || "?").toUpperCase();
  return h("span", { class: "avatar", style: `width:${size}px;height:${size}px;font-size:${Math.round(size * .42)}px;background:${avatarColour(name, optedOut)};color:#fff` }, ini);
};
const parseTs = s => { if (!s) return null; const d = new Date(s); return isNaN(d) ? null : d; };
const clock = s => { const d = parseTs(s); return d ? d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", hour12: true }) : ""; };
const dayGap = d => { const a = new Date(); a.setHours(0, 0, 0, 0); const b = new Date(d); b.setHours(0, 0, 0, 0); return Math.round((a - b) / 864e5); };
// the time on a chat row: a clock today, then Yesterday, then the weekday this week, then a date
function shortTime(s) {
  const d = parseTs(s); if (!d) return "";
  const g = dayGap(d);
  if (g <= 0) return clock(s);
  if (g === 1) return "Yesterday";
  if (g < 7) return d.toLocaleDateString([], { weekday: "short" });
  return d.getDate() + " " + d.toLocaleDateString([], { month: "short" });
}
function dayLabel(d) {
  const g = dayGap(d);
  if (g <= 0) return "Today";
  if (g === 1) return "Yesterday";
  if (g < 7) return d.toLocaleDateString([], { weekday: "long" });
  return d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", ...(g > 300 ? { year: "numeric" } : {}) });
}
function windowLeft(messages) {          // ms WhatsApp still lets a plain reply through; null = they never wrote
  let last = null;
  for (const m of messages) if (m.direction === "in") { const d = parseTs(m.created_at); if (d && (!last || d > last)) last = d; }
  return last ? 864e5 - (Date.now() - last) : null;
}
const humanDelta = ms => { const s = Math.max(0, ms / 1000 | 0), hh = s / 3600 | 0, mm = (s % 3600) / 60 | 0; return hh ? `${hh}h ${mm}m` : `${Math.max(1, mm)}m`; };
// "Needs a person" / "With Bala" / "Resolved" in front of a row's last line
function stateTag(r) {
  if (r.status === "requesting") return ["Needs a person", "warn"];
  if (r.status === "intervened" || r.status === "human_takeover") return [r.assignee_name ? "With " + r.assignee_name : "With an agent", "info"];
  if (r.status === "closed") return ["Resolved", "quiet"];
  return null;
}
// an empty state as the desktop draws it: a grey tile with a glyph, a title, a help line, maybe a button
function emptyState(glyph, title, text, ...more) {
  return h("div", { class: "estate" }, h("div", { class: "etile" }, iconed(glyph)), h("b", null, title), text ? h("p", null, text) : null, ...more);
}

// ═════════════ unread, per person (this browser), as readstate.py ═════════════
const readState = {
  _d: null,
  data() { if (!this._d) { try { this._d = JSON.parse(localStorage.getItem("wa-read") || "{}"); } catch (e) { this._d = {}; } } return this._d; },
  unread(id) { this.data()[id] = "unread"; localStorage.setItem("wa-read", JSON.stringify(this.data())); },
  isUnread(r) { return this.data()[r.id] === "unread" || r.last_direction === "in" && (r.last_active_at || "") > (this.data()[r.id] || ""); },
  mark(id, stamp) { const d = this.data(); if (!stamp || (d[id] !== "unread" && (d[id] || "") >= stamp)) return; d[id] = stamp; try { localStorage.setItem("wa-read", JSON.stringify(d)); } catch (e) { /* a badge, not the inbox */ } },
};
function setUnread(n) {
  document.querySelectorAll('button[data-tab="inbox"] .count').forEach(b => b.textContent = n ? String(n) : "");
  document.title = (n ? `(${n}) ` : "") + "WhatsApp · Prism";
  if (EMBEDDED) parent.postMessage({ wa: "unread", count: n }, location.origin);
}

// ═════════════ alerts, as notify.py: a pop-up and a sound; three choices per person ═════════════
const NOTIFY_DEFAULTS = { toast: true, sound: true, only_requests: false };
const notifyPrefs = () => { try { return { ...NOTIFY_DEFAULTS, ...JSON.parse(localStorage.getItem("wa-notify") || "{}") }; } catch (e) { return { ...NOTIFY_DEFAULTS }; } };
function notifyEvents(prev, rows, unreadIds) {
  if (!prev) return [];                // the first look never alerts for everything already waiting
  const out = [];
  for (const r of rows) {
    if (r.status === "requesting" && !prev.requesting.has(r.id)) out.push(["request", r]);
    else if (unreadIds.has(r.id) && !prev.unread.has(r.id) && r.status !== "requesting") out.push(["message", r]);
  }
  return out;
}
function beep() {
  try { const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(), g = a.createGain();
        o.frequency.value = 880; g.gain.value = .08; o.connect(g); g.connect(a.destination); o.start(); o.stop(a.currentTime + .15); } catch (e) { /* no sound */ }
}
function announce(items) {
  const p = notifyPrefs(); let shown = 0;
  for (const [kind, r] of items) {
    if (p.only_requests && kind !== "request") continue;
    const who = r.contact_name || phone(r.contact_phone) || "Someone", title = kind === "request" ? who + " needs a person" : "New message from " + who;
    if (p.toast) {
      toast(title + (r.last_text ? " — " + r.last_text.slice(0, 80) : ""));
      if (document.hidden && "Notification" in window && Notification.permission === "granted") new Notification(title, { body: (r.last_text || "").slice(0, 80), icon: "/logo.svg" });
    }
    shown++;
  }
  if (shown && p.sound) beep();
}

// the unread number everywhere it shows, and an alert for what is new since the last look
function noteUnread(rows) {
  const unread = new Set(rows.filter(x => readState.isUnread(x)).map(x => x.id));
  setUnread(unread.size);
  announce(notifyEvents(IB.announced, rows, unread));
  IB.announced = { requesting: new Set(rows.filter(x => x.status === "requesting").map(x => x.id)), unread };
}

// ═════════════ the filter builder (Contacts, Campaigns and the Inbox share it), as filter_builder.py ═════════════
const TEXT_OPS = [["contains", "contains"], ["eq", "is"], ["ne", "is not"], ["starts_with", "starts with"], ["is_set", "is filled in"], ["is_not_set", "is empty"]];
const TIME_OPS = [["within_days", "in the last"], ["older_than_days", "more than … ago"], ["before", "is before"], ["after", "is after"]];
const FILTER_STATES = [["active", "With the bot"], ["requesting", "Needs a person"], ["intervened", "With an agent"], ["closed", "Resolved"]];
function filterFields(defs = {}) {
  const out = [
    { key: "name", label: "Name", kind: "text", ops: TEXT_OPS },
    { key: "mobile", label: "Mobile number", kind: "text", ops: [["contains", "contains"], ["starts_with", "starts with"], ["eq", "is"]] },
    { key: "email", label: "Email", kind: "text", ops: TEXT_OPS },
    { key: "tags", label: "Tags", kind: "words", ops: [["has_any", "has any of"], ["has_all", "has all of"], ["has_none", "has none of"]] },
    { key: "source", label: "Source", kind: "words", ops: [["in", "is any of"]] },
    { key: "first_msg_tag", label: "First message", kind: "text", ops: TEXT_OPS },
    { key: "opted_in", label: "Opted in", kind: "flag", ops: [["is", "is"]] },
    { key: "opted_out", label: "Opted out", kind: "flag", ops: [["is", "is"]] },
    { key: "blocked", label: "Blocked", kind: "flag", ops: [["is", "is"]] },
    { key: "created", label: "Added", kind: "time", ops: TIME_OPS },
    { key: "last_seen", label: "Last wrote", kind: "time", ops: TIME_OPS },
    { key: "conversation_status", label: "Chat state", kind: "state", ops: [["eq", "is"]] },
  ];
  for (const [key, d] of Object.entries(defs).sort()) {
    const type = (d || {}).type || "string";
    const ops = type === "number" ? [["eq", "is"], ["gt", "is more than"], ["lt", "is less than"], ["between", "is between"], ["is_set", "is filled in"], ["is_not_set", "is empty"]]
      : type === "date" ? [["eq", "is on"], ["gt", "is after"], ["lt", "is before"], ["between", "is between"], ["is_set", "is filled in"], ["is_not_set", "is empty"]]
      : type === "bool" ? [["eq", "is"]] : type === "enum" ? [["eq", "is"], ["ne", "is not"], ["is_set", "is filled in"], ["is_not_set", "is empty"]] : TEXT_OPS;
    out.push({ key: "attr:" + key, label: key, kind: { number: "number", date: "date", bool: "boolflag", enum: "choice" }[type] || "text", ops, options: (d || {}).options || [] });
  }
  return out;
}
const needsValue = op => op !== "is_set" && op !== "is_not_set";
function leafComplete(leaf, fields) {
  const f = fields.find(x => x.key === leaf.field);
  if (!f || !f.ops.some(([o]) => o === leaf.op)) return false;
  if (!needsValue(leaf.op)) return true;
  const v = leaf.value;
  if (f.kind === "flag") return typeof v === "boolean";
  if (leaf.op === "between") return Array.isArray(v) && v.length === 2 && v.every(x => String(x).trim());
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "boolean") return true;
  return v != null && String(v).trim() !== "";
}
function filterBuild(match, leaves) { return !leaves.length ? { all: [] } : leaves.length === 1 ? leaves[0] : { [match === "any" ? "any" : "all"]: leaves }; }
function filterRows(flt) {
  if (!flt || !Object.keys(flt).length) return ["all", []];
  if (flt.field) return ["all", [flt]];
  for (const k of ["all", "any"]) if (Array.isArray(flt[k]) && flt[k].every(x => x && x.field)) return [k, flt[k].map(x => ({ ...x }))];
  if (Array.isArray(flt.tags)) return ["all", flt.tags.length ? [{ field: "tags", op: "has_any", value: flt.tags }] : []];
  return null;
}
const filterEmpty = flt => { const p = filterRows(flt); return !!p && !p[1].length; };
function describeFilter(flt, defs) {
  const p = filterRows(flt); if (!p) return "A custom filter";
  const fields = filterFields(defs);
  return p[1].map(l => {
    const f = fields.find(x => x.key === l.field); if (!f) return String(l.field);
    const op = (f.ops.find(([o]) => o === l.op) || [, l.op])[1];
    if (!needsValue(l.op)) return f.label + " " + op;
    let v = l.value;
    if (f.kind === "flag" || f.kind === "boolflag") return f.label + " " + (v === true || /^(yes|true|1)$/i.test(String(v)) ? "yes" : "no");
    if (f.kind === "state") v = (FILTER_STATES.find(([k]) => k === v) || [, v])[1];
    if (Array.isArray(v)) v = v.join(l.op === "between" ? " – " : ", ");
    if (f.kind === "time" && (l.op === "within_days" || l.op === "older_than_days")) v += " days";
    return `${f.label} ${op} ${v}`;
  }).join(p[0] === "all" ? " and " : " or ");
}
// the editor itself: rows of field · test · value, joined by all/any, with a live count. -> {node, value()}
function filterEditor(flt, defs, tagNames, onChange) {
  const fields = filterFields(defs);
  const parsed = filterRows(flt) || ["all", []];
  let match = parsed[0], leaves = parsed[1];
  const box = h("div", { class: "fb" }), rows = h("div", { class: "fb-rows" });
  const matchSel = h("select", { onchange: () => { match = matchSel.value; changed(); } }, h("option", { value: "all" }, "all of these"), h("option", { value: "any" }, "any of these"));
  matchSel.value = match;
  const changed = () => { draw(); if (onChange) onChange(); };
  function valueInput(leaf, f) {
    if (!needsValue(leaf.op)) return h("span");
    const set = v => { leaf.value = v; if (onChange) onChange(); };
    if (f.kind === "flag" || f.kind === "boolflag") {
      const s = h("select", { onchange: () => set(f.kind === "flag" ? s.value === "yes" : s.value) }, h("option", { value: "" }, "—"), h("option", { value: "yes" }, "yes"), h("option", { value: "no" }, "no"));
      s.value = leaf.value === true || leaf.value === "yes" ? "yes" : leaf.value === false || leaf.value === "no" ? "no" : ""; return s;
    }
    if (f.kind === "state") {
      const s = h("select", { onchange: () => set(s.value) }, h("option", { value: "" }, "—"), FILTER_STATES.map(([k, l]) => h("option", { value: k }, l)));
      s.value = leaf.value || ""; return s;
    }
    if (f.kind === "choice") {
      const s = h("select", { onchange: () => set(s.value) }, h("option", { value: "" }, "—"), f.options.map(o => h("option", { value: o }, o)));
      s.value = leaf.value || ""; return s;
    }
    if (leaf.op === "between") {
      const v = Array.isArray(leaf.value) ? leaf.value : ["", ""], type = f.kind === "date" ? "date" : "number";
      const a = h("input", { type, value: v[0] ?? "", oninput: () => set([a.value, b.value]) }), b = h("input", { type, value: v[1] ?? "", oninput: () => set([a.value, b.value]) });
      return h("div", { class: "row", style: "flex-wrap:nowrap" }, a, h("span", { class: "mute" }, "and"), b);
    }
    if (f.kind === "words") {
      const list = "fb-tags-" + Math.random().toString(36).slice(2);
      const i = h("input", { value: (leaf.value || []).join(", "), placeholder: "separate several with commas, e.g. vip, builder", list,
                             oninput: () => set(i.value.split(",").map(s => s.trim()).filter(Boolean)) });
      return h("div", null, i, f.key === "tags" ? h("datalist", { id: list }, tagNames.map(t => h("option", { value: t }))) : null);
    }
    if (f.kind === "time" && (leaf.op === "within_days" || leaf.op === "older_than_days"))
      return h("div", { class: "row", style: "flex-wrap:nowrap" }, h("input", { type: "number", min: 1, value: leaf.value ?? "", oninput: e => set(e.target.value === "" ? "" : Number(e.target.value)) }), h("span", { class: "mute" }, "days"));
    const type = f.kind === "time" || f.kind === "date" ? "date" : f.kind === "number" ? "number" : "text";
    return h("input", { type, value: leaf.value ?? "", placeholder: f.kind === "number" ? "a number" : "a word or number",
                        oninput: e => set(type === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value) });
  }
  function draw() {
    rows.replaceChildren(leaves.map((leaf, i) => {
      const f = fields.find(x => x.key === leaf.field) || fields[0];
      const fs = h("select", { "aria-label": "Filter on", onchange: () => { const nf = fields.find(x => x.key === fs.value); leaf.field = nf.key; leaf.op = nf.ops[0][0]; leaf.value = nf.kind === "words" ? [] : ""; changed(); } },
        fields.map(x => h("option", { value: x.key }, x.label)));
      fs.value = f.key;
      const os = h("select", { "aria-label": "How it compares", onchange: () => { leaf.op = os.value; changed(); } }, f.ops.map(([o, l]) => h("option", { value: o }, l)));
      os.value = leaf.op;
      return h("div", { class: "fb-row" }, h("span", { class: "fb-glue mute small" }, i ? (match === "all" ? "and" : "or") : ""), fs, os, valueInput(leaf, f),
        h("button", { type: "button", class: "ghost icon", title: "Remove this condition", onclick: () => { leaves.splice(i, 1); changed(); } }, iconed("✕")));
    }));
  }
  draw();
  box.append(leaves.length > 1 || true ? h("div", { class: "row small mute" }, "Show people who match", matchSel) : null, rows,
    btn("+ Add a condition", () => { leaves.push({ field: "tags", op: "has_any", value: [] }); changed(); }, "ghost"));
  return { node: box, value: () => filterBuild(match, leaves.map(l => ({ ...l }))), complete: () => leaves.every(l => leafComplete(l, fields)), clear: () => { leaves = []; changed(); } };
}
async function loadDefs() {
  let defs = {}, tags = [];
  try { for (const a of (await api("attributes/list")).attributes || []) defs[a.key] = { type: a.type, options: a.options }; } catch (e) { /* the built-in fields still work */ }
  try { tags = ((await api("tags/list")).tags || []).map(t => t.name); } catch (e) { /* type them */ }
  return { defs, tags };
}
// the "Filter people" window: build, count who matches, save as a segment, or pick a saved one. -> the filter, or null
async function filterDialog(flt, opts = {}) {
  const { defs, tags } = opts.defs ? opts : await loadDefs();
  const count = h("div", { class: "mute small" }), err = h("div");
  let t = 0;
  const ed = filterEditor(flt, defs, tags, () => { clearTimeout(t); t = setTimeout(recount, 400); });
  async function recount() {
    if (!ed.complete()) return count.textContent = "Finish the condition that is still empty to see who matches.";
    const v = ed.value();
    if (filterEmpty(v)) return count.textContent = "Everyone";
    count.textContent = "Counting…";
    try { const n = (await api("segments/count", { filter: v, opted_in_only: !!opts.optedInOnly })).count || 0; count.textContent = n === 1 ? "1 person matches." : n + " people match."; err.replaceChildren(); }
    catch (e) { count.textContent = ""; err.replaceChildren(note(e.message, "bad")); }
  }
  recount();
  const saved = h("div");
  async function drawSaved() {
    try {
      const segs = (await api("segments/list")).segments || [];
      saved.replaceChildren(h("div", { class: "sect" }, "Saved segments"), segs.length ? segs.map(s => h("div", { class: "row seg" },
        h("span", { class: "grow" }, h("b", null, s.name), h("span", { class: "mute small" }, " · " + (s.size ?? s.count ?? "") + " " + describeFilter(s.filter, defs))),
        btn("Use", () => { d.close(); d.remove(); resolve(s.filter); }, "small"),
        btn("Delete", async () => { if (await confirmIt("Delete segment?", `Delete “${s.name}”? Contacts and their tags are not affected.`, "Delete", "danger") && await act("segments/delete", { segment_id: s.id })) drawSaved(); }, "small ghost"))) :
        h("p", { class: "mute small" }, "No segments yet. Build a filter and choose Save as segment."));
    } catch (e) { saved.replaceChildren(); }
  }
  if (opts.segments !== false) drawSaved();
  let d, resolve;
  const result = new Promise(r => resolve = r);
  const body = h("div", null, h("p", { class: "mute" }, "Narrow the list to the people you mean. Nothing here changes anyone."), ed.node, count, err, saved);
  d = h("dialog", { class: "wide" }, h("div", { class: "head" }, opts.title || "Filter people"), h("div", { class: "body" }, body), h("div", { class: "foot" },
    btn("Save as segment", async () => {
      if (!ed.complete() || filterEmpty(ed.value())) return err.replaceChildren(note("Build a filter first.", "bad"));
      const v = await form("Name this segment", [{ key: "name", label: "Name", required: true }], "Save");
      if (v && await act("segments/save", { name: v.name, filter: ed.value() }, `Saved the segment “${v.name}”.`)) drawSaved();
    }, "ghost"), h("span", { class: "grow" }),
    btn("Clear", () => ed.clear(), "ghost"), btn("Cancel", () => { d.close(); d.remove(); resolve(null); }),
    btn(opts.ok || "Apply", () => { if (!ed.complete()) return err.replaceChildren(note("Finish the condition that is still empty to see who matches.", "bad")); d.close(); d.remove(); resolve(ed.value()); }, "primary")));
  d.addEventListener("cancel", e => { e.preventDefault(); d.close(); d.remove(); resolve(null); });
  document.body.append(d); d.showModal();
  return result;
}

// ═════════════ media inside a chat (route media/get), as thread.MediaBlock ═════════════
const mediaCache = new Map();
async function mediaBytes(m, maxBytes) {
  if (mediaCache.has(m.id)) return mediaCache.get(m.id);
  const r = await api("media/get", { asset_id: m.id, max_bytes: maxBytes || null, _timeout: 90 });
  if (!r.data) return null;
  const bin = atob(r.data), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  const blob = new Blob([u], { type: (r.asset || {}).mime_type || m.mime_type || "application/octet-stream" });
  mediaCache.set(m.id, blob); return blob;
}
const KIND_NAME = { image: "Picture", video: "Video", audio: "Voice note", document: "Document", sticker: "Sticker" };
const KIND_GLYPH = { image: "🖼", video: "🎬", audio: "🎤", document: "📄", sticker: "🙂" };
const sizeText = n => !n ? "" : n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(0) + " KB" : (n / 1048576).toFixed(1) + " MB";
function mediaBlock(m) {
  const kind = m.kind || "document";
  if (!m.ready || !m.id) return h("div", { class: "mtile" }, h("span", { class: "mglyph" }, iconed(KIND_GLYPH[kind] || "📄")), h("div", null, h("b", null, KIND_NAME[kind] || "File"), h("small", null, "Fetching the file…")));
  const fail = e => toast("Couldn't open the file: " + (e.message || "it is too big to open from here."), true);
  const save = async () => { try { const b = await mediaBytes(m); if (!b) throw new Error("That file is too big to download from here."); const a = h("a", { href: URL.createObjectURL(b), download: m.filename || "file" }); document.body.append(a); a.click(); a.remove(); } catch (e) { fail(e); } };
  const open = async () => { try { const b = await mediaBytes(m); if (!b) throw new Error("That file is too big to open from here."); window.open(URL.createObjectURL(b), "_blank", "noopener"); } catch (e) { fail(e); } };
  if (kind === "image" && (m.size || 0) <= 3 * 1048576) {
    const img = h("img", { class: "mpic", alt: m.filename || "Picture", title: "Click to open", onclick: async () => {
      try { const b = await mediaBytes(m); if (!b) throw new Error("That picture is too big to open from here.");
            await modal(m.filename || "Picture", h("div", { style: "text-align:center" }, h("img", { src: URL.createObjectURL(b), style: "max-width:100%;max-height:70vh" }), h("p", { class: "mute small" }, sizeText(m.size))),
              [["Save a copy", () => { save(); }], ["Close", null, "primary"]]); } catch (e) { fail(e); } } });
    mediaBytes(m, 3 * 1048576).then(b => { if (b) img.src = URL.createObjectURL(b); }).catch(() => {});
    return h("div", { class: "mpicbox" }, img);
  }
  if ((kind === "audio" || kind === "video") && (m.size || 0) <= 16 * 1048576) {
    const el = h(kind, { controls: true, preload: "none", class: kind === "video" ? "mpic" : "maudio" });
    el.addEventListener("play", async function once() { el.removeEventListener("play", once); try { const b = await mediaBytes(m); if (b) { el.src = URL.createObjectURL(b); el.play(); } } catch (e) { fail(e); } });
    return h("div", null, el, h("div", { class: "row end" }, btn("Save a copy", save, "ghost small")));
  }
  return h("div", { class: "mtile" }, h("span", { class: "mglyph" }, iconed(KIND_GLYPH[kind] || "📄")),
    h("div", { class: "grow", style: "min-width:0" }, h("b", { class: "ell", title: m.filename || "" }, m.filename || KIND_NAME[kind] || "File"), h("small", null, (KIND_NAME[kind] || "File") + (m.size ? " · " + sizeText(m.size) : ""))),
    h("div", { class: "mact" }, btn("Save a copy", save, "ghost small"), btn("Open", open, "small")));
}
// the words of an approved template as the customer read them
function templateText(components) {
  const out = { HEADER: "", BODY: "", FOOTER: "" };
  for (const c of components || []) { const k = String(c.type || "").toUpperCase(); if (k in out && !(k === "HEADER" && String(c.format || "TEXT").toUpperCase() !== "TEXT")) out[k] = (c.text || "").trim(); }
  return ["HEADER", "BODY", "FOOTER"].map(k => out[k]).filter(Boolean).join("\n\n");
}
const TICKS = { sending: ["🕓", "Sending…", ""], sent: ["✓", "Sent", ""], delivered: ["✓✓", "Delivered", ""], read: ["✓✓", "Read", "read"] };

// ═════════════ the Inbox ═════════════
const INBOX_STATE_CHOICES = [["", "All chats"], ["requesting", "Needs a person"], ["mine", "Mine"], ["unassigned", "Unassigned"], ["bot", "With the bot"],
  ["intervened", "With an agent"], ["closed", "Resolved"], ["unread", "Unread"]];
const IB = { view: "live", state: "", search: "", filter: {}, rows: [], counts: {}, cur: null, agents: [], me: "", canned: [], templates: {}, announced: null,
             defs: null, tags: [], cursor: "", listening: false, pending: [], stamp: {}, railOpen: true, inflight: 0, sig: null, msgs: [], drafts: {},
             ...(() => { try { const s = JSON.parse(localStorage.getItem("wa-inbox") || "{}"); return { view: s.view === "history" ? "history" : "live", state: String(s.state || "") }; } catch (e) { return {}; } })() };
const QUICK_STATES = [["", "All"], ["requesting", "Needs you"], ["mine", "Mine"], ["unassigned", "Unassigned"]];      // one press; the other states stay in the drop-down
const EMOJI = [..."😀😊😂😍🤝👍👌🙏👏🎉🔥✅❌⭐❤️💐🎁📞📍📅⏰💰🧾📦🚚🏠🛠️💡👋🙂😅🤔😢"].filter(c => c !== "\uFE0F");

PAGES.inbox = {
  title: "Inbox",
  async render(root, args) {
    if (args.conversation_id) IB.cur = { id: args.conversation_id };
    const gen = (IB.gen = (IB.gen || 0) + 1), alive = () => IB.gen === gen && current === "inbox";
    // ── the list card ──
    const setState = k => { IB.state = k; fillStates(); loadList(); }, quick = h("div", { class: "quick", role: "group", "aria-label": "Show chats that are" });
    const stateSel = h("select", { class: "grow", "aria-label": "Other chats", onchange: () => setState(stateSel.value) });
    const fillStates = () => {
      quick.replaceChildren(...QUICK_STATES.map(([k, l]) => { const n = IB.counts[k || "all"]; return h("button", { type: "button", class: IB.state === k ? "cur" : "", "aria-pressed": String(IB.state === k), onclick: () => setState(k) }, l, n ? h("small", null, String(n)) : null); }));
      stateSel.replaceChildren(h("option", { value: "" }, "More…"), ...INBOX_STATE_CHOICES.filter(([k]) => !QUICK_STATES.some(q => q[0] === k)).map(([k, l]) => { const n = IB.counts[k || "all"]; return h("option", { value: k }, n != null && k !== "unread" ? `${l}  (${n})` : l); })); stateSel.value = QUICK_STATES.some(q => q[0] === IB.state) ? "" : IB.state;
      try { localStorage.setItem("wa-inbox", JSON.stringify({ view: IB.view, state: IB.state })); } catch (e) { /* only a convenience */ } };
    const filterBtn = btn("⚲ Filters", async () => {
      if (!IB.defs) { const d = await loadDefs(); IB.defs = d.defs; IB.tags = d.tags; }
      const f = await filterDialog(IB.filter, { defs: IB.defs, tags: IB.tags, segments: false, title: "Filter chats" });
      if (f) { IB.filter = f; loadList(); }
    }, "small");
    const search = h("input", { type: "search", class: "search", placeholder: "Search conversations", value: IB.search });
    let st = 0;
    search.oninput = () => { clearTimeout(st); st = setTimeout(() => { IB.search = search.value.trim(); loadList(true); }, 350); };
    search.addEventListener("keydown", e => { if (e.key === "Escape") { search.value = ""; IB.search = ""; loadList(true); } });
    const seg = h("div", { class: "seg2" });
    const drawSeg = () => seg.replaceChildren(...[["live", "Live"], ["history", "History"]].map(([k, l]) => h("button", { type: "button", class: IB.view === k ? "cur" : "", "aria-pressed": String(IB.view === k),
      onclick: () => { IB.view = k; IB.state = ""; IB.counts = {}; drawSeg(); fillStates(); loadList(); } }, l)));
    drawSeg(); fillStates();
    const list = h("div", { class: "clist" }), status = h("div", { class: "lstatus" });
    const listCard = h("div", { class: "icard listcard" }, h("div", { class: "row listtop" }, seg, btn("+ New chat", newChat, "small")), quick, h("div", { class: "row", style: "flex-wrap:nowrap" }, stateSel, filterBtn), search, list, status);
    // ── the thread card ──
    const threadCard = h("div", { class: "icard threadcard" });
    // ── the profile card ──
    const rail = h("div", { class: "railin" });
    const railCard = h("div", { class: "icard railcard" + (IB.railOpen ? "" : " closed") }, h("button", { type: "button", class: "ghost small pclose", onclick: () => page.classList.remove("drawer") }, iconed("✕ Close")), rail);
    const page = h("div", { class: "inbox3 nochat" + (IB.railOpen ? "" : " norail") }, listCard, threadCard, railCard);
    root.replaceChildren(page);

    async function newChat() {
      const to = await pickPerson("New chat"); if (!to) return;
      if (to.chat) return openChat(to.chat);
      if (to.number) return addPerson("+" + to.number);
      sendTemplate({ id: to.contact.id, name: to.contact.name }, () => loadList());
    }
    // a number nobody has written to yet: the same Add contact window as in Contacts, then the first message
    async function addPerson(number) {
      let id = null, name = "";
      const v = await form("New person", [{ key: "name", label: "Name", placeholder: "Their name" }, { key: "phone", label: "Mobile number, with country code", value: number, required: true },
        { key: "attest_consent", label: "This person agreed to get WhatsApp messages from my business", type: "check" }, { key: "evidence", label: "Where did they agree?", placeholder: "e.g. shop counter, enquiry form" }], "Add and write", async x => {
        if (x.attest_consent && !x.evidence) return { wrong: ["evidence", "Say where they agreed — it is kept as your record if anyone asks."] };
        const r = await api("contacts/create", { name: x.name, phone: x.phone, email: "", tags: [], attributes: {}, attest_consent: x.attest_consent, evidence: x.attest_consent ? x.evidence : "" });
        id = (r || {}).contact_id; name = x.name || x.phone; return true;
      });
      if (v && id) sendTemplate({ id, name }, () => loadList());
    }
    // side data, once
    api("inbox/agents/list").then(a => { IB.agents = a.agents || []; IB.me = String(a.me || ""); if (IB.cur && IB.cur.contact_id) drawBar(); }).catch(() => { IB.agents = null; });
    api("inbox/canned/list").then(r => IB.canned = r.canned || []).catch(() => {});
    api("templates/list").then(r => { for (const t of r.templates || []) if (t.name && (!IB.templates[t.name] || t.status === "APPROVED")) IB.templates[t.name] = templateText(t.components); }).catch(() => {});

    const params = () => {
      const d = { window: IB.view, limit: 100 };
      if (IB.state && IB.state !== "unread") d.state = IB.state;
      if (IB.search) d.search = IB.search;
      if (!filterEmpty(IB.filter)) d.filter = IB.filter;
      return d;
    };
    const unfiltered = () => !(IB.state || IB.search || !filterEmpty(IB.filter));
    let req = 0;
    async function loadList(silent) {
      const id = ++req;
      if (!silent) { status.textContent = "Loading…"; if (!IB.rows.length) list.replaceChildren(h("div", { class: "skel" }), h("div", { class: "skel" }), h("div", { class: "skel" })); }
      let r;
      try { r = await api("inbox/threads", params()); }
      catch (e) {
        if (id !== req || !alive()) return;
        status.textContent = "Couldn't refresh — " + e.message; status.className = "lstatus bad";
        setConn("offline");
        if (!IB.rows.length) list.replaceChildren(emptyState("💬", "Couldn't load your inbox", e.message));
        return;
      }
      if (id !== req || !alive()) return;
      IB.rows = r.conversations || []; IB.counts = r.counts || {};
      status.className = "lstatus"; status.textContent = "Updated " + clock(new Date().toISOString());
      setConn("live"); fillStates(); drawList(); drawWaiting();
      if (IB.view === "live" && unfiltered()) {
        noteUnread(IB.rows);
      }
      if (IB.cur && IB.cur.id) {
        const fresh = IB.rows.find(x => x.id === IB.cur.id);
        if (fresh) {
          const moved = fresh.status !== IB.cur.status || fresh.assignee_id !== IB.cur.assignee_id;
          const newer = fresh.last_active_at !== IB.stamp[fresh.id];
          IB.cur = fresh;
          if (moved) drawBar();
          if (newer && threadCard.dataset.cid === fresh.id) loadThread(true);
          else if (threadCard.dataset.cid !== fresh.id) openChat(fresh);
        } else if (!threadCard.dataset.cid) openChat({ id: IB.cur.id });
      }
    }
    function drawList() {
      const shown = IB.state === "unread" ? IB.rows.filter(x => readState.isUnread(x)) : IB.rows;
      const pinned = new Set(pins.all()), top = x => pinned.has(x.id) ? 0 : x.status === "requesting" ? 1 : 2, rows = [0, 1, 2].flatMap(n => shown.filter(x => top(x) === n));       // whoever needs a person comes first
      filterBtn.replaceChildren(iconed("⚲ Filters" + (filterEmpty(IB.filter) ? "" : " •")));
      // nothing changed: leave the list, its scroll and the focus alone
      const sig = JSON.stringify([IB.view, IB.state, IB.search, IB.cur && IB.cur.id, rows.map(r => [r.id, r.contact_name, r.last_text, shortTime(r.last_active_at), r.status, r.assignee_name, r.opt_out, readState.isUnread(r), pinned.has(r.id)])]);
      if (sig === list.dataset.sig && list.children.length) return;
      list.dataset.sig = sig;
      const had = list.contains(document.activeElement) && document.activeElement.dataset.id;
      if (!rows.length) {
        const filtered = IB.state || IB.search || !filterEmpty(IB.filter);
        return list.replaceChildren(filtered ? emptyState("🔍", "Nothing matches", "Try a different search or filter.")
          : IB.view === "history" ? emptyState("🕓", "Nothing in History", "Chats that have been quiet for a day, with nobody on them, are kept here.")
          : emptyState("💬", "No conversations yet", "When someone messages your WhatsApp number, the chat appears here."));
      }
      list.replaceChildren(...rows.map(r => {
        const who = r.contact_name || phone(r.contact_phone) || "Unknown", unread = readState.isUnread(r), tag = stateTag(r);
        let text = (r.last_text || "").replace(/\s+/g, " ").trim();
        text = !text ? "No messages yet" : r.last_direction === "out" ? "You: " + text : text;
        const row = h("div", { class: "crow" + (unread ? " unread" : "") + (IB.cur && IB.cur.id === r.id ? " cur" : ""), tabindex: 0, role: "button", "data-id": r.id,
                          onclick: () => openChat(r), onkeydown: e => { if (e.key === "Enter") openChat(r); } },
          avatar(who, 44, r.opt_out), h("div", { class: "cbody" },
            h("div", { class: "cl1" }, h("b", { class: "ell" }, who), pinned.has(r.id) ? h("span", { class: "pinned", title: "Pinned" }, "Pinned") : null, h("span", { class: "ctime" }, shortTime(r.last_active_at))),
            h("div", { class: "cl2" }, tag ? h("span", { class: "ctag " + tag[1] }, tag[0]) : null, h("span", { class: "ell clast" }, text), unread ? h("span", { class: "udot", title: "Unread" }) : null)));
        holdFor(row, n => popMenu(n, chatMenu(r))); return row;
      }));
      if (had) { const n = [...list.children].find(x => x.dataset.id === had); if (n) n.focus({ preventScroll: true }); }
    }

    const redraw = () => { list.dataset.sig = ""; drawList(); };
    const chatMenu = r => [[pins.has(r.id) ? "Unpin" : "Pin to the top", () => { pins.flip(r.id); redraw(); }],
      readState.isUnread(r) ? ["Mark as read", () => { readState.mark(r.id, r.last_active_at || "0"); redraw(); noteUnread(IB.rows); }]
        : ["Mark as unread", () => { if (IB.cur && IB.cur.id === r.id) closeChat(); readState.unread(r.id); redraw(); if (unfiltered()) noteUnread(IB.rows); }]];
    function closeChat() { dropVoice(); IB.cur = null; delete threadCard.dataset.cid; page.classList.remove("showing"); page.classList.add("nochat"); lastArgs = {}; setAddress("#inbox", "replaceState"); drawWaiting(); }

    // nothing open yet: who is waiting, as the desktop's "Who is waiting on WhatsApp?" page
    function drawWaiting() {
      if (threadCard.dataset.cid || IB.view !== "live" || !unfiltered()) { if (!threadCard.dataset.cid) threadCard.replaceChildren(emptyState("💬", "Pick a conversation", "Choose someone on the left to read the chat and reply.")); return; }
      const need = IB.rows.filter(x => x.status === "requesting"), unread = IB.rows.filter(x => readState.isUnread(x) && x.status !== "requesting");
      const line = x => h("button", { type: "button", class: "wline", onclick: () => openChat(x) }, avatar(x.contact_name || phone(x.contact_phone) || "?", 36, x.opt_out),
        h("span", { class: "grow", style: "min-width:0" }, h("b", { class: "ell" }, x.contact_name || phone(x.contact_phone) || "Unknown"), h("span", { class: "ell mute small" }, x.last_text || "No messages yet")), h("span", { class: "ctime" }, shortTime(x.last_active_at)));
      threadCard.replaceChildren(h("div", { class: "waiting" }, h("h2", null, need.length ? (need.length === 1 ? "1 person is waiting for you" : need.length + " people are waiting for you") : "Nobody is waiting for you"),
        h("p", { class: "mute" }, IB.rows.length ? "Open a chat below, or pick anyone on the left." : "When someone messages your WhatsApp number, the chat appears here."),
        h("div", { class: "stats" }, [["Need a person", need.length], ["Unread", IB.rows.filter(x => readState.isUnread(x)).length], ["Live chats", IB.rows.length]].map(([l, n]) => h("div", { class: "stat" }, h("span", null, l), h("b", null, n)))),
        need.length ? [h("div", { class: "sect" }, "Need a person"), ...need.slice(0, 6).map(line)] : null, unread.length ? [h("div", { class: "sect" }, "Unread"), ...unread.slice(0, 6).map(line)] : null));
    }

    // ── one chat ──
    function openChat(r) {
      const opening = !page.classList.contains("showing"); dropVoice();          // a voice note never goes to the next person
      IB.cur = r; IB.sig = null; IB.pending = []; attached = null;          // a file picked for one person never goes to the next
      lastArgs = { conversation_id: r.id }; setAddress(addressOf("inbox", lastArgs), opening && matchMedia("(max-width: 760px), (max-width: 950px) and (max-height: 480px)").matches ? "pushState" : "replaceState");      // on a phone, Back closes the chat
      threadCard.dataset.cid = r.id;
      list.querySelectorAll(".crow").forEach(n => n.classList.toggle("cur", n.dataset.id === r.id));
      page.classList.add("showing"); page.classList.remove("nochat");
      const who = r.contact_name || phone(r.contact_phone) || "Unknown";
      const head = h("div", { class: "thead" },
        btn("‹", () => { page.classList.remove("showing"); lastArgs = {}; setAddress("#inbox", "replaceState"); }, "ghost icon backbtn"),
        avatar(who, 40, r.opt_out), h("div", { class: "grow", style: "min-width:0" }, h("div", { class: "tname ell" }, who), h("div", { class: "tsub" }, h("span", { class: r.contact_name ? "num" : "" }, phone(r.contact_phone)), h("span", { class: "pill", id: "winPill", hidden: true }))),
        h("div", { class: "tacts" },
          h("button", { type: "button", class: "small", id: "tplBtn", hidden: true, onclick: () => sendTemplate({ id: r.contact_id, name: r.contact_name }, () => { loadList(true); loadThread(true); loadProfile(); }) }, "Send a template"),
          h("button", { type: "button", class: "ghost icon", title: "Show or hide contact details", onclick: toggleRail }, iconed("👤")),
          h("button", { type: "button", class: "ghost icon", id: "chatMore", title: "More", "aria-haspopup": "true", onclick: e => popMenu(e.currentTarget, [["🔍 Find in this chat", () => findInChat(threadCard)], ...chatMenu(IB.cur)]) }, "⋮")));
      const bar = h("div", { class: "tbar", id: "tbar" });
      const box = h("div", { class: "tmsgs", id: "tmsgs" }, h("p", { class: "tnote" }, "Loading…"));
      const banner = h("div", { class: "banner", id: "banner", hidden: true });
      threadCard.replaceChildren(head, bar, box, h("div", { class: "tfoot" }, banner, composer()));
      const kept = IB.drafts[r.id], edit = threadCard.querySelector("#cedit"); if (kept) { edit.value = kept; edit.dispatchEvent(new Event("input")); }
      drawBar(); loadThread(); loadProfile();
    }
    function say(text, tone = "warn") { const b = threadCard.querySelector("#banner"); if (!b) return; b.className = "banner " + tone; b.textContent = text; b.hidden = !text; }
    function drawBar() {
      const bar = threadCard.querySelector("#tbar"); if (!bar || !IB.cur) return;
      if (IB.agents === null) return bar.hidden = true;            // a server without the team inbox
      const s = IB.cur.status || "active", owned = s === "intervened" || s === "human_takeover";
      let words = "Not taken", tone = "quiet";
      if (owned) { const o = IB.agents.find(a => String(a.id) === String(IB.cur.assignee_id)); words = "With " + (o && String(o.id) === IB.me ? "you" : (o && o.name) || IB.cur.assignee_name || "a teammate"); tone = "info"; }
      else if (s === "requesting") { words = "Needs a person"; tone = "warn"; }
      else if (s === "closed") { words = "Resolved"; tone = "quiet"; }
      const actb = (label, route, cls = "small", extra = {}) => btn(label, async () => {
        const data = { conversation_id: IB.cur.id, ...extra };
        try { if (!holdDelete(route, data)) await api(route, data); await refreshChat(); } catch (e) { say(e.message, "bad"); }
      }, cls);
      const quiet = IB.cur.window_open === false && (s === "new" || s === "active");
      const btns = [];
      if (quiet) { /* History: nothing to take over */ }
      else if (["new", "active", "requesting"].includes(s)) btns.push(actb("Take over", "inbox/intervene"), actb("Resolve", "inbox/resolve", "ghost"));
      else if (owned) btns.push(actb("Hand back to the bot", "inbox/hand_back"), btn("Transfer…", e => transferMenu(e.currentTarget), "ghost"), actb("Resolve", "inbox/resolve", "ghost"));
      btns.push(btn("🗒 Notes", notesDialog, "ghost"));
      btns.filter(b => b.textContent === "Resolve").forEach(b => b.dataset.do = "resolve");
      bar.replaceChildren(h("span", { class: "pill " + tone }, words), ...btns);
    }
    async function refreshChat() { await loadList(true); const f = IB.rows.find(x => x.id === (IB.cur || {}).id); if (f) IB.cur = f; await loadThread(true); drawBar(); }
    function transferMenu(anchor) {
      const others = (IB.agents || []).filter(a => String(a.id) !== IB.me && a.active !== false);
      if (!others.length) return say("There is nobody else on your team to give it to.", "bad");
      popMenu(anchor, others.map(a => [(a.name || "A teammate") + (a.available === false ? " (away)" : ""), async () => {
        try { await api("inbox/transfer", { conversation_id: IB.cur.id, to_agent_id: a.id }); await refreshChat(); } catch (e) { say(e.message, "bad"); }
      }]));
    }
    async function notesDialog() {
      const cid = IB.cur.id, who = IB.cur.contact_name || phone(IB.cur.contact_phone);
      const listBox = h("div", { class: "notes" }), text = h("textarea", { rows: 3, placeholder: "Write a note for your team", "aria-label": "New note" }), err = h("div");
      const load = async () => { try { const n = (await api("inbox/notes/list", { conversation_id: cid })).notes || [];
        listBox.replaceChildren(...(n.length ? n.map(x => h("div", { class: "notecard" }, h("div", null, x.text || ""), h("small", null, (x.agent || x.author || "Someone") + " · " + shortTime(x.at || x.created_at)))) : [h("p", { class: "mute" }, "No notes yet.")])); }
        catch (e) { err.replaceChildren(note(e.message, "bad")); } };
      load();
      await modal("Notes", h("div", null, h("p", { class: "mute" }, `About ${who}. Only your team sees these.`), listBox, text, err), [["Close", null], ["Add note", async () => {
        const t = text.value.trim(); if (!t) return undefined;
        try { await api("inbox/notes/add", { conversation_id: cid, text: t }); text.value = ""; load(); } catch (e) { err.replaceChildren(note(e.message, "bad")); }
        return undefined;
      }, "primary"]]);
    }
    async function loadThread(silent) {
      const cid = IB.cur && IB.cur.id; if (!cid) return;
      let r;
      try { r = await api("inbox/thread", { conversation_id: cid, limit: 300 }); }
      catch (e) { const b = threadCard.querySelector("#tmsgs"); if (b && !silent) b.replaceChildren(h("p", { class: "tnote bad" }, "Couldn't load this conversation.\n" + e.message)); return; }
      if (!IB.cur || IB.cur.id !== cid || !alive()) return;
      if (silent && IB.inflight) return;                    // a send is on its way: don't redraw under it
      if (r.conversation && r.conversation.id) IB.cur = { ...IB.cur, ...r.conversation, last_active_at: IB.cur.last_active_at || r.conversation.last_active_at };
      IB.stamp[cid] = IB.cur.last_active_at;
      IB.msgs = r.messages || [];
      drawMessages(IB.msgs);
      readState.mark(cid, IB.cur.last_active_at || "");
      drawList();
      if (IB.view === "live" && unfiltered()) setUnread(IB.rows.filter(x => readState.isUnread(x)).length);
      updateWindow(IB.msgs);
      if (!silent) drawBar();
    }
    function drawMessages(msgs) {
      const box = threadCard.querySelector("#tmsgs"); if (!box) return;
      const sig = JSON.stringify(msgs.map(m => [m.created_at, m.text, m.status, (m.media || {}).id, (m.media || {}).ready])) + IB.pending.length;
      if (sig === IB.sig) return;
      const stick = IB.sig === null || box.scrollHeight - box.scrollTop - box.clientHeight < 60;
      IB.sig = sig;
      const all = [...msgs, ...IB.pending.filter(p => p.status === "failed" || p.status === "sending")];
      if (!all.length) return box.replaceChildren(h("p", { class: "tnote" }, "No messages yet — say hello."));
      const out = [];
      let prevD = null, prevDir = null;
      all.forEach((m, i) => {
        const d = parseTs(m.created_at) || new Date(), outb = m.direction === "out";
        const newDay = !prevD || d.toDateString() !== prevD.toDateString();
        if (newDay) out.push(h("div", { class: "daychip" }, dayLabel(d)));
        const grouped = !newDay && prevDir === outb && d - prevD <= 18e4;
        const nx = all[i + 1], nd = nx && (parseTs(nx.created_at) || new Date());
        const tail = !(nx && (nx.direction === "out") === outb && nd.toDateString() === d.toDateString() && nd - d <= 18e4);
        out.push(bubble(m, outb, tail, outb && !grouped ? (String(m.sender || "").toLowerCase() === "bot" ? "Auto-reply" : (m.sender || "")) : ""));
        prevD = d; prevDir = outb;
      });
      box.replaceChildren(...out);
      if (stick) box.scrollTop = box.scrollHeight;
    }
    function bubble(m, outb, tail, caption) {
      const b = h("div", { class: "bub " + (outb ? "out" : "in") + (tail ? " tail" : "") });
      if (caption) b.append(h("div", { class: "bcap" }, caption));
      if (m.media && (m.media.id || m.media.wa_id)) b.append(mediaBlock(m.media));
      let text = m.text || "";
      if (m.media) text = text.replace(/^\[(image|video|audio|document|sticker)\]\s*/, "");
      const tpl = text.match(/^\[template\]\s*(\S.*)$/);
      if (tpl && IB.templates[tpl[1].trim()]) text = IB.templates[tpl[1].trim()];
      else if (tpl) { b.append(h("div", { class: "bkind" }, "TEMPLATE MESSAGE")); text = tpl[1].trim().replace(/_/g, " "); text = text[0].toUpperCase() + text.slice(1); }
      if (m.msg_type === "reaction") b.append(h("div", { class: "btext mute" }, "Reacted " + text));
      else if (m.msg_type === "location") b.append(h("a", { class: "btext", target: "_blank", rel: "noopener noreferrer", href: "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(text) }, "Location: " + text));
      else if (text || !m.media) b.append(h("div", { class: "btext" }, ...waText(text)));
      if (m.msg_type !== "reaction" && m.status !== "failed") {
        const menu = n => popMenu(n, [text ? ["⧉ Copy", () => navigator.clipboard.writeText(text).then(() => toast("Copied."), () => toast("This browser did not allow copying.", true))] : null, !tpl && (text || (m.media && m.media.ready)) ? ["↗ Forward", () => forwardMessage(m, text)] : null].filter(Boolean));
        holdFor(b, menu); b.append(h("button", { type: "button", class: "bmore", tabindex: -1, title: "Copy or forward", onclick: e => menu(e.currentTarget) }, "⌄"));
      }
      const meta = h("div", { class: "bmeta" });
      if (m.status === "failed" || m.error) {
        meta.append(h("button", { type: "button", class: "retry", title: "It didn't send. Click to try again.", onclick: () => retry(m) }, "Failed · Retry"));
        if (m.error) meta.title = typeof m.error === "string" ? m.error : (m.error.message || "");
      } else {
        meta.append(clock(m.created_at));
        if (outb) { const [g, tip, cls] = TICKS[m.status || "sent"] || TICKS.sent; meta.append(h("span", { class: "ticks " + cls, title: tip }, iconed(g))); }
      }
      b.append(meta);
      return b;
    }
    function updateWindow(msgs) {
      const pill_ = threadCard.querySelector("#winPill"), tpl = threadCard.querySelector("#tplBtn"); if (!pill_) return;
      const left = windowLeft(msgs), opted = !!IB.cur.opt_out, open = left != null && left > 0;
      pill_.hidden = false;
      if (left == null) { pill_.textContent = "Template only"; pill_.className = "pill"; }
      else if (open) { pill_.replaceChildren(h("span", { class: "long" }, "Reply window · "), humanDelta(left) + " left"); pill_.className = "pill good"; }
      else { pill_.textContent = "Window closed"; pill_.className = "pill warn"; }
      tpl.hidden = opted || open;
      if (opted) { say("This contact opted out. Replies are turned off — you can change that in the contact details.", "bad"); setComposer(false, "Opted out — messaging is turned off"); }
      else if (!open) { say("It's been over 24 hours since they wrote, so WhatsApp only delivers an approved template. Use Send a template to start the chat again.", "warn"); setComposer(false, "Window closed — send a template to reach them"); }
      else { say(""); setComposer(true, "Type a message"); }
    }
    // ── the composer: grows to five lines, Enter sends, Shift+Enter a new line; a file from the library or a new one ──
    let attached = null;
    function composer() {
      const edit = h("textarea", { id: "cedit", rows: 1, placeholder: "Type a message", title: "Enter sends the message. Shift+Enter starts a new line.", maxlength: 4096 });
      const chip = h("div", { class: "achip", id: "achip", hidden: true });
      const hint = h("div", { class: "qhint", id: "qhint" });
      const grow = () => { IB.drafts[IB.cur.id] = edit.value; ready(); edit.style.height = "auto"; edit.style.height = Math.min(edit.scrollHeight, 5 * 21 + 14) + "px"; };
      edit.addEventListener("input", () => {
        grow();
        const m = edit.value.match(/^\/(\w*)$/);
        hint.replaceChildren(...(m ? IB.canned.filter(q => q.shortcut.startsWith(m[1])).slice(0, 8).map(q => h("button", { type: "button", onclick: () => pickCanned(q) },
          h("b", null, "/" + q.shortcut), " ", h("span", { class: "mute" }, (q.body || q.asset_name || "").slice(0, 60)))) : []));
      });
      edit.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } });
      const quick = at => popMenu(at, IB.canned.length
        ? IB.canned.map(q => ["/" + q.shortcut + "   " + (q.body || q.asset_name || "").replace(/\s+/g, " ").slice(0, 60), () => pickCanned(q)])
        : [["No quick replies yet — add them in Settings", null]]);
      const quickBtn = h("button", { type: "button", class: "ghost icon", id: "quickBtn", title: "Quick replies", onclick: e => quick(e.currentTarget) }, iconed("✦"));
      const smile = h("button", { type: "button", class: "ghost icon", id: "smile", title: "Emoji", onclick: e => { popMenu(e.currentTarget, EMOJI.map(c => [c, () => { edit.setRangeText(c, edit.selectionStart, edit.selectionEnd, "end"); edit.dispatchEvent(new Event("input")); edit.focus(); }])); document.querySelector(".popmenu").classList.add("emoji"); } }, iconed("🙂"));
      // a picture pasted, or a file dropped on the chat: upload it and show it as a chip, nothing is sent yet
      const take = async raw => { const cid = IB.cur.id; if (!raw || edit.disabled) return; const f = await fitPicture(raw); if (f.size > 16e6) return toast("A file can be 16 MB at most.", true); toast("Uploading…");
        try { const r = await api("media/upload", { filename: f.name || "picture.png", mime: f.type, data: await fileB64(f), _timeout: 120 }); if (IB.cur.id !== cid) return; attached = r.asset || r; showChip(); edit.focus(); toast("Ready to send."); } catch (e) { toast(e.message, true); } };
      edit.addEventListener("paste", e => { const f = [...e.clipboardData.files][0]; if (f) { e.preventDefault(); take(f); } });
      threadCard.ondragover = e => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); threadCard.classList.add("over"); } };
      threadCard.ondragleave = e => { if (!threadCard.contains(e.relatedTarget)) threadCard.classList.remove("over"); };
      threadCard.ondrop = e => { e.preventDefault(); threadCard.classList.remove("over"); take(e.dataTransfer.files[0]); };
      const clip = h("button", { type: "button", class: "ghost icon", id: "clip", title: "Attach a photo, video or document", "aria-haspopup": "true", onclick: e => { const cid = IB.cur.id; popMenu(e.currentTarget, [["🖼 Photo or video", () => chooseFile("image/jpeg,image/png,video/mp4,video/3gpp", take)],
        matchMedia("(pointer: coarse)").matches ? ["📷 Take a photo", () => chooseFile("image/*", take, true)] : null, ["📄 Document", () => chooseFile(".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt", take)],
        ["✦ Quick replies", () => quick(clip)], ["⊞ From your saved files", async () => { const a = await pickMedia(); if (a && IB.cur.id === cid) { attached = a; showChip(); edit.focus(); } }]].filter(Boolean)); } }, iconed("📎"));
      const send = h("button", { type: "button", class: "primary plain idle", id: "csend", onclick: submit }, "Send");
      const mic = h("button", { type: "button", class: "ghost icon", id: "mic", title: "Record a voice note", onclick: () => { const cid = IB.cur.id; recordVoice(box, a => { if (!IB.cur || IB.cur.id !== cid) return toast("The voice note was not sent, because you opened another chat.", true);
        sendOne({ direction: "out", sender: "You", text: "[audio]", created_at: new Date().toISOString(), status: "sending", client_ref: "web-" + Date.now() + Math.random().toString(36).slice(2, 6), media: { ...a, ready: true }, _asset: a, _caption: "" }); }); } }, iconed("🎤"));
      const box = h("div", { class: "composer empty" }, quickBtn, clip, smile, edit, mic, send);
      return h("div", null, hint, chip, box);
    }
    function ready() { const s = threadCard.querySelector("#csend"), t = threadCard.querySelector("#cedit"); if (s) { const idle = !attached && !t.value.trim(); s.classList.toggle("idle", idle); s.closest(".composer").classList.toggle("empty", idle); } }
    function showChip() {
      const chip = threadCard.querySelector("#achip"), edit = threadCard.querySelector("#cedit"); if (!chip) return;
      ready();
      chip.hidden = !attached;
      chip.replaceChildren(...(attached ? [h("span", null, iconed(KIND_GLYPH[attached.kind] || "📄"), " " + (attached.filename || "File") + (attached.size ? " · " + sizeText(attached.size) : "")),
        h("button", { type: "button", class: "ghost icon", title: "Remove the attachment", onclick: () => { attached = null; showChip(); } }, iconed("✕"))] : []));
      edit.placeholder = attached ? "Add a caption (optional)" : edit.dataset.ph || "Type a message";
    }
    function setComposer(on, placeholder) {
      const edit = threadCard.querySelector("#cedit"); if (!edit) return;
      edit.disabled = !on; edit.dataset.ph = placeholder; if (!attached) edit.placeholder = placeholder;
      for (const id of ["#clip", "#mic"]) threadCard.querySelector(id).disabled = !on; threadCard.querySelector("#smile").disabled = !on; threadCard.querySelector("#csend").disabled = !on;
    }
    async function pickCanned(q) {
      const edit = threadCard.querySelector("#cedit"); threadCard.querySelector("#qhint").replaceChildren();
      let x = null; try { x = await api("inbox/canned/expand", { shortcut: q.shortcut, contact_id: IB.cur.contact_id || "" }); } catch (e) { /* the plain words */ }
      if (x && x.asset) { attached = x.asset; showChip(); }
      edit.value = edit.value.replace(/^\/\w*$/, "") + ((x && x.text) || q.body || ""); edit.dispatchEvent(new Event("input")); edit.focus();
    }
    async function submit() {
      const edit = threadCard.querySelector("#cedit"); if (!edit || edit.disabled) return;
      const text = edit.value.trim();
      if (!text && !attached) return;
      const a = attached; attached = null; edit.value = ""; delete IB.drafts[IB.cur.id]; edit.style.height = ""; showChip();
      sendOne({ direction: "out", sender: "You", text: a ? (`[${a.kind || "file"}] ` + text).trim() : text, created_at: new Date().toISOString(), status: "sending",
                client_ref: "web-" + Date.now() + Math.random().toString(36).slice(2, 6), media: a ? { ...a, ready: true } : null, _asset: a, _caption: text });
    }
    async function sendOne(p) {
      const cid = IB.cur.id;
      if (!IB.pending.includes(p)) IB.pending.push(p);
      p.status = "sending"; IB.inflight++; drawMessages(IB.msgs);
      try {
        if (p._asset) await api("messages/send_media", { conversation_id: cid, asset_id: p._asset.id, caption: p._caption, client_ref: p.client_ref });
        else await api("messages/send_text", { conversation_id: cid, text: p.text, client_ref: p.client_ref });
        p.status = "sent";
        const row = IB.rows.find(x => x.id === cid);
        if (row) { row.last_text = p.text; row.last_direction = "out"; row.last_active_at = new Date().toISOString(); readState.mark(cid, row.last_active_at); IB.rows.sort((x, y) => (y.last_active_at || "") > (x.last_active_at || "") ? 1 : -1); drawList(); }
        setTimeout(() => { IB.pending = IB.pending.filter(x => x !== p); if (IB.cur && IB.cur.id === cid && !IB.inflight) { IB.sig = null; loadList(true); loadThread(true); } }, 1800);
      } catch (e) { p.status = "failed"; say("Couldn't send: " + e.message, "bad"); }
      IB.inflight = Math.max(0, IB.inflight - 1); IB.sig = null; drawMessages(IB.msgs);
    }
    function retry(m) { const p = IB.pending.find(x => x === m || x.client_ref === m.client_ref); say(""); if (p) sendOne(p); }

    // ── the profile beside the chat ──
    function loadProfile() { if (IB.cur && IB.cur.contact_id) profilePanel(rail, IB.cur.contact_id, { hint: IB.cur, changed: () => loadList(true), allowDelete: false,
      sendTemplate: c => sendTemplate({ id: c.id, name: c.name }, () => { loadList(true); loadThread(true); loadProfile(); }) }); }
    function toggleRail() {         // wide: the profile beside the chat; narrow: a drawer over it, closed unless asked for
      if (innerWidth <= 1000) return page.classList.toggle("drawer");
      IB.railOpen = !IB.railOpen; page.classList.toggle("norail", !IB.railOpen);
    }
    if (!IB.cur || !IB.cur.contact_id) rail.replaceChildren(h("div", { class: "pempty" }, "Select someone to see their details."));
    drawWaiting();

    // ── staying current: a live question to the service, and a quiet look-again every 15 s as a safety net ──
    async function listen() {
      if (IB.listening || !alive()) return;
      IB.listening = true; let fails = 0;
      while (alive()) {
        try { const r = await api("inbox/changes", { cursor: IB.cursor, wait: 12, _timeout: 30 }); fails = 0; IB.cursor = String(r.cursor || IB.cursor);
              if (r.changed && alive()) { await loadList(true); if (IB.cur && !IB.inflight) { IB.stamp[IB.cur.id] = null; loadThread(true); } } }
        catch (e) { fails++; await new Promise(ok => setTimeout(ok, Math.min(fails, 6) * 5000)); }
      }
      IB.listening = false;
    }
    await loadList();
    if (IB.cur && IB.cur.id && threadCard.dataset.cid !== IB.cur.id) openChat(IB.rows.find(x => x.id === IB.cur.id) || IB.cur);
    window.pollTimer = setInterval(() => { if (!document.hidden && alive()) loadList(true); }, 15000);
    listen();
    if ("Notification" in window && Notification.permission === "default" && notifyPrefs().toast) document.addEventListener("click", () => Notification.requestPermission().catch(() => {}), { once: true });
  },
};

// a small menu under a button: items = [[label, fn|null], ...]
function popMenu(anchor, items) {
  document.querySelectorAll(".popmenu").forEach(n => n.remove());
  const r = anchor.getBoundingClientRect();
  const m = h("div", { class: "popmenu", style: `left:${Math.min(r.left, innerWidth - 320)}px;top:${r.bottom + 4}px` },
    items.map(([label, fn]) => h("button", { type: "button", disabled: !fn, onclick: () => { m.remove(); if (fn) fn(); } }, iconed(label))));
  document.body.append(m); m.style.left = Math.max(8, Math.min(r.left, innerWidth - m.offsetWidth - 8)) + "px";
  if (r.bottom + m.offsetHeight > innerHeight) m.style.top = Math.max(8, r.top - m.offsetHeight - 4) + "px";
  setTimeout(() => document.addEventListener("click", function off(e) { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off); } }), 0);
}
// the media library, to pick a file (or upload a new one) for a chat. -> asset or null
async function pickMedia() {
  let assets = [];
  try { assets = (await api("media/list", { limit: 100 })).assets || []; } catch (e) { /* upload still works */ }
  const up = h("input", { type: "file", accept: "image/*,video/*,audio/*,application/pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv" });
  const grid = h("div", { class: "mgrid" });
  let chosen = null;
  const draw = () => grid.replaceChildren(...(assets.length ? assets.map(a => h("button", { type: "button", class: "mitem" + (chosen === a ? " cur" : ""), onclick: () => { chosen = a; draw(); } },
    h("span", { class: "mglyph" }, iconed(KIND_GLYPH[a.kind] || "📄")), h("span", { class: "ell" }, a.filename || a.name || "File"), h("small", { class: "mute" }, sizeText(a.size)))) : [h("p", { class: "mute" }, "Your media library is empty. Upload a file.")]));
  draw();
  return modal("Attach a file", h("div", null, h("label", { class: "f" }, h("span", null, "Upload a new file (16 MB at most)"), up), h("div", { class: "sect" }, "Or pick from your media library"), grid),
    [["Cancel", null], ["Attach", async () => {
      const f = up.files[0];
      if (f) {
        if (f.size > 16e6) { toast("A file can be 16 MB at most.", true); return undefined; }
        try { const r = await api("media/upload", { filename: f.name, mime: f.type, data: await fileB64(f), _timeout: 120 }); return r.asset || r; }
        catch (e) { toast(e.message, true); return undefined; }
      }
      return chosen || undefined;
    }, "primary"]]);
}

// ═════════════ the chat profile, as profile_panel.py (Inbox and Contacts) ═════════════
function journeyWords(e) {
  const k = e.kind, d = e.detail || {};
  return ({ created: "Added to your contacts" + (d.source ? " · " + d.source : ""), updated: "Details updated", tag_added: "Tag added: " + (d.tags || []).join(", "),
    tag_removed: "Tag removed: " + (d.tags || []).join(", "), attribute_set: `${d.key} set to ${d.value}`, blocked: "Blocked", unblocked: "Unblocked",
    opt_in: "Agreed to get messages", opt_out: "Opted out of messages", campaign_sent: `Got the campaign “${d.campaign}”`, chat_requested: "Asked for a person",
    chat_intervened: "A teammate took over the chat", chat_transferred: "Chat given to another teammate", chat_resolved: "Chat resolved",
    chat_assigned: "Chat assigned to a teammate", chat_reopened: "Chat reopened", chat_note: "A note was added" })[k] || String(k || "").replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
}
async function profilePanel(root, contactId, opts = {}) {
  root.dataset.cid = contactId;
  const st = { c: opts.hint ? { id: contactId, name: opts.hint.contact_name || opts.hint.name, phone: opts.hint.contact_phone || opts.hint.phone, tags: opts.hint.tags || [] } : null,
               journey: [], more: false, err: "", tagNames: [] };
  const draw = () => {
    if (root.dataset.cid !== contactId) return;
    const c = st.c;
    if (!c) return root.replaceChildren(h("div", { class: "pempty" }, st.err || "Loading…"));
    const who = c.name || phone(c.phone) || "Unknown";
    const box = (title, ...kids) => h("div", { class: "pbox" }, h("div", { class: "sect" }, title), ...kids);
    const kv = (k, v) => v ? h("div", { class: "kvr" }, h("span", null, k), h("b", { class: "ell", title: String(v) }, String(v))) : null;
    const pills = [c.opted_out ? pill("Opted out", "warn") : c.opted_in ? pill("Opted in", "good") : pill("Not asked yet")];
    if (c.blocked) pills.push(pill("Blocked", "bad"));
    if (c.window_open !== undefined) pills.push(c.window_open ? pill("Window open", "good") : pill("Window closed"));
    const state = { active: "With the bot", requesting: "Needs a person", intervened: "With an agent", human_takeover: "With an agent", closed: "Resolved" }[c.state || ""];
    if (state) pills.push(pill(state, c.state === "requesting" ? "info" : ""));
    const tagIn = h("input", { placeholder: "Add a tag and press Enter", list: "ptags-" + contactId, onkeydown: e => { if (e.key === "Enter") { const t = tagIn.value.trim(); tagIn.value = "";
      if (t && !(c.tags || []).some(x => x.toLowerCase() === t.toLowerCase())) setTags([t], []); } } });
    const shown = st.more ? st.journey : st.journey.slice(0, 8);
    root.replaceChildren(h("div", { class: "prof" },
      h("div", { class: "phead" }, avatar(who, 68, c.opted_out), h("div", { class: "pname" }, who),
        c.phone ? h("div", { class: "row center" }, h("span", { class: "mute" }, String(c.phone).startsWith("*") ? c.phone : phone(c.phone)),
          String(c.phone).startsWith("*") ? null : h("button", { type: "button", class: "ghost icon", title: "Copy number", onclick: () => { navigator.clipboard.writeText(c.phone); toast("Copied."); } }, iconed("⧉"))) : null,
        h("div", { class: "row center" }, pills),
        h("div", { class: "row center" }, btn("Edit", () => editContact(c, reload), "small"), btn("Send a template", () => (opts.sendTemplate || (x => sendTemplate({ id: x.id, name: x.name }, reload)))(c), "small"),
          btn("New order", () => go("shop", { sub: "orders", contact: { id: c.id, name: c.name, phone: c.phone } }), "small"),
          btn("Send a form…", () => go("forms", { contact: { id: c.id, name: c.name, phone: c.phone } }), "small"))),
      st.err ? note(st.err, "bad") : null,
      box("Details", kv("Email", c.email), kv("Company", c.company), kv("Source", capital(c.source)), kv("First message", c.first_msg_tag),
        kv("Last wrote", c.last_seen ? shortTime(c.last_seen) : "Never"), kv("Added", shortTime(c.created_at))),
      c.counts ? h("div", { class: "pcounts" }, [["Templates sent", "template_messages"], ["Chat messages", "session_messages"], ["Asked for a person", "unresolved_queries"]]
        .map(([l, k]) => h("div", null, h("b", null, String(c.counts[k] || 0)), h("small", null, l)))) : null,
      box("Attributes", ...(Object.keys(c.attrs || {}).length ? Object.entries(c.attrs).sort().map(([k, v]) => kv(k, v)) : [h("p", { class: "mute small" }, "Nothing saved yet. Use Edit to add details such as their city.")])),
      box("Tags", h("div", { class: "row" }, (c.tags || []).map(t => h("span", { class: "tchip" }, t, h("button", { type: "button", title: "Remove tag", onclick: () => setTags([], [t]) }, iconed("✕"))))),
        tagIn, h("datalist", { id: "ptags-" + contactId }, st.tagNames.filter(t => !(c.tags || []).includes(t)).map(t => h("option", { value: t })))),
      (c.campaigns || []).length ? box("Campaigns they got", ...c.campaigns.slice(0, 5).map(x => h("div", { class: "kvr" }, h("b", { class: "ell" }, x.name || ""), h("span", null, shortTime(x.at))))) : null,
      box("Customer journey", ...(st.journey.length ? shown.map(e => h("div", { class: "jrow" }, h("div", null, journeyWords(e)), h("small", null, (e.who ? e.who + " · " : "") + shortTime(e.at))))
        : [h("p", { class: "mute small" }, "Nothing yet.")]), st.journey.length > 8 && !st.more ? btn(`Show all ${st.journey.length}`, () => { st.more = true; draw(); }, "ghost small") : null),
      box("Messaging",
        h("label", { class: "toggle" }, h("span", null, h("b", null, "Opted out of messages"), h("small", null, "Opted-out contacts are skipped by every campaign and can't be written to first.")),
          h("input", { type: "checkbox", role: "switch", checked: !!c.opted_out, onchange: async e => {
            if (!e.target.checked && !await confirmIt("Start messaging again?", "Only do this if they have asked to hear from you again. Messaging someone who opted out can get your number restricted.", "Start again")) return draw();
            change("contacts/consent", { contact_id: c.id, action: e.target.checked ? "opt_out" : "opt_in" }); } })),
        h("label", { class: "toggle" }, h("span", null, h("b", null, "Blocked")), h("input", { type: "checkbox", role: "switch", checked: !!c.blocked, onchange: e => change("contacts/block", { contact_ids: [c.id], blocked: e.target.checked }) })),
        opts.allowDelete !== false ? btn("Delete this contact", async () => {
          if (await confirmIt("Delete this contact", `Delete ${c.name || phone(c.phone)}? Their chats, details and consent history are removed for good.`, "Delete", "danger")
              && await act("contacts/delete", { contact_ids: [c.id] }, "Deleted.")) { root.replaceChildren(h("div", { class: "pempty" }, "Select someone to see their details.")); if (opts.changed) opts.changed(); if (opts.deleted) opts.deleted(c.id); }
        }, "ghost small danger") : null)));
  };
  const reload = () => { profilePanel(root, contactId, { ...opts, hint: null }); if (opts.changed) opts.changed(); };
  const change = async (route, data) => { try { await api(route, data); reload(); } catch (e) { st.err = e.message; draw(); } };
  const setTags = (add, remove) => change("contacts/tags/set", { contact_ids: [contactId], add, remove });
  draw();
  api("contacts/get", { contact_id: contactId }).then(r => { st.c = r.contact || st.c; draw(); }).catch(e => { st.err = e.message; draw(); });
  api("contacts/journey", { contact_id: contactId, limit: 60 }).then(r => { st.journey = r.journey || []; draw(); }).catch(() => {});
  api("tags/list").then(r => { st.tagNames = (r.tags || []).map(t => t.name); }).catch(() => {});
}
// Contacts still calls this name
contactSide = (root, contactId, changed) => profilePanel(root, contactId, { changed });
