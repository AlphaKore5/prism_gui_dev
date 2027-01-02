// Settings sections and the form editor as the desktop's settings*.py and form_editor.py. Loaded after pages2.js, whose simpler
// versions these replace: attach by ID, coexistence, team hours/rules/e-mail, quick replies with a file, notifications, stores,
// webhooks, Meta conversions, company sign-in, and the reseller ledger.
"use strict";

const setField = (label, input, hint) => h("label", { class: "f" }, h("span", null, label), input, hint ? h("small", null, hint) : null);
const goodNote = (box, text, bad) => box.replaceChildren(text ? note(text, bad ? "bad" : "good") : "");
const planNote = (e, words) => note(((e.detail || {}).reason === "plan_feature") ? words : e.message, "bad");
// a file from the Media Library, as media_lib.AssetField
function assetField(assetId, emptyText, kind) {
  let id = assetId || null;
  const words = h("span", { class: "grow small" }, id ? "File " + id : emptyText);
  if (id) api("media/list").then(r => { const a = (r.assets || []).find(x => x.id === id); if (a) words.textContent = a.filename || a.id; }).catch(() => {});
  return { node: h("div", { class: "row" }, words, btn("Choose…", async () => { const a = await pickAsset(kind); if (a) { id = a.id; words.textContent = a.filename || a.id; } }, "small"),
             btn("Remove", () => { id = null; words.textContent = emptyText; }, "ghost small")), value: () => id };
}

if (!SETTINGS.some(s => s[0] === "notifications")) SETTINGS.splice(SETTINGS.findIndex(s => s[0] === "compliance") + 1, 0, ["notifications", "Notifications"]);

