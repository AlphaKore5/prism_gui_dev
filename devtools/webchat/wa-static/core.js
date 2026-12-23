// The WhatsApp dashboard on the web: shared pieces. Every word from a customer goes in as text, never as HTML.
"use strict";

// ── talking to the WhatsApp service (the same calls the desktop add-on makes) ──
async function api(route, data = {}) {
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
  try { const r = await api(route, data); if (done) toast(done); return r; }
  catch (e) { toast(e.message, true); }
}

// ── building the page ──
// the screens pass "maybe" parts (cond ? node : null) straight to replaceChildren; skip the empty ones there too, as h() does
const _replace = Element.prototype.replaceChildren;
Element.prototype.replaceChildren = function (...kids) { return _replace.apply(this, kids.flat().filter(k => k != null && k !== false)); };

function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (k in n && typeof v !== "string") n[k] = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) n.append(kid instanceof Node ? kid : String(kid));
  return n;
}
// the red plus means "make something new"; Save, Send and Close are plain
const MAKES = /^(\+|New|Add|Connect|Make|Upload|Start|Import|Create|Ready-made)/;
const btn = (label, onclick, cls = "") => h("button", { class: cls + (/\bprimary\b/.test(cls) && !MAKES.test(label) ? " plain" : ""), onclick, type: "button" }, label);
const pill = (text, kind = "") => h("span", { class: "pill " + kind }, text);
const empty = (text, ...more) => h("div", { class: "empty" }, h("p", null, text), ...more);
const note = (text, kind = "") => h("div", { class: "note " + kind }, text);
const loading = (text = "Loading…") => h("p", { class: "mute" }, text);

let toastTimer = 0;
function toast(text, bad = false) {
  const t = document.getElementById("toast");
  t.textContent = text; t.className = bad ? "bad" : ""; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, bad ? 6000 : 2800);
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
    box.append(h("button", { type: "button", class: key === current ? "cur" : "", onclick: () => onchange(key) }, label));
  return box;
}

// a table: cols = [[label, row => text|Node], ...]
function table(cols, rows, onRow, selected) {
  if (!rows.length) return empty("Nothing here yet.");
  return h("table", { class: "cards" },          // on a phone each row is a card, with the column name beside each value
    h("thead", null, h("tr", null, cols.map(c => h("th", null, c[0])))),
    h("tbody", null, rows.map(r => h("tr", { class: (onRow ? "click " : "") + (selected && selected(r) ? "sel" : ""),
                                             onclick: onRow ? e => { if (!e.target.closest("button,input,a,select")) onRow(r); } : null },
      cols.map(c => { const v = c[1](r); return h("td", { "data-label": c[0] || null, class: c[0] ? null : "acts" }, v == null ? "" : v); })))));
}

// ── dialogs ──
function modal(title, body, buttons) {
  return new Promise(resolve => {
    const d = h("dialog", null, h("div", { class: "head" }, title), h("div", { class: "body" }, body), h("div", { class: "foot" }));
    const close = v => { d.close(); d.remove(); resolve(v); };
    for (const [label, value, cls] of buttons) d.querySelector(".foot").append(btn(label, async () => {
      if (typeof value === "function") { const v = await value(d); if (v !== undefined) close(v); } else close(value);
    }, cls || ""));
    d.addEventListener("cancel", e => { e.preventDefault(); close(null); });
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
    const missing = fields.find(f => f.required && (v[f.key] == null || v[f.key] === "" || (Array.isArray(v[f.key]) && !v[f.key].length)));
    const err = d.querySelector(".err");
    if (missing) { err.replaceChildren(note(missing.label + " is needed.", "bad")); return undefined; }
    if (!save) return v;
    const b = d.querySelector(".foot button:last-child"); b.disabled = true;
    try { const r = await save(v); if (typeof r === "string") { err.replaceChildren(note(r, "bad")); b.disabled = false; return undefined; } return r ?? v; }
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
let PLAN = { features: [] }, current = "";
const ICONS = { inbox: "💬", contacts: "👥", templates: "📝", campaigns: "📣", automations: "🤖", ads: "🎯", shop: "🛍", forms: "📋", analytics: "📊", settings: "⚙️" };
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
function go(tab, args = {}) {
  if (!PAGES[tab]) tab = "inbox";
  current = tab;
  const hash = "#" + tab + (args.section || args.sub ? "/" + (args.section || args.sub) : "");
  if (location.hash !== hash) history.replaceState(null, "", hash);
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("cur", b.dataset.tab === tab));
  document.getElementById("newCampaign").hidden = tab === "campaigns";          // that page has its own
  const tabs = document.getElementById("tabs"), cur = tabs.querySelector(".cur");
  if (cur) tabs.scrollLeft = cur.offsetLeft - tabs.offsetLeft - 40;
  document.getElementById("allTabs").textContent = "☰ " + PAGES[tab].title;
  const main = document.getElementById("main");
  clearInterval(window.pollTimer);
  main.replaceChildren(loading());
  Promise.resolve(PAGES[tab].render(main, args)).catch(e => main.replaceChildren(note(e.message, "bad")));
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
  if (PLAN.label) document.getElementById("plans").textContent = "✧ " + (PLAN.next_plan ? PLAN.label + " · Upgrade" : PLAN.label + " plan");
  const has = f => !f || !PLAN.features || !PLAN.features.length || PLAN.features.includes(f);
  const tabs = document.getElementById("tabs");
  for (const key of ORDER) {
    const p = PAGES[key];
    tabs.append(h("button", { type: "button", "data-tab": key, onclick: () => go(key), title: has(p.feature) ? "" : "Not part of your plan." },
      has(p.feature) ? null : h("i", null, "🔒"), p.title, key === "inbox" ? h("span", { class: "count" }) : null));
  }
  document.getElementById("allTabs").onclick = e => popMenu(e.currentTarget, ORDER.map(k => [(has(PAGES[k].feature) ? "" : "🔒 ") + PAGES[k].title, () => go(k)]));
  document.getElementById("plans").onclick = () => comparePlans();
  document.getElementById("aitools").onclick = () => go("automations", { sub: "agents" });
  document.getElementById("newCampaign").onclick = () => newCampaign();
  const back = document.getElementById("back");
  if (EMBEDDED) { back.hidden = false; back.onclick = () => parent.postMessage({ wa: "back" }, location.origin); }
  const [tab, section] = location.hash.slice(1).split("/");
  go(tab || "inbox", section ? { section, sub: section } : {});
}