// ── Connection (settings.py, attach_dialog.py) ──
async function attachNumber() {
  const num = h("input", { placeholder: "e.g. 1234567890123456" }), waba = h("input", { placeholder: "e.g. 9876543210987654" }), token = h("input", { type: "password", autocomplete: "off" });
  const app = h("input", { type: "checkbox" }), err = h("div"), clean = x => x.value.replace(/\s+/g, "");
  return modal("Connect with an access token", h("div", null, h("p", { class: "mute" }, "For a number that is already working on WhatsApp's cloud. You need three things from Meta's Business settings."),
    setField("Phone number ID", num, "Not the phone number itself: the long id Meta shows beside it."), setField("WhatsApp Business Account ID", waba),
    setField("Access token", token, "From a system user that has this WhatsApp account, with the Prism app and the whatsapp_business_management and whatsapp_business_messaging permissions."),
    h("label", { class: "check" }, app, "This number is also used in the WhatsApp Business app on the phone"), err),
    [["Cancel", null], ["Connect", async () => {
      const v = { phone_number_id: clean(num), waba_id: clean(waba), access_token: clean(token), coexistence: app.checked };
      for (const [box, ok] of [[token, v.access_token], [waba, v.waba_id], [num, v.phone_number_id]]) if (!ok) fieldErr(box, "This one is needed.");
      if (!v.phone_number_id || !v.waba_id || !v.access_token) return undefined;
      goodNote(err, "Connecting…");
      try {
        const r = await api("onboarding/attach", v); token.value = "";
        if (r.subscribed && r.registered) return "Connected. Your number is in the list.";
        goodNote(err, "The number was saved, but Meta did not finish setting it up. Try again.", true); return undefined;
      } catch (e) { goodNote(err, e.message, true); return undefined; }
    }, "primary"]]);
}
SECTION.connection = async function (b) {
  const n = await api("numbers/limits"), co = await api("coexistence/numbers").catch(() => ({ numbers: [] }));
  const link = async data => { const r = await act("onboarding/link", data); if (r && /^https?:\/\//.test(r.url || "")) { openOutside(r.url); toast("Meta opened in a new tab. Finish there, then press Check again."); } };
  const facts = st => {
    const out = ["Shared with the WhatsApp Business app on your phone"];
    if (st.contacts) out.push("Contacts: " + (st.contacts_imported ? st.contacts_imported + " copied" : st.contacts));
    if (st.history) out.push("Past chats: " + ({ importing: `copying (${st.history_progress || 0}%, ${st.history_messages || 0} messages so far)`, done: `copied (${st.history_messages || 0} messages)`, declined: "you chose not to share them" }[st.history] || st.history));
    else if (st.history_request) out.push("Past chats: " + st.history_request);
    return out.join("  ·  ");
  };
  b.replaceChildren(card("Your WhatsApp number", (n.numbers || []).length ? table([["Number", x => h("b", null, x.display)], ["Name", x => x.verified_name || ""], ["Status", x => status(x.status)],
      ["Quality", x => quality(x.quality)], ["Can message a day", x => x.unlimited ? "Unlimited" : (x.daily_limit ? count(x.daily_limit) + " people" : "") + (x.next_limit ? ", then " + count(x.next_limit) : "")]], n.numbers) : empty("No number connected yet."),
    h("div", { class: "row", style: "margin-top:10px" }, btn("Check again", async () => { if (await act("numbers/refresh", {}, "Up to date.")) SECTION.connection(b); }),
      btn("Connect a number", () => link({}), "primary"), btn("Keep using the WhatsApp Business app too", () => link({ coexistence: true })),
      btn("Connect with an access token", async () => { const ok = await attachNumber(); if (ok) { toast(ok); SECTION.connection(b); } }, "ghost"))),
    (co.numbers || []).length ? card("WhatsApp Business app on your phone", ...co.numbers.map(x => h("div", { class: "row", style: "margin:6px 0" }, h("span", { class: "grow small" }, h("b", null, x.display || ""), "  ",
        x.coexistence ? facts(x.state || {}) : "Is this number also used in the WhatsApp Business app?"),
      x.coexistence ? btn("Ask Meta again", async () => { if (await act("coexistence/sync", { number_id: x.id }, "Asked Meta for the phone's contacts and chats. Meta only allows this in the first 24 hours after connecting.")) SECTION.connection(b); }, "ghost small")
        : btn("Yes, it is", async () => { if (await act("coexistence/mark", { number_id: x.id, enabled: true }, "Saved.")) SECTION.connection(b); }, "ghost small")))) : null);
};

// ── Team and inbox (settings_team.py) ──
async function teammateHours(a) {
  const wh = a.working_hours, always = h("input", { type: "checkbox", checked: !wh }), tz = h("input", { value: (wh || {}).tz || "Asia/Kolkata" });
  const rows = DAYS.map(([k, l]) => { const s = wh && (wh.days || {})[k] && wh.days[k][0]; return { k, l, on: h("input", { type: "checkbox", checked: wh ? !!s : k !== "sun" }), a: h("input", { type: "time", value: s ? s[0] : "10:00" }), b: h("input", { type: "time", value: s ? s[1] : "19:00" }) }; });
  return modal("Working hours", h("div", null, h("p", { class: "mute" }, `When ${a.name} can be given new chats.`), h("label", { class: "check" }, always, "Always open"),
    h("div", { class: "hoursbox" }, rows.map(r => h("div", { class: "row", style: "margin:4px 0" }, h("label", { class: "check", style: "width:130px;margin:0" }, r.on, r.l), r.a, "to", r.b))), setField("Time zone", tz)),
    [["Cancel", null], ["Save", () => ({ value: always.checked ? null : { tz: tz.value.trim() || "Asia/Kolkata", days: Object.fromEntries(rows.filter(r => r.on.checked).map(r => [r.k, [[r.a.value, r.b.value]]])) } }), "primary"]]);
}
async function teammateRules(a) {
  const { defs, tags } = await loadDefs(), eds = [], holder = h("div"), err = h("div");
  const add = flt => { const ed = filterEditor(flt, defs, tags, () => {}); const c = h("div", { class: "card" }, ed.node, btn("Remove this rule", () => { eds.splice(eds.indexOf(ed), 1); c.remove(); }, "ghost small")); eds.push(ed); holder.append(c); };
  (a.rules || []).forEach(add);
  return modal("Agent rules", h("div", null, h("p", { class: "mute" }, `${a.name} is only given new chats that match one of these. With no rule, any chat can be given to them.`), holder, btn("+ Add a rule", () => add({}), "small"), err),
    [["Cancel", null], ["Save", () => { if (eds.some(e => !e.complete())) { goodNote(err, "Finish or remove the rule that is still empty.", true); return undefined; } return { value: eds.map(e => e.value()).filter(f => f && !filterEmpty(f)) }; }, "primary"]]);
}
SECTION.team = async function (b) {
  const [al, sr, mon] = await Promise.all([api("inbox/agents/list"), api("inbox/settings/get"), api("inbox/monitor").catch(() => null)]);
  const st = sr.settings || {}, m = mon && (mon.monitor || mon);
  const upd = (a, changes) => act("inbox/agents/update", { agent_id: a.id, changes }, "Saved.").then(r => { if (r) Object.assign(a, changes); else SECTION.team(b); return r; });
  const sw = (a, key) => h("input", { type: "checkbox", role: "switch", "aria-label": a.name + ": " + ({ active: "active", available: "available for chats" }[key] || key.replace(/_/g, " ")), checked: !!a[key], onchange: e => upd(a, { [key]: e.target.checked }) });
  const rules = [{ key: "routing", label: "When a chat needs a person", type: "select", value: st.routing, options: [["least_busy", "Give it to the teammate with the fewest open chats"], ["round_robin", "Take turns"], ["manual", "Nobody — people pick up chats themselves"]] },
    { key: "sla_minutes", label: "Reply within (minutes)", type: "number", value: st.sla_minutes, hint: "Chats left longer are flagged to the manager." }, { key: "auto_resolve_hours", label: "Close quiet chats after (hours)", type: "number", value: st.auto_resolve_hours, hint: "0 means never." }];
  const box = h("div", null, rules.map(field)), open = m ? Object.values(m.by_state || {}).reduce((x, y) => x + y, 0) - ((m.by_state || {}).closed || 0) : 0;
  b.replaceChildren(card("Your team", h("p", { class: "mute small" }, "Everyone who works the inbox. Owners and managers see every chat; an agent sees their own and the ones nobody has taken."),
      m ? h("p", null, `${open} open chats  ·  ${m.unassigned_requests || 0} waiting for a person  ·  ${m.sla_breaches || 0} past the reply time`) : null,
      table([["Name", a => h("div", null, h("b", null, a.name), h("div", { class: "small" }, btn(a.email || "Add e-mail", async () => {
            const v = await form("Company e-mail", [{ key: "email", label: "E-mail", value: a.email || "", hint: "Leave empty to remove it." }], "Save", null, `${a.name}: the address they use to sign in with their company account.`);
            if (v && await upd(a, { email: v.email.trim() })) SECTION.team(b); }, "small link")))],
        ["Role", a => h("select", { "aria-label": "Role of " + a.name, onchange: e => upd(a, { role: e.target.value }) }, [["owner", "Owner"], ["manager", "Manager"], ["agent", "Agent"]].map(([v, l]) => h("option", { value: v, selected: v === a.role }, l)))],
        ["Available", a => sw(a, "available")], ["Hide numbers", a => sw(a, "masked")], ["Active", a => sw(a, "active")],
        ["", a => h("div", { class: "row", style: "flex-wrap:nowrap" }, btn("Hours", async () => { const v = await teammateHours(a); if (v) upd(a, { working_hours: v.value }); }, "ghost small"),
          btn("Rules" + ((a.rules || []).length ? ` (${a.rules.length})` : ""), async () => { const v = await teammateRules(a); if (v && await upd(a, { rules: v.value })) SECTION.team(b); }, "ghost small"))]], al.agents || [])),
    card("How chats are shared", box, h("div", { class: "row end" }, btn("Business hours, holidays and auto-replies", () => go("automations", { sub: "replies" }), "ghost"),
      btn("Save", async () => { const now = (await api("inbox/settings/get")).settings || {}; act("inbox/settings/save", { settings: { ...now, ...readFields(box, rules) } }, "Saved."); }, "primary"))),
    m ? card("Who is answering now", table([["Who", x => h("b", null, x.name)], ["Role", x => x.role], ["Available", x => x.available ? pill("Yes", "good") : pill("No")], ["Open chats", x => x.open]], m.per_agent || [])) : null);
};

SECTION.replies = async function (b) {
  const list = (await api("inbox/canned/list")).canned || [];
  const edit = async (c = {}) => {
    const shortcut = h("input", { value: c.shortcut || "", placeholder: "A short name, like thanks or hours", disabled: !!c.shortcut }), body = h("textarea", { rows: 4, placeholder: "The message" }, c.body || ""), file = assetField(c.asset_id, "No file — words only"), err = h("div");
    if (await modal(c.shortcut ? "Change /" + c.shortcut : "New quick reply", h("div", null, setField("Name", shortcut, "Lowercase letters, numbers, - and _."), setField("Message", body),
        setField("File", file.node, "A picture, video, voice note or document sent with it. With a file, the words are its caption."), err),
      [["Cancel", null], ["Save quick reply", async () => { try { await api("inbox/canned/save", { shortcut: shortcut.value.trim(), body: body.value.trim(), asset_id: file.value() }); return true; } catch (e) { goodNote(err, e.message, true); } }, "primary"]])) { toast("Saved."); SECTION.replies(b); }
  };
  b.replaceChildren(card("Quick replies", h("p", { class: "mute small" }, "Answers you give again and again. In a chat, type / and the name. {{first_name}} becomes the customer's name."),
    list.length ? table([["Name", c => h("b", null, "/" + c.shortcut)], ["Message", c => h("div", null, c.body, c.asset_name ? h("div", { class: "small mute" }, "File: " + c.asset_name) : null)],
      ["", c => h("div", { class: "row", style: "flex-wrap:nowrap" }, btn("Edit", () => edit(c), "ghost small"), btn("Delete", async () => { if (await confirmIt("Delete quick reply", `Delete /${c.shortcut}?`, "Delete", "danger") && await act("inbox/canned/delete", { shortcut: c.shortcut }, "Deleted.")) SECTION.replies(b); }, "ghost small danger"))]], list) : h("p", { class: "mute" }, "Nothing saved yet."),
    h("div", { class: "row", style: "margin-top:10px" }, btn("New quick reply", () => edit(), "primary"))));
};

// ── Notifications (settings_book.py): kept in this browser, like the desktop keeps them per computer ──
SECTION.notifications = async function (b) {
  const p = notifyPrefs(), box = {}, tick = (k, l) => h("label", { class: "check" }, box[k] = h("input", { type: "checkbox", checked: p[k] }), l);
  const save = () => localStorage.setItem("wa-notify", JSON.stringify(Object.fromEntries(Object.entries(box).map(([k, e]) => [k, e.checked]))));
  const kids = [tick("toast", "Show a pop-up"), tick("sound", "Play a sound"), tick("only_requests", "Only when a chat needs a person")];
  Object.values(box).forEach(e => e.onchange = () => { save(); if (box.toast.checked && "Notification" in window && Notification.permission === "default") Notification.requestPermission(); toast("Saved."); });
  b.replaceChildren(card("Notifications", h("p", { class: "mute small" }, "How the Inbox gets your attention. These choices are for this browser only."), ...kids,
    btn("Try it", () => { save(); announce([["request", { contact_name: "Asha Patel", last_text: "Can I talk to someone?" }]]); }, "small")), installCard() || "");
};

SECTION.profile = async function (b) {
  const r = await api("profile/get"), p = r.profile || {}, V = [["", "Not set"], ["PROF_SERVICES", "Professional services"], ["RETAIL", "Retail"], ["EDU", "Education"], ["HEALTH", "Health and wellness"], ["AUTO", "Automotive"], ["APPAREL", "Clothing and apparel"],
    ["BEAUTY", "Beauty and personal care"], ["FINANCE", "Finance and banking"], ["GROCERY", "Grocery"], ["HOTEL", "Hotel and lodging"], ["TRAVEL", "Travel"], ["RESTAURANT", "Restaurant"], ["EVENT_PLAN", "Event planning"], ["ENTERTAIN", "Entertainment"], ["NONPROFIT", "Non-profit"], ["GOVT", "Government"], ["OTHER", "Other"]];
  const fields = [{ key: "about", label: "About", value: p.about, placeholder: "One line about your business" }, { key: "description", label: "Description", type: "textarea", value: p.description, hint: "Up to 512 characters." }, { key: "address", label: "Address", value: p.address },
    { key: "email", label: "Email", value: p.email }, { key: "site1", label: "Website", value: (p.websites || [])[0] || "" }, { key: "site2", label: "Another website", value: (p.websites || [])[1] || "" }, { key: "vertical", label: "Category", type: "select", value: p.vertical || "", options: V }];
  const box = h("div", null, fields.map(field)), photo = assetField(null, "Keep the current photo", "image"), msg = h("div", null, r.problem ? note("WhatsApp could not be reached just now, so this is what was last read. " + r.problem) : null);
  b.replaceChildren(card("Business profile", h("p", { class: "mute small" }, "What a customer sees when they tap your name in a chat. It lives at WhatsApp; saving here changes it there."), box,
    setField("Profile photo", photo.node, "A square JPG or PNG, at least 640 pixels wide."), msg,
    h("div", { class: "row end" }, btn("Read it again", () => SECTION.profile(b), "ghost"), btn("Save to WhatsApp", async () => {
      const v = readFields(box, fields); goodNote(msg, "Saving…");
      try { await api("profile/save", { profile: { about: v.about, description: v.description, address: v.address, email: v.email, websites: [v.site1, v.site2].filter(Boolean), vertical: v.vertical || null, ...(photo.value() ? { picture_asset_id: photo.value() } : {}) } });
        goodNote(msg, "Saved. Customers see it the next time they open your profile."); } catch (e) { goodNote(msg, e.message, true); }
    }, "primary"))));
};

SECTION.acquire = async function (b) {
  const n = (await api("numbers/list")).numbers || [];
  const num = h("select", null, n.map(x => h("option", { value: x.display || "" }, x.display))), text = h("input", { value: "Hello, I would like to know more." }), link = h("input", { readonly: true }), qrBox = h("div", { class: "qrbox" });
  let svg = "", t = 0;
  const upd = () => { const d = num.value.replace(/\D/g, ""); link.value = d ? "https://wa.me/" + d + (text.value.trim() ? "?text=" + encodeURIComponent(text.value.trim()) : "") : "";
    clearTimeout(t); t = setTimeout(async () => { if (!link.value) return qrBox.replaceChildren(note("Connect a number first.", "bad")); try { svg = (await api("local/qr", { text: link.value })).svg; qrBox.innerHTML = svg; } catch (e) { qrBox.replaceChildren(note(e.message, "bad")); } }, 300); };
  num.onchange = upd; text.oninput = upd; upd();
  b.replaceChildren(card("A link that opens a chat with you", h("p", { class: "mute small" }, "Put it on your website, emails or visiting card. The words are filled in for the customer."), n.length > 1 ? setField("Number", num) : null,
    setField("First message", text), setField("Your link", link), h("div", { class: "row" }, btn("Copy link", () => navigator.clipboard.writeText(link.value).then(() => toast("Copied.")), "primary"), btn("Open", () => openOutside(link.value)),
      btn("Save QR as picture", () => download("whatsapp-qr.svg", svg, "image/svg+xml"))), qrBox));
};

// ── Blue tick (settings_profile.py checklist) ──
SECTION.bluetick = async function (b) {
  const [l, pr] = await Promise.all([api("numbers/limits"), api("profile/get").catch(() => ({}))]), n = (l.numbers || [])[0] || {}, p = pr.profile || {};
  const done = JSON.parse(localStorage.getItem("wa-bluetick") || "{}"), tier = n.unlimited ? Infinity : Number(n.daily_limit) || 0;
  const rows = [["Your display name is approved by Meta", n.name_status === "APPROVED", `Meta shows the status as ${String(n.name_status || "unknown").replace(/_/g, " ").toLowerCase()}.`],
    ["Your number's quality is high", n.quality === "GREEN", "Quality is a rating Meta gives from how customers react to your messages."], ["You can start at least 1,000 chats a day", tier >= 1000, "Your daily limit grows as you send good messages."],
    ["Your business profile is complete", !!(p.about && p.address && p.email && (p.websites || []).length), "About, address, email and a website are all filled in."],
    ["Your business is verified in Meta Business Manager", "verified", "Meta checks your registration documents. Tick this once it shows Verified."], ["People can find your business online", "known", "Meta looks for news articles or a well-known website that mention you. Tick this when you have some."]];
  const isDone = s => typeof s === "string" ? !!done[s] : s, k = rows.filter(r => isDone(r[1])).length;
  b.replaceChildren(card("Blue tick", h("p", { class: "mute small" }, "The verified badge next to your name. Meta decides who gets it and cannot be paid for it. This is what it looks at."),
    ...rows.map(([t, s, w]) => h("div", { class: "row", style: "margin:8px 0;flex-wrap:nowrap" }, h("div", { class: "grow" }, h("b", null, t), h("div", { class: "small mute" }, w)),
      typeof s === "string" ? h("input", { type: "checkbox", checked: !!done[s], "aria-label": t, onchange: e => { done[s] = e.target.checked; localStorage.setItem("wa-bluetick", JSON.stringify(done)); SECTION.bluetick(b); } }) : pill(s ? "Yes" : "Not yet", s ? "good" : "warn"))),
    note(k === rows.length ? "Everything Meta looks at is in place. You can apply from Meta Business Suite." : `${k} of ${rows.length} are in place. Apply once they all are — an early application is usually refused.`, k === rows.length ? "good" : ""),
    h("div", { class: "row" }, btn("Check with Meta again", async () => { if (await act("numbers/refresh", {}, "Updated.")) SECTION.bluetick(b); }), btn("Open Meta Business Suite", () => openOutside("https://business.facebook.com/"), "primary"))));
};

// ── Stores (settings_stores.py): which event sends which template, with each blank filled from the order ──
const STORE_EVENTS = [["order_created", "An order is placed", "Thank them and confirm the order."], ["order_fulfilled", "An order is shipped", "Tell them it is on its way, with tracking."], ["abandoned_cart", "A cart is left behind", "Remind them after a while — not if they order meanwhile."]];
const STORE_FIELDS = [["customer.first_name", "Customer's first name"], ["customer.name", "Customer's full name"], ["customer.phone", "Customer's phone"], ["order.name", "Order number, like #1001"], ["order.id", "Order id"], ["order.total", "Order total"], ["order.currency", "Currency"],
  ["order.status_url", "Order status link"], ["tracking.number", "Tracking number"], ["tracking.url", "Tracking link"], ["tracking.company", "Courier"], ["checkout.url", "Link back to the cart"], ["checkout.total", "Cart total"], ["=", "The same text every time…"]];
async function storeDialog(tpls, store) {
  const cfg = (store || {}).config || {}, blocks = STORE_EVENTS.map(([key, title, hint]) => {
    const spec = (cfg.events || {})[key], on = h("input", { type: "checkbox", checked: !!spec }), pick = h("select", { "aria-label": "Template" }, tpls.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
    const i0 = spec ? tpls.findIndex(t => t.name === spec.template) : -1; if (i0 >= 0) pick.value = i0;
    const delay = key === "abandoned_cart" ? h("input", { type: "number", min: 5, max: 10080, value: (spec || {}).delay_minutes || 60, style: "width:100px" }) : null, blanks = h("div"); let rows = [];
    const draw = () => { const t = tpls[pick.value]; rows = t ? varsOf(bodyText(t)).map(n => {
        const v = spec && spec.template === t.name ? String((spec.variables || {})[n] ?? "") : "", src = h("select", null, STORE_FIELDS.map(([a, l]) => h("option", { value: a }, l))), txt = h("input", { placeholder: "The text", value: v.startsWith("=") ? v.slice(1) : "" });
        src.value = v.startsWith("=") ? "=" : v || "customer.first_name"; if (!src.value) src.value = "customer.first_name"; const show = () => txt.hidden = src.value !== "="; src.onchange = show; show(); return { n, src, txt }; }) : [];
      blanks.replaceChildren(...rows.map(r => h("div", { class: "row", style: "flex-wrap:nowrap;margin:4px 0" }, h("b", { style: "min-width:48px" }, `{{${r.n}}}`), r.src, r.txt))); };
    pick.onchange = draw; draw();
    const inner = h("div", { hidden: !on.checked }, tpls.length ? setField("Template", pick) : note("You need an approved template first — write one in the Templates tab.", "bad"), blanks, delay ? setField("Wait before reminding (minutes)", delay) : null);
    on.onchange = () => inner.hidden = !on.checked;
    return { key, node: h("div", { class: "card" }, h("label", { class: "check" }, on, `Send a message when ${title.toLowerCase()}`), h("p", { class: "small mute" }, hint), inner),
      value: () => { const t = tpls[pick.value]; return on.checked && t ? { template: t.name, language: t.language || "en_US", variables: Object.fromEntries(rows.map(r => [r.n, r.src.value === "=" ? "=" + r.txt.value.trim() : r.src.value])), enabled: true, ...(delay ? { delay_minutes: Number(delay.value) || 60 } : {}) } : null; } };
  });
  const kind = h("select", { disabled: !!store }, h("option", { value: "shopify" }, "Shopify"), h("option", { value: "woocommerce" }, "WooCommerce")); if (store) kind.value = store.kind;
  const name = h("input", { value: (store || {}).name || "", placeholder: "e.g. Main shop" }), secret = h("input", { type: "password", autocomplete: "off", placeholder: store ? "Leave empty to keep the current secret" : "The secret your store signs its messages with" });
  const consent = h("input", { type: "checkbox", checked: !!cfg.consent_attested }), country = h("input", { value: cfg.default_country || "91", style: "width:100px" }), err = h("div");
  return modal(store ? "Change store connection" : "Connect a store", h("div", null, h("p", { class: "mute" }, "Orders in your store become WhatsApp messages to your customers."), setField("Store type", kind), setField("Name", name),
    setField("Signing secret", secret, "Shopify: Settings, then Notifications, then Webhooks. WooCommerce: the webhook's Secret field."), ...blocks.map(x => x.node),
    h("label", { class: "check" }, consent, "My checkout asks customers to agree to WhatsApp messages"), h("p", { class: "small mute" }, "Tick this only if it is true. Each message then records their agreement with the order as proof. Without it, only people who have already agreed are messaged."),
    setField("Country code for numbers without one", country), err),
    [["Cancel", null], [store ? "Save" : "Connect", async () => {
      const events = Object.fromEntries(blocks.map(x => [x.key, x.value()]).filter(([, v]) => v)), sec = secret.value.trim();
      if (!name.value.trim()) return fieldErr(name, "Give the connection a name.");
      if (!store && sec.length < 8) return fieldErr(secret, "Paste the store's signing secret.");
      const bad = !Object.keys(events).length ? "Choose at least one thing to send a message about." : "";
      if (bad) { goodNote(err, bad, true); return undefined; }
      const data = { name: name.value.trim(), config: { events, consent_attested: consent.checked, default_country: country.value.trim() || "91" }, ...(sec ? { secret: sec } : {}) };
      try { return (await api(store ? "integrations/update" : "integrations/create", store ? { integration_id: store.id, ...data } : { kind: kind.value, ...data })).integration || {}; } catch (e) { goodNote(err, e.message, true); }
    }, "primary"]]);
}
SECTION.stores = async function (b) {
  const [list, tpls] = await Promise.all([api("integrations/list").then(r => r.integrations || []), api("templates/list").then(r => (r.templates || []).filter(t => String(t.status).toUpperCase() === "APPROVED")).catch(() => [])]);
  const names = Object.fromEntries(STORE_EVENTS.map(e => [e[0], e[1].toLowerCase()]));
  b.replaceChildren(card("Connected stores", h("p", { class: "mute small" }, "When an order is placed, shipped or abandoned in your store, the customer gets a WhatsApp message."),
    ...(list.length ? list.map(x => { const url = x.url || x.path || ""; return h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, x.name), pill(x.kind === "shopify" ? "Shopify" : "WooCommerce"),
        h("input", { type: "checkbox", role: "switch", title: "Pause or resume this connection", checked: !!x.enabled, onchange: async e => { if (!await act("integrations/update", { integration_id: x.id, enabled: e.target.checked }, "Saved.")) SECTION.stores(b); } })),
      h("div", { class: "small mute" }, "Messages on: " + (Object.keys((x.config || {}).events || {}).map(k => names[k]).filter(Boolean).join(", ") || "—")),
      url ? h("div", { class: "row", style: "flex-wrap:nowrap" }, h("input", { readonly: true, value: url, "aria-label": "Webhook address" }), btn("Copy address", () => navigator.clipboard.writeText(url).then(() => toast("Copied. Paste it into your store's webhook settings.")), "ghost small")) : null,
      h("div", { class: "row end" }, btn("Change", async () => { if (await storeDialog(tpls, x)) { toast("Saved."); SECTION.stores(b); } }, "ghost small"),
        btn("Disconnect", async () => { if (await confirmIt("Disconnect store", `Disconnect “${x.name}”? Orders there will stop sending messages.`, "Disconnect", "danger") && await act("integrations/delete", { integration_id: x.id }, "Disconnected.")) SECTION.stores(b); }, "ghost small danger"))); }) : [h("p", { class: "mute" }, "No store is connected yet.")]),
    btn("Connect a store", async () => { const r = await storeDialog(tpls); if (!r) return; if (r.url || r.path) await info("Finish in your store", h("p", null, "Paste this address into your store's webhook settings, with the same signing secret you just gave:"), h("code", { style: "word-break:break-all" }, r.url || r.path)); SECTION.stores(b); }, "primary")));
};

// ── Developers: webhooks (settings_webhooks.py) replace the simple table; API keys stay as they were ──
const developersBase = SECTION.developers;
const HOOK_STATES = { delivered: ["Delivered", "good"], sent: ["Delivered", "good"], pending: ["Waiting", ""], retrying: ["Trying again", "warn"], failed: ["Failed", "bad"], dead: ["Gave up", "bad"] };
function secretInfo(secret) {
  return info("Your signing secret", note("Copy it now. This is the only time it is shown.", "bad"), h("code", { style: "word-break:break-all" }, secret || ""), btn("Copy secret", () => navigator.clipboard.writeText(secret || "").then(() => toast("Copied.")), "small"),
    h("p", { class: "small mute" }, "Each message carries X-Prism-Signature: v1=<HMAC-SHA256 of timestamp.body with this secret>, and X-Prism-Timestamp. Check the signature before you trust a message, and ignore ones whose timestamp is more than a few minutes old."));
}
SECTION.developers = async function (b) {
  await developersBase(b);
  const old = [...b.children].find(c => (c.querySelector("h3") || {}).textContent === "Webhooks"); if (!old) return;
  const fresh = h("div", { class: "card" }), say = h("div"); old.replaceWith(fresh);
  const draw = async () => {
    let w; try { w = await api("webhooks/list"); } catch (e) { return fresh.replaceChildren(h("h3", null, "Webhooks"), note(e.message, "bad")); }
    const ev = w.events || {}, words = k => typeof ev[k] === "string" ? ev[k] : k;
    const log = async x => { const box = h("div", null, loading()); const load = async () => { const d = (await api("webhooks/deliveries", { endpoint_id: x.id, limit: 50 })).deliveries || [];
        box.replaceChildren(...(d.length ? d.map(y => { const [sw, tone] = HOOK_STATES[y.state] || [y.state || "", ""]; return h("div", { class: "kbrow" }, h("div", { class: "row" }, h("b", { class: "grow" }, words(y.event)), pill(sw, tone), btn("Send again", async () => { if (await act("webhooks/replay", { delivery_id: y.id }, "Queued. It goes out within a few seconds.")) load(); }, "ghost small")),
          h("div", { class: "small mute" }, [when(y.created_at), (y.attempts || 0) === 1 ? "1 try" : (y.attempts || 0) + " tries", y.response_status ? "answer " + y.response_status : ""].filter(Boolean).join("  ·  ")), y.error ? h("div", { class: "small", style: "color:#b91c1c" }, String(y.error)) : null); })
          : [h("p", { class: "mute" }, "Nothing has been sent to this address yet. Use Send a test to try it.")])); };
      load().catch(e => box.replaceChildren(note(e.message, "bad"))); await modal("Delivery log", h("div", null, h("p", { class: "small mute" }, x.url), box), [["Close", null, "primary"]]); draw(); };
    fresh.replaceChildren(h("h3", null, "Webhooks"), h("p", { class: "mute small" }, "Tell your own systems when something happens here. Part of the Premium plan."),
      ...((w.endpoints || []).length ? w.endpoints.map(x => h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, x.description || x.url), pill(x.enabled ? "On" : "Off", x.enabled ? "good" : "")), x.description ? h("div", { class: "small mute" }, x.url) : null,
        h("div", { class: "small" }, (x.events || []).map(words).join(", ")), x.disabled_reason ? h("div", { class: "small", style: "color:#b91c1c" }, x.disabled_reason) : x.last_error ? h("div", { class: "small", style: "color:#a16207" }, "Last problem: " + x.last_error) : x.last_delivery_at ? h("div", { class: "small mute" }, "Last sent " + when(x.last_delivery_at)) : null,
        h("div", { class: "row" }, btn("Send a test", async () => { try { await api("webhooks/test", { endpoint_id: x.id }); goodNote(say, "A test message is on its way. Open the log to see what your server answered."); } catch (e) { goodNote(say, e.message, true); } }, "ghost small"), btn("Log", () => log(x), "ghost small"),
          btn(x.enabled ? "Turn off" : "Turn on", async () => { if (await act("webhooks/update", { endpoint_id: x.id, changes: { enabled: !x.enabled } })) draw(); }, "ghost small"),
          btn("New secret", async () => { if (await confirmIt("New secret", "Make a new signing secret? Your server must use the new one, or it will refuse every message.", "Make it")) { const r = await act("webhooks/rotate_secret", { endpoint_id: x.id }); if (r) secretInfo(r.secret); } }, "ghost small"),
          btn("Delete", async () => { if (await confirmIt("Delete webhook", "Delete this webhook and its log? Nothing more is sent to it.", "Delete", "danger") && await act("webhooks/delete", { endpoint_id: x.id }, "Deleted.")) draw(); }, "ghost small danger")))) : [h("p", { class: "mute" }, "No webhooks yet.")]), say,
      btn("New webhook", async () => { const v = await form("New webhook", [{ key: "url", label: "Your server's address (https)", required: true, placeholder: "https://" }, { key: "description", label: "What it is for" }, ...Object.keys(ev).map(e => ({ key: "e:" + e, label: words(e), type: "check", value: true }))], "Add");
        if (!v) return; const r = await act("webhooks/create", { url: v.url, description: v.description, events: Object.keys(ev).filter(e => v["e:" + e]) }); if (r) { await secretInfo(r.secret); draw(); } }, "primary"));
  };
  await draw();
};

SECTION.capi = async function (b) {
  const s = (await api("capi/get")).settings || {}, ds = h("input", { value: s.dataset_id || "", placeholder: "The number from Events Manager" }), code = h("input", { value: s.test_code || "" }), on = h("input", { type: "checkbox", checked: s.dataset_id ? s.enabled !== false : true }), msg = h("div");
  const save = async () => { const v = { dataset_id: ds.value.trim(), test_code: code.value.trim(), enabled: on.checked };
    if (v.dataset_id && !/^\d+$/.test(v.dataset_id)) { fieldErr(ds, "The dataset id is only digits — copy the number from Events Manager."); return false; }
    try { await api("capi/save", v); goodNote(msg, v.dataset_id ? "Saved." : "Saved. Nothing is sent until you add a dataset id."); return true; } catch (e) { goodNote(msg, e.message, true); return false; } };
  b.replaceChildren(card("Tell Meta what your ads earned", h("p", { class: "mute small" }, "When someone who came from your ad becomes a lead or a customer, tell Meta, so your ads find more people like them."),
    setField("Dataset id", ds, "In Meta Events Manager, open your dataset: the id is the long number under its name."), setField("Test event code (only for trying it)", code, "Events Manager, Test events. A test event shows there and never counts toward your ads."),
    h("label", { class: "check" }, on, "Send events to Meta"), msg, h("div", { class: "row end" }, btn("Send a test event", async () => { if (!await save()) return; try { const r = await api("capi/test"), k = r.events_received ?? r.received ?? 0;
      goodNote(msg, k ? `Meta received ${k} test event. Open Events Manager, Test events, to see it.` : "Meta did not report receiving it. Check the dataset id and the test code.", !k); } catch (e) { goodNote(msg, e.message, true); } }), btn("Save", save, "primary"))));
};

// ── Company sign-in (settings_sso.py) ──
async function ssoSignIn() {
  const words = h("p", null, "Getting ready…"), err = h("div"), again = btn("Open the sign-in page again", () => openOutside(url), "small"); let url = "", state = "", polls = 0, timer = 0, who = null, dlg;
  again.hidden = true; const box = h("div", null, h("p", { class: "mute" }, "You sign in on your company's own page. Prism never sees your password."), words, again, err);
  const poll = async () => {
    if (!box.isConnected) return; if (++polls > 450) { words.textContent = "That took too long. Close this and start again."; return; }
    try { const r = await api("sso/status", { state });
      if (r.status === "failed") { words.textContent = "The sign-in did not work."; return goodNote(err, r.error || "Try again.", true); }
      if (r.status === "expired") { words.textContent = "That sign-in ran out of time. Close this and start again."; return; }
      if (r.status === "ready") { who = r.result || {}; words.textContent = `Signed in as ${who.name || who.email || ""}.`; const d = box.closest("dialog"); if (d) { d.close(); d.remove(); } dlg(who); return; }
    } catch (e) { return goodNote(err, e.message, true); }
    timer = setTimeout(poll, 2000);
  };
  const result = new Promise(res => { dlg = res; modal("Sign in with your company account", box, [["Cancel", null, "primary"]]).then(() => { clearTimeout(timer); res(who); }); });
  api("sso/start").then(r => { state = r.state; url = r.url; words.textContent = "Your company's sign-in page is opening in a new tab. Sign in there, then come back — this window notices by itself."; again.hidden = false; if (/^https?:\/\//.test(url)) openOutside(url); timer = setTimeout(poll, 2000); })
    .catch(e => { words.textContent = "Signing in with the company account is not available."; goodNote(err, e.message, true); });
  return result;
}
SECTION.sso = async function (b) {
  let c; try { c = (await api("sso/config")).config || {}; } catch (e) { return b.replaceChildren(card("Single sign-on", planNote(e, "Single sign-on is part of the Enterprise plan."))); }
  const fields = [{ key: "issuer", label: "Provider address (issuer)", value: c.issuer || "", hint: "Prism looks up the rest from this address." }, { key: "client_id", label: "Client id", value: c.client_id || "" },
    { key: "client_secret", label: "Client secret", type: "password", placeholder: c.client_secret_set ? "Saved — leave blank to keep" : "", hint: "Stored encrypted. Leave blank to keep the one saved." },
    { key: "allowed_domains", label: "Only these e-mail domains", type: "tags", value: c.allowed_domains || [], hint: "Optional. Leave empty to accept any account the provider vouches for." }, { key: "role_claim", label: "Where the provider lists groups", value: c.role_claim || "", hint: "Optional. The name of the field." },
    { key: "role_map", label: "Group = role", type: "textarea", value: Object.entries(c.role_map || {}).map(([k, v]) => k + " = " + v).join("\n"), placeholder: "sales-leads = manager", hint: "One per line: a group, then manager or agent. The owner is never changed." },
    { key: "default_role", label: "Role for anyone not in a group", type: "select", value: c.default_role || "agent", options: [["agent", "Agent"], ["manager", "Manager"]] }, { key: "enabled", label: "Switch single sign-on on", type: "check", value: c.enabled },
    { key: "require_sso", label: "Require it: team members must sign in this way (the owner always can with the licence)", type: "check", value: c.require_sso }];
  const box = h("div", null, fields.map(field)), msg = h("div");
  b.replaceChildren(card("Single sign-on", h("div", { class: "row" }, h("p", { class: "mute small grow" }, "Let your team sign in with their company account. Works with providers that support OpenID Connect: Google Workspace, Microsoft Entra, Okta and others."), pill(c.enabled ? (c.require_sso ? "Required" : "On") : "Off", c.enabled ? "good" : "")), box, msg,
    h("div", { class: "row end" }, btn("Try signing in", async () => { const w = await ssoSignIn(); if (w) goodNote(msg, `It works. You signed in as ${w.name || w.email}.`); }),
      btn("Test the provider", async () => { try { const r = await api("sso/test"); goodNote(msg, `The provider answered and published ${r.keys || 0} signing key(s). Sign-in page: ${r.authorize_url || ""}`); } catch (e) { goodNote(msg, e.message, true); } }),
      btn("Save", async () => { const v = readFields(box, fields); if (!v.client_secret) delete v.client_secret; v.role_map = Object.fromEntries(String(v.role_map || "").split("\n").filter(l => l.includes("=")).map(l => [l.split("=")[0].trim(), l.slice(l.indexOf("=") + 1).trim().toLowerCase()]).filter(([k]) => k));
        try { await api("sso/save", v); toast("Saved."); SECTION.sso(b); } catch (e) { goodNote(msg, e.message, true); } }, "primary"))));
};

// ── Branding and resellers (settings_partner.py) ──
SECTION.partner = async function (b) {
  const locked = "Branding and reseller tools are part of the Unlimited and Enterprise plans.", fail = e => ({ error: e });
  const [br, rs, cs, lg] = await Promise.all([api("partner/branding/get").catch(fail), api("partner/reseller").catch(fail), api("partner/customers").catch(fail), api("partner/ledger/list").catch(fail)]);
  const p = br.branding || {}, eff = br.effective || {}, customers = cs.customers || [], who = c => c.name || "Customer", again = () => SECTION.partner(b);
  const fields = [{ key: "name", label: "Your brand name", value: p.name || "" }, { key: "colour", label: "Colour", value: p.colour || "", placeholder: "#C8161D" }, { key: "support_email", label: "Support e-mail", value: p.support_email || "" }, { key: "support_url", label: "Support page", value: p.support_url || "" },
    { key: "custom_domain", label: "Your own web address", value: p.custom_domain || "", hint: "Saved for you. Pointing this address at Prism is arranged with Prism's team." }, { key: "hide_vendor", label: "Don't mention Prism in pages my customers see", type: "check", value: p.hide_vendor }];
  const box = h("div", null, fields.map(field)), logo = assetField(p.logo_asset_id, "No logo", "image"), codeLine = h("div", { style: "font-size:20px;font-weight:600;user-select:all" }), pn = h("div"), ln = h("div");
  const code = h("input", { placeholder: "XXXX-XXXX-XXXX-XXXX" }), percent = h("input", { value: "20", style: "width:90px" }), cust = h("select", null, customers.map(c => h("option", { value: c.child_tenant_id }, who(c)))), period = h("input", { value: new Date().toISOString().slice(0, 7), style: "width:110px" }), base = h("input", { placeholder: "4999" });
  const names = Object.fromEntries(customers.map(c => [c.child_tenant_id, who(c)]));
  b.replaceChildren(card("Branding", h("p", { class: "mute small" }, br.error ? "" : { own: "Showing your own branding.", reseller: `Showing your reseller's branding (${eff.name || ""}) until you set your own.`, none: "No branding set: Prism's own is shown." }[eff.from] || ""), br.error ? planNote(br.error, locked) : null, box, setField("Logo", logo.node),
      h("div", { class: "row end" }, btn("Save branding", async () => { if (await act("partner/branding/save", { ...readFields(box, fields), logo_asset_id: logo.value() || "" }, "Saved.")) again(); }, "primary"))),
    card("Your reseller", h("p", { class: "mute small" }, "If a reseller looks after you, give them this code to link your workspace. It works once, for three days."), h("p", null, rs.reseller ? `Linked to ${rs.reseller.name || "your reseller"}.` : "Not linked to a reseller."),
      rs.reseller ? btn("End the link", async () => { if (await confirmIt("End the link", "End the link to your reseller? They stop seeing how busy this workspace is.", "End it", "danger") && await act("partner/unlink", {}, "Ended.")) again(); }, "ghost") : btn("Make a code for my reseller", async () => { const r = await act("partner/invite", {}); if (r) codeLine.textContent = r.code || ""; }), codeLine),
    card("Your customers", h("p", { class: "mute small" }, "Customer workspaces linked to you. You see how busy they are, never what is in them."), h("div", { class: "row" }, setField("Code from your customer", code), setField("Your commission (%)", percent),
        btn("Link a customer", async () => { if (!code.value.trim()) return fieldErr(code, "Paste the code your customer gave you."); try { await api("partner/redeem", { code: code.value.trim(), commission_percent: percent.value.trim() || "0" }); toast("Linked."); again(); } catch (e) { goodNote(pn, e.message, true); } })), pn,
      cs.error ? planNote(cs.error, locked) : customers.length ? table([["Customer", c => h("b", null, who(c))], ["This month", c => `${c.sent} sent · ${c.received} received · ${c.contacts} contacts`], ["Commission", c => c.commission_percent + "%"],
        ["", c => btn("Unlink", async () => { if (await confirmIt("Unlink customer", "Unlink this customer? You stop seeing how busy it is. Commission already recorded is kept.", "Unlink", "danger") && await act("partner/unlink", { child_tenant_id: c.child_tenant_id }, "Unlinked.")) again(); }, "ghost small")]], customers) : h("p", { class: "mute" }, "No customers linked yet.")),
    card("Commission", h("p", { class: "mute small" }, "Add what a customer paid you for a month; Prism works out your share."), h("div", { class: "row" }, setField("Customer", cust), setField("Month", period), setField("Paid you (Rs)", base),
        btn("Add", async () => { if (!cust.value) return fieldErr(cust, "Link a customer first."); if (!(Number(base.value.replace(/,/g, "")) > 0)) return fieldErr(base, "Write the amount in rupees, like 4999.");
          try { const r = await api("partner/ledger/add", { child_tenant_id: cust.value, period: period.value.trim(), base: base.value.trim() }); toast("Your share: " + money(r.amount_paise)); again(); } catch (e) { goodNote(ln, e.message, true); } })), ln,
      lg.error ? null : h("b", null, `Owed to you: ${money(lg.owed_paise)}   ·   Paid: ${money(lg.paid_paise)}`),
      ...((lg.entries || []).map(e => h("div", { class: "row kbrow" }, h("span", { class: "grow" }, e.period + "  ·  " + (names[e.child_tenant_id] || "Customer")), h("span", { class: "small mute" }, `${money(e.base_paise)} × ${e.percent}% = ${money(e.amount_paise)}`),
        e.status === "accrued" ? btn("Mark paid", async () => { if (await act("partner/ledger/paid", { entry_id: e.id }, "Marked paid.")) again(); }, "ghost small") : pill("Paid", "good"))))));
};

// ═════════════ The form editor (form_editor.py): screens, fields, where each answer is kept, and a booking form's hours ═════════════
const FORM_FOR = [["LEAD_GENERATION", "Getting enquiries"], ["APPOINTMENT_BOOKING", "Booking a visit"], ["SURVEY", "Asking for feedback"], ["SIGN_UP", "Collecting details"], ["CONTACT_US", "Contact us"], ["CUSTOMER_SUPPORT", "Customer support"], ["SIGN_IN", "Signing in"], ["OTHER", "Something else"]];
const FORM_CHOICE = ["dropdown", "radio", "checkbox"], FORM_STATUS = { draft: ["Not published", ""], published: ["Published", "good"], deprecated: ["Retired", ""], throttled: ["Slowed by Meta", "warn"], blocked: ["Blocked by Meta", "bad"] };
formEditor = async function (root, id) {
  let f = (await api("forms/get", { form_id: id })).form; const isLive = !!f.status && f.status !== "draft", draftName = "form-" + id, mineOnly = isLive && kept(draftName);
  if (mineOnly) f = { ...f, ...mineOnly.data };
  const screens = JSON.parse(JSON.stringify(f.screens || [])), set0 = f.settings || {}, map = { ...(f.mapping || {}) };
  const av = { weekdays: [0, 1, 2, 3, 4, 5], start: "10:00", end: "17:00", slot_minutes: 60, capacity: 1, min_notice_hours: 2, window_days: 21, tz: "Asia/Kolkata", ...(set0.availability || {}) };
  screens.forEach(s => (s.fields || []).forEach(x => x._to = map[x.name] || ""));
  const name = h("input", { value: f.name, "aria-label": "Form name", class: "agname" }), cats = FORM_FOR.some(c => c[0] === (f.categories || [])[0]) || !(f.categories || []).length ? FORM_FOR : [[f.categories[0], f.categories[0].replace(/_/g, " ").toLowerCase()], ...FORM_FOR];
  const cat = h("select", null, cats.map(([v, l]) => h("option", { value: v }, l))); cat.value = (f.categories || [])[0] || "LEAD_GENERATION";
  const live = h("input", { type: "checkbox", checked: !!f.endpoint, onchange: () => draw() }), tag = h("input", { value: f.tag_on_submit || "", placeholder: "walls-enquiry" }), thanks = h("input", { value: set0.thank_you || "", placeholder: "Thank you! We will be in touch." });
  const box = h("div"), problems = h("div"), all = () => screens.flatMap(s => s.fields || []); let offs = [];
  // each problem goes under the field or the screen it names; the rest stay on top
  const showProblems = list => { offs.forEach(x => x()); offs = []; const left = [];
    for (const p of list || []) { const w = p.where || "", card = [...box.querySelectorAll("[data-where]")].find(n => (n._where ? n._where() : n.dataset.where) === w), m = p.message || String(p);
      const at = card && (/choice/i.test(m) && card.querySelector("textarea") || card.querySelector("input:not([type=checkbox])")) || (/name\./.test(m) && w === "Form" ? name : /categor/i.test(m) ? cat : null);
      if (at) offs.push(under(at, m)); else left.push(p); }
    problems.replaceChildren(offs.length ? note(offs.length === 1 ? "1 thing to fix, marked in red below." : offs.length + " things to fix, marked in red below.", "bad") : null, ...left.slice(0, 8).map(p => note((p.where ? p.where + " — " : "") + (p.message || String(p)), "bad"))); };
  const num = (k, min, max) => h("input", { type: "number", min, max, value: av[k], oninput: e => av[k] = Number(e.target.value) || min }), swap = (a, i, j) => { if (j >= 0 && j < a.length) { [a[i], a[j]] = [a[j], a[i]]; draw(); } };
  const fieldCard = (s, x, i) => {
    const detailBox = h("input", { value: x._to && !x._to.startsWith("@") ? x._to : "", placeholder: "Detail name, like City", hidden: !x._to || x._to.startsWith("@"), oninput: e => x._to = e.target.value.trim() });
    const to = h("select", { "aria-label": "Save the answer to", onchange: () => { x._to = to.value === "__detail__" ? detailBox.value.trim() : to.value; detailBox.hidden = to.value !== "__detail__"; } }, [["", "Don't save on the contact"], ["@name", "The contact's name"], ["@email", "The contact's e-mail"], ["__detail__", "A detail called…"]].map(([v, l]) => h("option", { value: v }, l)));
    to.value = !x._to ? "" : x._to.startsWith("@") ? x._to : "__detail__";
    const kind = h("select", { "aria-label": "Kind of answer", onchange: () => { x.kind = kind.value; draw(); } }, FIELD_KINDS.map(([v, l]) => h("option", { value: v, selected: v === x.kind }, l)));
    return h("div", { class: "flow-node", "data-where": "", _where: () => `Screen ${screens.indexOf(s) + 1} · ${x.label || x.name || "a field"}` }, h("div", { class: "row fieldhead" }, kind, h("input", { value: x.label || "", placeholder: "What the customer sees", "aria-label": "What the customer sees", oninput: e => { if (!x.name || x.name === slugOf(x.label)) x.name = slugOf(e.target.value); x.label = e.target.value; } }),
        h("label", { class: "check", style: "margin:0;white-space:nowrap" }, h("input", { type: "checkbox", checked: !!x.required, onchange: e => x.required = e.target.checked }), "Required"),
        btn("↑", () => swap(s.fields, i, i - 1), "ghost small"), btn("↓", () => swap(s.fields, i, i + 1), "ghost small"), btn("✕", () => { s.fields.splice(i, 1); draw(); }, "ghost small danger")),
      FORM_CHOICE.includes(x.kind) && x.live !== "slots" ? setField("Choices", h("textarea", { rows: 3, oninput: e => x.options = e.target.value.split("\n").map(t => t.trim()).filter(Boolean).map(t => ({ id: slugOf(t) || "x", title: t.slice(0, 30) })) }, (x.options || []).map(o => o.title).join("\n")), "One per line, up to 30 characters each.") : null,
      x.live ? h("p", { class: "small mute" }, x.live === "slots" ? "The free times are worked out live from your opening hours when the customer picks a day." : "When a day is picked, the form asks Prism which times are free.") : null,
      h("div", { class: "row", style: "flex-wrap:nowrap" }, setField("Hint under it", h("input", { value: x.helper || "", oninput: e => x.helper = e.target.value })), setField("Save the answer to", h("div", { class: "row", style: "flex-wrap:nowrap" }, to, detailBox))));
  };
  function draw() {
    edited_();
    const hasSlots = live.checked && all().some(x => x.live === "slots");
    box.replaceChildren(...screens.map((s, i) => h("div", { class: "card", "data-where": "Screen " + (i + 1) }, h("div", { class: "row" }, h("b", { class: "grow" }, "Screen " + (i + 1)), btn("↑", () => swap(screens, i, i - 1), "ghost small"), btn("↓", () => swap(screens, i, i + 1), "ghost small"), screens.length > 1 ? btn("Remove screen", () => { screens.splice(i, 1); draw(); }, "ghost small danger") : null),
        h("div", { class: "row", style: "flex-wrap:nowrap" }, setField("Title", h("input", { value: s.title || "", placeholder: "Tell us about you", oninput: e => s.title = e.target.value })), setField("Button", h("input", { value: s.button || "Continue", oninput: e => s.button = e.target.value }))),
        setField("Words above the fields", h("textarea", { rows: 2, oninput: e => s.texts = e.target.value.split(/\n\s*\n/).map(t => t.trim()).filter(Boolean).map(text => ({ style: "body", text })) }, (s.texts || []).map(t => t.text).join("\n\n")), "Optional. Leave a blank line between paragraphs."),
        ...(s.fields || []).map((x, j) => fieldCard(s, x, j)), btn("+ Add a field", e => popMenu(e.currentTarget, [...FIELD_KINDS.map(([k, l]) => [l, () => { (s.fields = s.fields || []).push({ kind: k, name: "", label: "", required: false, _to: "" }); draw(); }]),
          ["Day and free times (booking)", () => { live.checked = true; (s.fields = s.fields || []).push({ kind: "date", name: "date", label: "Which day?", required: true, live: "date", _to: "" }, { kind: "dropdown", name: "slot", label: "Which time?", required: true, live: "slots", options: [], _to: "" }); draw(); }]]), "small"))),
      btn("+ Add a screen", () => { const used = new Set(screens.map(s => s.id)); let k = 0; while (used.has("SCREEN_" + String.fromCharCode(65 + k))) k++; screens.push({ id: "SCREEN_" + String.fromCharCode(65 + k), title: "", button: "Continue", texts: [], fields: [] }); draw(); }),
      hasSlots ? h("div", { class: "card" }, h("h3", null, "Opening days and hours"), h("p", { class: "small mute" }, "The customer picks a day, then one of the times still free. A time that is taken is never offered again."),
        h("div", { class: "row" }, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => h("label", { class: "check", style: "margin:0" }, h("input", { type: "checkbox", checked: av.weekdays.includes(i), onchange: e => av.weekdays = e.target.checked ? [...av.weekdays, i].sort() : av.weekdays.filter(x => x !== i) }), d))),
        h("div", { class: "row" }, setField("Opens", h("input", { type: "time", value: av.start, oninput: e => av.start = e.target.value })), setField("Closes", h("input", { type: "time", value: av.end, oninput: e => av.end = e.target.value })), setField("Each visit (minutes)", num("slot_minutes", 10, 480)), setField("People per time", num("capacity", 1, 100))),
        h("div", { class: "row" }, setField("Notice needed (hours)", num("min_notice_hours", 0, 720)), setField("Booking opens up to (days)", num("window_days", 1, 120)), setField("Time zone", h("input", { value: av.tz, oninput: e => av.tz = e.target.value.trim() || "Asia/Kolkata" })))) : null);
  }
  draw();
  const collect = () => {
    const taken = new Set(), mapping = {};
    const out = screens.map(s => ({ ...s, fields: (s.fields || []).map(x => { const { _to, ...y } = x; let nm = y.name || slugOf(y.label) || "field", n = 2; const b0 = nm; while (taken.has(nm)) nm = b0 + "_" + n++; taken.add(nm); y.name = nm; if (!y.helper) delete y.helper; if (_to) mapping[nm] = _to; return y; }) }));
    const fl = out.flatMap(s => s.fields), d = fl.find(x => x.live === "date"), sl = fl.find(x => x.live === "slots"), settings = { ...set0, thank_you: thanks.value.trim() };
    if (live.checked && sl) settings.availability = { ...av, date_field: d ? d.name : "date", slot_field: sl.name };
    return { name: name.value.trim() || f.name, categories: [cat.value], endpoint: live.checked, tag_on_submit: tag.value.trim(), mapping, settings, screens: out };
  };
  const save = async quiet => { const r = await inLine(() => act("forms/update", { form_id: id, ...collect() }, quiet ? null : "Saved.")); if (r) keep(draftName, null); if (r && r.form) showProblems(r.form.problems); return r; };
  const [sw, tone] = FORM_STATUS[f.status] || [f.status || "", ""];
  root.replaceChildren(h("div", { class: "bar" }, btn("← All forms", () => go("forms"), "small"), name, pill(sw, tone), savedNote(), h("span", { class: "grow" }),
      btn("Check", async () => { const r = await act("forms/check", { form_id: id, ...collect() }), bad = r && (r.problems || r.issues || []); if (!r) return; showProblems(bad); toast(bad.length ? `${bad.length === 1 ? "1 thing" : bad.length + " things"} to fix before it can be published.` : "Nothing wrong. It is ready to publish.", !!bad.length); }),
      btn("See the code", async () => { if (!await save(true)) return; const r = await act("forms/preview", { form_id: id }); if (!r) return; const code = JSON.stringify(r.flow_json, null, 2);
        modal("The form as Meta sees it", h("div", null, h("p", { class: "mute" }, "You never need to touch this."), h("pre", { class: "code" }, code)), [["Copy", () => { navigator.clipboard.writeText(code).then(() => toast("Copied.")); }], ["Close", null, "primary"]]); }, "ghost"), btn("Save", () => save()),
      btn(f.status === "published" ? "Save and publish a new version" : "Save and publish", async () => { if (!await save(true)) return; try { await api("forms/publish", { form_id: id }); toast("Published. You can send it now."); formEditor(root, id); } catch (e) { toast(e.message, true); showProblems((e.detail || {}).problems || (e.detail || {}).issues); } }, "primary"),
      f.status === "published" ? btn("Retire", () => retireForm(f, () => formEditor(root, id)), "ghost") : null,
      btn("Answers", () => formAnswers(f), "ghost")),
    mineOnly ? h("div", { class: "note" }, `Carrying on from what you changed ${when(mineOnly.at)}. Customers do not see it until you save. `, btn("Start again", () => { UNSAVED = false; keep(draftName, null); formEditor(root, id); }, "link")) : null, problems,
    h("div", { class: "card" }, setField("What it is for", cat, "Meta asks."), h("label", { class: "check" }, live, "Live form — Prism answers while the customer fills it in (free times, no double bookings)"),
      h("p", { class: "small mute" }, "A live form needs a key that lets Meta send Prism the customer's choices safely. Prism makes it and sends it to Meta when you publish."),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, setField("Tag the contact", tag, "Added when they finish."), setField("Thank-you words", thanks, "Sent in the chat after they finish."))), box);
  showProblems(f.problems);
  // a form nobody uses yet saves itself. One that customers are using is kept in this browser until Save: its hours, tag and thank-you words may count for them at once.
  editing(isLive ? async () => { if (!keep(draftName, { at: new Date().toISOString(), data: collect() })) throw new Error("this browser has no room."); return "Kept in this browser. Press Save when it is right."; } : () => api("forms/update", { form_id: id, ...collect() }));
  if (mineOnly) savedWords("Kept in this browser. Press Save when it is right.");
};
