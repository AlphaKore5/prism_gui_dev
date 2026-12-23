// The parts that match the desktop in full: every template kind, repeating campaigns, full ad targeting,
// the flow as a picture (boxes and arrows), and readable results screens. Loaded after pages1/pages2.
"use strict";

const lab = (t, ...kids) => h("label", { class: "f" }, h("span", null, t), ...kids);
const sel = (options, value, onchange) => { const s = h("select", { onchange: e => onchange && onchange(e.target.value) }, options.map(([v, l]) => h("option", { value: v }, l))); if (value != null) s.value = value; return s; };
const statBox = (v, l) => h("div", { class: "stat" }, h("b", null, v ?? 0), h("span", null, l));
const pct = n => Math.round(Number(n || 0)) + "%";
const count = n => Number(n || 0).toLocaleString("en-IN");
const iso = d => d.toISOString().slice(0, 19) + "Z";          // the server's form: 2026-12-23T10:00:00Z
const isoDays = d => { const until = new Date(Date.now() + 1000), since = new Date(until - Number(d) * 864e5); since.setUTCHours(0, 0, 0, 0); return { since: iso(since), until: iso(until) }; };

// a file from the Media Library, or a new upload; resolves {id, filename} or null
function pickAsset(kind, title) {
  return new Promise(async resolve => {
    let done = false; const finish = v => { if (!done) { done = true; resolve(v || null); } };
    const accept = { image: "image/*", video: "video/*", document: ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt" }[kind] || "";
    let list = [];
    try { list = ((await api("media/list")).assets || []).filter(a => !kind || a.kind === kind); } catch (e) { toast(e.message, true); }
    const up = h("input", { type: "file", accept });
    const use = (a, el) => { const d = el.closest("dialog"); d.close(); d.remove(); finish({ id: a.id, filename: a.filename }); };
    modal(title || "Choose a file", h("div", null,
      list.length ? h("div", { class: "grid" }, list.map(a => { const b = btn("Use this", () => use(a, b), "small");
        return h("div", { class: "card" }, h("b", null, a.filename), h("div", { class: "small mute" }, a.kind + " · " + Math.round(a.size / 1024) + " KB"), b); })) : h("p", { class: "mute" }, "Nothing in your Media Library yet."),
      lab("Or upload a new one (up to 16 MB)", up)),
      [["Cancel", null], ["Upload", async () => {
        const f = up.files[0]; if (!f) { toast("Choose a file first.", true); return undefined; }
        if (f.size > 16e6) { toast("That file is over 16 MB.", true); return undefined; }
        const r = await act("media/upload", { filename: f.name, mime: f.type, data: await fileB64(f), _timeout: 120 });
        const a = r && (r.asset || r); return a ? { id: a.id || a.asset_id, filename: f.name } : undefined;
      }, "primary"]]).then(finish);
  });
}

// ═════════════════════════════ Templates: every kind ═════════════════════════════
const TPL_KINDS = [["text", "Text"], ["image", "Picture"], ["video", "Video"], ["document", "Document"], ["location", "Location"], ["carousel", "Carousel"], ["offer", "Limited-time offer"]];
const MEDIA = ["image", "video", "document"];
function validityChoices(cat) {
  const base = [["-1", "Meta's default"]];
  if (cat === "MARKETING") return base.concat([[43200, "12 hours"], [86400, "1 day"], [259200, "3 days"], [604800, "7 days"], [1209600, "14 days"], [2592000, "30 days"]]);
  if (cat === "UTILITY") return base.concat([[60, "1 minute"], [300, "5 minutes"], [1800, "30 minutes"], [3600, "1 hour"], [21600, "6 hours"], [43200, "12 hours"]]);
  return base.concat([[30, "30 seconds"], [60, "1 minute"], [300, "5 minutes"], [900, "15 minutes"]]);
}
const headerPart = (kind, handle, text, sample) => {
  if (MEDIA.includes(kind)) return { type: "HEADER", format: kind.toUpperCase(), ...(handle ? { example: { header_handle: [handle] } } : {}) };
  if (kind === "location") return { type: "HEADER", format: "LOCATION" };
  if ((text || "").trim()) return { type: "HEADER", format: "TEXT", text: text.trim(), ...(/\{\{/.test(text) && (sample || "").trim() ? { example: { header_text: [sample.trim()] } } : {}) };
  return null;
};

// a sample file for Meta's reviewers: from the library to Meta, which answers with a handle
function samplePicker(kind, handle, onchange) {
  const st = { kind, handle: handle || "", busy: false };
  const text = h("span", { class: "small mute" }), box = h("div", { class: "row" });
  const draw = () => text.replaceChildren(st.busy ? "Sending the sample to Meta…" : st.handle ? "✓ Sample is with Meta." : "Meta needs a sample " + st.kind + " to review.");
  box.append(btn("Choose sample", async () => {
    const a = await pickAsset(st.kind, "Sample " + st.kind + " for Meta"); if (!a) return;
    st.busy = true; st.handle = ""; draw();
    try { st.handle = String((await api("templates/upload_sample", { asset_id: a.id, format: st.kind })).handle || ""); }
    catch (e) { toast(e.message, true); }
    st.busy = false; draw(); onchange && onchange();
  }, "small"), text);
  draw();
  return { node: box, get handle() { return st.handle; }, get busy() { return st.busy; }, setKind(k) { if (k !== st.kind) { st.kind = k; st.handle = ""; draw(); } } };
}

function templateEditor(t, done) {
  const comps = (t && t.components) || [], part = type => comps.find(c => c.type === type) || {};
  const head = part("HEADER"), body = part("BODY"), carousel = part("CAROUSEL"), offerC = part("LIMITED_TIME_OFFER");
  let kind = carousel.cards ? "carousel" : offerC.limited_time_offer ? "offer" : head.format && head.format !== "TEXT" ? head.format.toLowerCase() : "text";
  const btnLines = (part("BUTTONS").buttons || (carousel.cards ? (((carousel.cards[0] || {}).components || []).find(c => c.type === "BUTTONS") || {}).buttons : []) || [])
    .filter(b => b.type !== "OTP").map(b => b.type === "QUICK_REPLY" ? b.text : b.type === "COPY_CODE" ? "COPY_CODE|" + (b.example || "") : b.type + "|" + b.text + "|" + (b.url || b.phone_number || "")).join("\n");
  const name = h("input", { value: t ? t.name : "", placeholder: "diwali_offer" });
  const cat = sel([["MARKETING", "Marketing — offers, news, reminders"], ["UTILITY", "Utility — orders, bookings, updates"], ["AUTHENTICATION", "Authentication — one-time codes"]], t ? t.category : "MARKETING", () => redraw());
  const lang = sel([["en_US", "English"], ["en", "English (plain)"], ["en_GB", "English (UK)"], ["hi", "Hindi"], ["gu", "Gujarati"], ["mr", "Marathi"], ["ta", "Tamil"], ["te", "Telugu"], ["kn", "Kannada"], ["bn", "Bengali"], ["ml", "Malayalam"], ["pa", "Punjabi"], ["ur", "Urdu"], ["ar", "Arabic"]], t ? t.language : "en_US");
  const validity = h("select");
  const kindSel = sel(TPL_KINDS, kind, v => { kind = v; if (MEDIA.includes(v)) sample.setKind(v); redraw(); });
  const headerText = h("input", { value: head.format === "TEXT" ? head.text || "" : "", placeholder: "Optional heading. May hold one {{1}}." });
  const headerSample = h("input", { value: ((head.example || {}).header_text || [""])[0], placeholder: "Sample for the heading's {{1}}" });
  const sample = samplePicker(MEDIA.includes(kind) ? kind : "image", ((head.example || {}).header_handle || [""])[0], () => {});
  const offerMedia = sel([["image", "Picture"], ["video", "Video"]], head.format === "VIDEO" ? "video" : "image", v => sample.setKind(v));
  const offerText = h("input", { value: (offerC.limited_time_offer || {}).text || "", maxlength: 16, placeholder: "e.g. Diwali sale (up to 16 letters)" });
  const countdown = h("input", { type: "checkbox", checked: (offerC.limited_time_offer || {}).has_expiration !== false });
  const bodyEl = h("textarea", { rows: 6, placeholder: "Hello {{1}}, our offer on {{2}} ends Friday." }, body.text || "");
  const samples = h("input", { value: (((body.example || {}).body_text || [[]])[0] || []).join(", "), placeholder: "A sample for each {{n}}, separated by commas" });
  const footer = h("input", { value: part("FOOTER").text || "", placeholder: "Optional small grey line" });
  const buttons = h("textarea", { rows: 3, placeholder: "Plain words make a quick reply.\nURL|Visit us|https://… makes a link.\nPHONE_NUMBER|Call us|+9198… makes a call button.\nCOPY_CODE|DIWALI20 makes a copy-code button." }, btnLines);
  // carousel: 2–10 cards, each a picture or video and a short text, sharing the buttons
  const cardKind = sel([["image", "Pictures"], ["video", "Videos"]], (((carousel.cards || [])[0] || {}).components || []).some(c => c.format === "VIDEO") ? "video" : "image", v => cards.forEach(c => c.sample.setKind(v)));
  const cards = [], cardsBox = h("div");
  const addCard = (c = {}) => {
    const cc = c.components || [], hh = cc.find(x => x.type === "HEADER") || {}, bb = cc.find(x => x.type === "BODY") || {};
    const card = { text: h("input", { value: bb.text || "", placeholder: "Short text on this card" }), sample: samplePicker(cardKind.value, ((hh.example || {}).header_handle || [""])[0]) };
    cards.push(card); drawCards();
  };
  const drawCards = () => cardsBox.replaceChildren(...cards.map((c, i) => h("div", { class: "flow-node" }, h("b", null, "Card " + (i + 1)), c.sample.node, c.text)),
    h("div", { class: "row" }, btn("Add a card", () => cards.length < 10 && addCard(), "small"), btn("Remove the last", () => { if (cards.length > 2) { cards.pop(); drawCards(); } }, "small")));
  (carousel.cards || [{}, {}]).forEach(addCard);
  // authentication: Meta writes the words; the business chooses how the code reaches the app
  const otpBtn = (part("BUTTONS").buttons || []).find(b => b.type === "OTP") || {};
  const otp = { mode: sel([["COPY_CODE", "Copy code — the customer copies it"], ["ONE_TAP", "One tap — fills your Android app"], ["ZERO_TAP", "Zero tap — fills it without a tap (Android)"]], otpBtn.otp_type || "COPY_CODE", () => redraw()),
    text: h("input", { value: otpBtn.text || "Copy code" }), autofill: h("input", { value: otpBtn.autofill_text || "Autofill", placeholder: "Autofill button words" }),
    pkg: h("input", { value: otpBtn.package_name || "", placeholder: "com.example.app" }), sig: h("input", { value: otpBtn.signature_hash || "", placeholder: "App signature hash (11 letters)" }),
    terms: h("input", { type: "checkbox", checked: !!otpBtn.zero_tap_terms_accepted }), security: h("input", { type: "checkbox", checked: body.add_security_recommendation !== false }),
    expires: h("input", { type: "checkbox", checked: !!part("FOOTER").code_expiration_minutes }), minutes: h("input", { type: "number", min: 1, max: 90, value: part("FOOTER").code_expiration_minutes || 10, style: "width:80px" }) };
  const fields = h("div"), err = h("div");

  function redraw() {
    const keep = validity.value; validity.replaceChildren(...validityChoices(cat.value).map(([v, l]) => h("option", { value: v }, l)));
    validity.value = keep && [...validity.options].some(o => o.value === keep) ? keep : String(t && t.ttl_seconds || -1); if (!validity.value) validity.value = "-1";
    if (cat.value === "AUTHENTICATION") {
      const m = otp.mode.value;
      fields.replaceChildren(note("Meta writes the words of a code message: “<code> is your verification code.”"), lab("How the code reaches the customer", otp.mode), lab("Button words", otp.text),
        m !== "COPY_CODE" ? h("div", null, lab("Autofill button words", otp.autofill), lab("Android app package", otp.pkg), lab("App signature hash", otp.sig)) : null,
        m === "ZERO_TAP" ? h("label", { class: "check" }, otp.terms, "I accept Meta's zero-tap terms") : null,
        h("label", { class: "check" }, otp.security, "Add “For your security, do not share this code.”"),
        h("div", { class: "row" }, h("label", { class: "check", style: "margin:0" }, otp.expires, "Say the code expires in"), otp.minutes, h("span", null, "minutes")));
      return;
    }
    const media = MEDIA.includes(kind) || kind === "offer";
    fields.replaceChildren(lab("Type", kindSel),
      kind === "text" ? h("div", null, lab("Heading", headerText), lab("Sample for the heading", headerSample)) : null,
      kind === "offer" ? h("div", null, lab("Picture or video", offerMedia), lab("Offer words", offerText), h("label", { class: "check" }, countdown, "Show a countdown to when it ends")) : null,
      media ? lab("Sample for Meta", sample.node) : null,
      kind === "location" ? note("The map pin is chosen when you send it.") : null,
      lab(kind === "carousel" ? "Message above the cards" : "Message", bodyEl), lab("Samples for the {{n}} blanks", samples),
      kind !== "carousel" ? lab("Footer", footer) : null,
      kind === "carousel" ? h("div", null, lab("Cards show", cardKind), cardsBox) : null,
      lab(kind === "carousel" ? "Buttons on every card (up to 2)" : "Buttons", buttons));
  }
  redraw();

  const buttonParts = () => buttons.value.split("\n").map(s => s.trim()).filter(Boolean).map(line => {
    const [k, a, b] = line.split("|").map(s => (s || "").trim());
    if (k === "URL") return { type: "URL", text: a, url: b };
    if (k === "PHONE_NUMBER") return { type: "PHONE_NUMBER", text: a, phone_number: b };
    if (k === "COPY_CODE") return { type: "COPY_CODE", example: a };
    return { type: "QUICK_REPLY", text: line };
  });
  const data = () => {
    const base = { name: name.value.trim(), language: lang.value, category: cat.value };
    if (validity.value !== "-1") base.ttl_seconds = Number(validity.value);
    if (cat.value === "AUTHENTICATION") {
      const m = otp.mode.value, b = { type: "OTP", otp_type: m, text: otp.text.value.trim() };
      if (m !== "COPY_CODE") Object.assign(b, { autofill_text: otp.autofill.value.trim(), package_name: otp.pkg.value.trim(), signature_hash: otp.sig.value.trim() });
      if (m === "ZERO_TAP") b.zero_tap_terms_accepted = otp.terms.checked;
      base.components = [{ type: "BODY", add_security_recommendation: otp.security.checked }, ...(otp.expires.checked ? [{ type: "FOOTER", code_expiration_minutes: Number(otp.minutes.value) }] : []), { type: "BUTTONS", buttons: [b] }];
      return base;
    }
    const c = [], hp = kind === "carousel" ? null : kind === "offer" ? headerPart(offerMedia.value, sample.handle) : headerPart(kind, sample.handle, headerText.value, headerSample.value);
    if (hp) c.push(hp);
    const bp = { type: "BODY", text: bodyEl.value.trim() };
    if (varsOf(bodyEl.value).length) bp.example = { body_text: [samples.value.split(",").map(s => s.trim()).filter(Boolean)] };
    c.push(bp);
    if (kind === "offer") c.push({ type: "LIMITED_TIME_OFFER", limited_time_offer: { text: offerText.value.trim(), has_expiration: countdown.checked } });
    if (kind !== "carousel" && footer.value.trim()) c.push({ type: "FOOTER", text: footer.value.trim() });
    const parts = buttonParts();
    if (kind === "carousel") c.push({ type: "CAROUSEL", cards: cards.map(cd => ({ components: [headerPart(cardKind.value, cd.sample.handle), { type: "BODY", text: cd.text.value.trim() }, ...(parts.length ? [{ type: "BUTTONS", buttons: parts.map(p => ({ ...p })) }] : [])] })) });
    else if (parts.length) c.push({ type: "BUTTONS", buttons: parts });
    base.components = c;
    return base;
  };
  return modal(t && t.id ? "Edit template" : "New template", h("div", null, lab("Name (small letters, numbers and _)", name), lab("Kind", cat), lab("Language", lang),
      lab("Meta may keep trying to deliver it for", validity), fields, err),
    [["Cancel", null], ["Send to Meta", async () => {
      if (sample.busy || cards.some(c => c.sample.busy)) { err.replaceChildren(note("Wait for the sample to reach Meta.", "bad")); return undefined; }
      if (cat.value !== "AUTHENTICATION" && (MEDIA.includes(kind) || kind === "offer") && !sample.handle) { err.replaceChildren(note("Choose a sample file for Meta first.", "bad")); return undefined; }
      if (kind === "carousel" && cat.value !== "AUTHENTICATION" && cards.some(c => !c.sample.handle)) { err.replaceChildren(note("Every card needs a sample " + cardKind.value + ".", "bad")); return undefined; }
      try {
        const d = data(), lint = await api("templates/lint", d), bad = (lint.issues || []).filter(i => i.severity === "error");
        if (bad.length) { err.replaceChildren(...bad.map(i => note(i.message, "bad"))); return undefined; }
        await api("templates/create", d);
        toast("Sent to Meta. It usually takes a few minutes to approve."); if (done) done(); return true;
      } catch (e) { err.replaceChildren(note(e.message, "bad")); return undefined; }
    }, "primary"]]);
}

// a template drawn as a WhatsApp message; sample(n) fills blank {{n}}
function waBubble(t, sample = n => "{{" + n + "}}") {
  const comps = t.components || [], part = k => comps.find(c => c.type === k) || {}, hd = part("HEADER"), fill = x => String(x || "").replace(/\{\{\s*(\w+)\s*\}\}/g, (_, n) => sample(n));
  const icon = { IMAGE: "🖼  Picture", VIDEO: "🎬  Video", DOCUMENT: "📄  Document", LOCATION: "📍  Map pin" }[hd.format];
  const buttons = part("BUTTONS").buttons || [], cards = part("CAROUSEL").cards || [];
  return h("div", { class: "wa" }, h("div", { class: "bubble out wa-msg" },
      icon ? h("div", { class: "wa-media" }, icon) : hd.text ? h("b", null, fill(hd.text)) : null,
      h("div", null, fill(part("BODY").text) || h("span", { class: "faint" }, "Your message")),
      part("FOOTER").text ? h("small", { style: "text-align:left" }, part("FOOTER").text) : null),
    cards.length ? h("div", { class: "row", style: "align-self:flex-end" }, cards.map((c, i) => h("div", { class: "wa-card" }, h("div", { class: "wa-media" }, "Card " + (i + 1)), ((c.components || []).find(x => x.type === "BODY") || {}).text || ""))) : null,
    buttons.length ? h("div", { class: "wa-buttons" }, buttons.map(b => h("span", null, (b.type === "URL" ? "↗ " : b.type === "PHONE_NUMBER" ? "✆ " : "↩ ") + (b.text || "Copy code")))) : null);
}

// what a template needs when it is sent: header file, URL-button endings (keys 100+i), carousel card files
const headerMedia = t => { const hp = (t.components || []).find(c => c.type === "HEADER"); return hp && MEDIA.includes(String(hp.format || "").toLowerCase()) ? hp.format.toLowerCase() : ""; };
function mediaField(kind) {
  const st = { asset: null }, link = h("input", { placeholder: "or a web address of the " + kind }), shown = h("span", { class: "small mute" }, "No file chosen");
  return { st, link, node: h("div", null, h("div", { class: "row" }, btn("Choose " + kind, async () => { const a = await pickAsset(kind); if (a) { st.asset = a; shown.textContent = a.filename; } }, "small"), shown), link),
           value() { return st.asset ? { asset_id: st.asset.id } : link.value.trim() ? { link: link.value.trim() } : null; } };
}

async function sendTemplate(contact, done) {
  const all = ((await api("templates/list")).templates || []).filter(t => t.status === "APPROVED");
  if (!all.length) return info("No approved template", "Make a template in the Templates tab and wait for Meta to approve it.");
  const pick = h("select", null, all.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
  const blanks = h("div"), preview = h("div", { class: "preview" });
  let mf = null;
  const draw = () => {
    const t = all[pick.value], body = bodyText(t), m = headerMedia(t);
    mf = m ? mediaField(m) : null;
    blanks.replaceChildren(...(mf ? [lab("Header " + m, mf.node)] : []),
      ...varsOf(body).map(i => field({ key: "v" + i, label: "{{" + i + "}}", value: i === "1" && contact.name ? contact.name.split(" ")[0] : "" })),
      ...urlButtons(t).map(i => field({ key: "u" + i, label: "Link ending for button " + (Number(i) + 1) })));
    drawP();
  };
  const drawP = () => preview.replaceChildren(waBubble(all[pick.value], n => (blanks.querySelector(`[name="v${n}"]`) || {}).value || "{{" + n + "}}"));
  blanks.addEventListener("input", drawP);
  pick.onchange = draw; draw();
  await modal("Send a template to " + (contact.name || "this person"), h("div", null, lab("Template", pick), blanks, lab("Preview", preview)),
    [["Cancel", null], ["Send", async d => {
      const t = all[pick.value], get = k => (d.querySelector(`[name="${k}"]`) || {}).value || "", hv = mf && mf.value();
      if (mf && !hv) { toast("Choose the header " + headerMedia(t) + ".", true); return undefined; }
      const r = await act("messages/send_template", { contact_id: contact.id, template_name: t.name, language: t.language || "en_US",
        body: varsOf(bodyText(t)).map(i => get("v" + i)), header: [], buttons: Object.fromEntries(urlButtons(t).map(i => [String(i), get("u" + i)])),
        header_link: hv && hv.link || null, header_asset_id: hv && hv.asset_id || null }, "Sent.");
      if (r) { if (done) done(); return true; }
    }, "primary"]]);
}

// ═════════════════════════════ Campaigns: repeating, header files, local time ═════════════════════════════
const DAY_NAMES = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" };
function ruleWords(r) {
  if (!r) return "";
  let w = r.freq === "daily" ? "Every day at " + r.time : r.freq === "weekly" ? "Every " + (r.days || []).map(d => DAY_NAMES[d] || d).join(", ").replace(/, ([^,]*)$/, " and $1") + " at " + r.time
    : "On day " + r.day + " of every month at " + r.time;
  return w + (r.until ? ", until " + r.until : "");
}

async function newCampaign(start = {}) {
  let templates = [], segments = [], tags = [], attrs = [], numbers = [];
  try {
    [templates, segments, tags, attrs, numbers] = await Promise.all([api("templates/list").then(r => (r.templates || []).filter(t => t.status === "APPROVED")),
      api("segments/list").then(r => r.segments || []), api("tags/list").then(r => (r.tags || []).map(t => t.name)), api("attributes/list").then(r => r.attributes || []),
      api("numbers/list").then(r => r.numbers || []).catch(() => [])]);
  } catch (e) { return toast(e.message, true); }
  if (!templates.length) return info("No approved template", "A campaign sends an approved template. Make one in the Templates tab first.");
  const name = h("input", { value: start.name || "" }), tpl = h("select", null, templates.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
  const fromNum = numbers.length > 1 ? sel([["", "Choose a number"], ...numbers.map(n => [n.id, n.display])], "") : null;
  const who = h("select", null, start.retarget ? h("option", { value: "retarget" }, "From the earlier campaign") : null, h("option", { value: "all" }, "Everyone who can be messaged"),
    segments.map(s => h("option", { value: "seg:" + s.id }, "Saved group: " + s.name)), h("option", { value: "tags" }, "People with tags…"));
  const tagBox = h("input", { placeholder: "Tags, separated by commas. You use: " + tags.join(", "), hidden: true });
  who.onchange = () => tagBox.hidden = who.value !== "tags";
  const blanks = h("div"), preview = h("div", { class: "preview" });
  const SOURCES = [["first_name", "First name"], ["name", "Full name"], ["mobile", "Mobile number"], ["attribute", "A detail…"], ["static", "The same words for everyone"], ["tracked_link", "A link (we count clicks)"]];
  let mf = null;
  const blankRow = (key, label, first) => {
    const src = h("select", { name: "src" + key }, SOURCES.map(([v, l]) => h("option", { value: v, selected: first ? v === "first_name" : v === "static" }, l)));
    const val = h("input", { name: "val" + key, placeholder: "Words, detail name or link", list: "attrList" }), fb = h("input", { name: "fb" + key, placeholder: "If missing, say… (e.g. there)" });
    return h("div", { class: "blank" }, h("b", null, label), src, val, fb);
  };
  const drawBlanks = () => {
    const t = templates[tpl.value], body = bodyText(t), m = headerMedia(t);
    mf = m ? mediaField(m) : null;
    blanks.replaceChildren(...(mf ? [lab("Header " + m + " (the same for everyone)", mf.node)] : []), ...varsOf(body).map(n => blankRow(n, "{{" + n + "}}", n === "1")),
      ...urlButtons(t).map(i => blankRow(String(100 + i), "Button " + (i + 1))), h("datalist", { id: "attrList" }, attrs.map(a => h("option", { value: a.key }))));
  };
  // the message as the customer will see it, with the blanks filled by a sample person
  const drawPreview = () => {
    const t = templates[tpl.value], comps = t.components || [], part = k => comps.find(c => c.type === k) || {};
    const sample = n => { const q = k => (blanks.querySelector(`[name=${k}${n}]`) || {}).value || "";
      return ({ first_name: "Asha", name: "Asha Patel", mobile: "+91 98765 43210", attribute: "‹" + (q("val") || "detail") + "›", tracked_link: q("val") || "https://…", static: q("val") || "…" })[q("src")] || "…"; };
    preview.replaceChildren(waBubble(t, sample));
  };
  blanks.addEventListener("input", drawPreview); blanks.addEventListener("change", drawPreview);
  tpl.onchange = () => { drawBlanks(); drawPreview(); }; drawBlanks();
  const whenSel = sel([["now", "Send now"], ["later", "At a time I choose"], ["repeat", "Repeat"]], "now", () => drawWhen());
  const at = h("input", { type: "datetime-local" });
  const freq = sel([["daily", "Every day"], ["weekly", "Every week"], ["monthly", "Every month"]], "weekly", () => drawWhen());
  const rtime = h("input", { type: "time", value: "10:00" }), mday = h("input", { type: "number", min: 1, max: 28, value: 1, style: "width:80px" });
  const days = Object.fromEntries(Object.keys(DAY_NAMES).map(k => [k, h("input", { type: "checkbox", checked: k === "mon" })]));
  const untilOn = h("input", { type: "checkbox" }), until = h("input", { type: "date", value: new Date(Date.now() + 90 * 864e5).toISOString().slice(0, 10) });
  const localOn = h("input", { type: "checkbox" }), localTime = h("input", { type: "time", value: "10:00" });
  const whenBox = h("div");
  function drawWhen() {
    const m = whenSel.value;
    whenBox.replaceChildren(m === "later" ? at : null,
      m === "repeat" ? h("div", { class: "card" }, freq, lab("At", rtime),
        freq.value === "weekly" ? h("div", { class: "row" }, Object.entries(days).map(([k, b]) => h("label", { class: "check", style: "margin:0" }, b, DAY_NAMES[k].slice(0, 3)))) : null,
        freq.value === "monthly" ? lab("On day of the month", mday) : null,
        h("div", { class: "row" }, h("label", { class: "check", style: "margin:0" }, untilOn, "Stop repeating on"), until)) : null,
      m !== "repeat" ? h("div", { class: "row" }, h("label", { class: "check", style: "margin:0" }, localOn, "Send at the same time of day in each person's own time zone:"), localTime) : null);
  }
  drawWhen(); drawPreview();
  const rule = () => {
    const r = { freq: freq.value, time: rtime.value, tz: "Asia/Kolkata" };
    if (r.freq === "weekly") r.days = Object.keys(days).filter(k => days[k].checked);
    if (r.freq === "monthly") r.day = Number(mday.value);
    if (untilOn.checked) r.until = until.value;
    return r;
  };
  const retry = h("input", { type: "checkbox", checked: true }), err = h("div");
  // three short steps, the preview always beside them
  const steps = [h("div", null, lab("Template", tpl), lab("Fill the blanks", blanks), lab("Name (only you see it)", name), fromNum ? lab("Send from", fromNum) : null),
    h("div", null, lab("Who gets it", who, tagBox)),
    h("div", null, lab("When", whenSel, whenBox), h("label", { class: "check" }, retry, "Try failed messages again (3 times, an hour apart)"))];
  const dots = h("div", { class: "steps" }), titles = ["1 · Message", "2 · Who", "3 · When"];
  let step = 0;
  const show = () => {
    steps.forEach((x, i) => x.hidden = i !== step);
    dots.replaceChildren(...titles.map((t, i) => h("span", { class: i === step ? "cur" : i < step ? "done" : "" }, t)));
    const foot = document.querySelector("dialog:last-of-type .foot"); if (!foot) return;
    const [, back, next] = foot.querySelectorAll("button");
    back.hidden = step === 0; next.textContent = step < 2 ? "Next" : "Check cost and send";
  };
  setTimeout(show, 0);
  await modal("New campaign", h("div", { class: "wizard" }, h("div", null, dots, ...steps, err), h("div", null, h("div", { class: "small mute", style: "margin-bottom:6px" }, "How it will look"), preview)),
    [["Cancel", null], ["Back", () => { step = Math.max(0, step - 1); show(); return undefined; }], ["Next", async d => {
      if (step < 2) { step++; show(); return undefined; }
      const t = templates[tpl.value], variables = {}, say = m => { err.replaceChildren(note(m, "bad")); return undefined; };
      for (const n of [...varsOf(bodyText(t)), ...urlButtons(t).map(i => String(100 + i))]) {
        const src = d.querySelector(`[name=src${n}]`).value, val = d.querySelector(`[name=val${n}]`).value.trim(), fb = d.querySelector(`[name=fb${n}]`).value.trim();
        variables[n] = ["first_name", "name", "mobile"].includes(src) ? { source: "field", field: src, ...(fb && src !== "mobile" ? { default: fb } : {}) }
          : src === "attribute" ? { source: "attribute", key: val, ...(fb ? { default: fb } : {}) } : src === "tracked_link" ? { source: "tracked_link", target: val } : { source: "static", value: val };
      }
      if (mf) { const hv = mf.value(); if (!hv) return say("Choose the header " + headerMedia(t) + "."); variables.header = hv; }
      if (fromNum && !fromNum.value) return say("You have more than one WhatsApp number. Choose which one sends this campaign.");
      let audience = {};
      if (who.value === "retarget") { const r = start.retarget, leaf = { field: "campaign", op: r.action, campaign: String(r.campaign_id) };
        audience = { filter: r.negate ? { not: leaf } : leaf, segment_name: name.value.trim() || "Earlier campaign" }; }
      else if (who.value.startsWith("seg:")) { const s = segments.find(x => "seg:" + x.id === who.value); audience = { segment_id: s.id, segment_name: s.name }; }
      else if (who.value === "tags") audience = { tags: tagBox.value.split(",").map(s => s.trim()).filter(Boolean) };
      const data = { template_name: t.name, language: t.language || "en_US", audience, variables, retry: retry.checked ? { max: 3, delay_minutes: 60 } : { max: 0 } };
      if (fromNum) data.number_id = fromNum.value;
      if (whenSel.value === "repeat") {
        const r = rule();
        if (r.freq === "weekly" && !r.days.length) return say("Choose the days of the week.");
        const label = name.value.trim() || t.name + " · repeating";
        try {
          const draft = await api("campaigns/create", { ...data, name: label });
          setTimeout(() => startRepeat(label, data, r, draft.campaign_id), 0); return true;
        } catch (e) { return say(e.message); }
      }
      data.name = name.value.trim() || t.name + " · " + new Date().toLocaleString();
      if (whenSel.value === "later") { if (!at.value) return say("Choose when to send it."); data.schedule_at = at.value + ":00"; data.timezone = "Asia/Kolkata"; }
      if (localOn.checked) { data.local_time = localTime.value; data.timezone = data.timezone || "Asia/Kolkata"; }
      try { const r = await api("campaigns/create", data); setTimeout(() => preflightAndLaunch(r.campaign_id), 0); return true; }
      catch (e) { return say(e.message); }
    }, "primary"]]);
}

// a repeating campaign: check the recipe once (who and what it costs today), then hand the rule to the server
async function startRepeat(label, config, r, draftId) {
  let p;
  try { p = (await api("campaigns/preflight", { campaign_id: draftId })).preflight; } catch (e) { return toast(e.message, true); }
  const cost = p.cost || {};
  const yes = await modal(p.ok ? "Start repeating?" : "Fix these first", h("div", null,
      h("p", null, h("b", null, ruleWords(r))),
      h("div", { class: "stats" }, statBox(p.recipients, "people today"), statBox(rupees(cost.total), "each time, about, with GST")),
      ...(p.blocking || []).map(b => note(b.message, "bad")), ...(p.warnings || []).map(w => note(w.message)),
      h("p", { class: "small mute" }, "A new campaign is made and checked each time, and you can stop it whenever you like.")),
    p.ok ? [["Not now", false], ["Start repeating", true, "primary"]] : [["Close", false]]);
  api("campaigns/cancel", { campaign_id: draftId }).catch(() => {});        // the check's draft is never sent
  if (!yes) return;
  if (await act("schedules/create", { name: label.slice(0, 80), config, rule: r }, "It will repeat — " + ruleWords(r) + ".")) go("campaigns");
}

PAGES.campaigns.render = async function (root, args) {
  if (args.campaign_id) return campaignReport(root, args.campaign_id);
  const [list, sch] = await Promise.all([api("campaigns/list").then(r => r.campaigns || []), api("schedules/list").then(r => r.schedules || []).catch(() => [])]);
  root.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A campaign sends one approved template to many people at once."),
      btn("Settings", campaignSettings), btn("New campaign", () => newCampaign(), "primary")),
    sch.length ? h("div", { class: "card" }, h("h3", null, "Repeating"), table([["Name", s => h("b", null, s.name)], ["When", s => ruleWords(s.rule)],
      ["Next", s => s.enabled ? (s.next_run_at ? new Date(s.next_run_at).toLocaleString() : "") : pill("Paused")], ["Sent so far", s => (s.runs || 0) + " times"],
      ["", s => h("div", { class: "row" }, s.last_error ? pill("Last run failed", "bad") : null,
        h("label", { class: "check", style: "margin:0" }, h("input", { type: "checkbox", checked: !!s.enabled, onchange: e => act("schedules/set_enabled", { schedule_id: s.id, enabled: e.target.checked }, e.target.checked ? "Repeating again." : "Paused.").then(() => go("campaigns")) }), "On"),
        btn("Stop", async () => { if (await confirmIt("Stop “" + s.name + "”?", "Campaigns already sent stay in your history.", "Stop repeating", "danger") && await act("schedules/delete", { schedule_id: s.id }, "Stopped.")) go("campaigns"); }, "small danger"))]], sch)) : null,
    table([["Name", c => h("b", null, c.name)], ["Template", c => c.template_name], ["Status", c => status(c.status)],
           ["Sent", c => (c.sent || 0) + " / " + (c.total || 0) + (c.failed ? " · " + c.failed + " failed" : "")],
           ["When", c => c.schedule_at && c.status === "scheduled" ? "Goes " + new Date(c.schedule_at).toLocaleString() : when(c.created_at)],
           ["", c => h("div", { class: "row" },
             c.status === "sending" ? btn("Pause", async () => { if (await act("campaigns/pause", { campaign_id: c.id }, "Paused.")) go("campaigns"); }, "small") : null,
             c.status === "paused" ? btn("Resume", async () => { if (await act("campaigns/resume", { campaign_id: c.id }, "Sending again.")) go("campaigns"); }, "small") : null,
             c.status === "draft" ? btn("Check and send", () => preflightAndLaunch(c.id), "small") : null,
             ["scheduled", "sending", "paused", "draft"].includes(c.status) ? btn("Cancel", async () => { if (await confirmIt("Cancel " + c.name + "?", "Messages not sent yet are not sent.", "Cancel campaign", "danger") && await act("campaigns/cancel", { campaign_id: c.id }, "Cancelled.")) go("campaigns"); }, "small danger") : null)]],
      list, c => go("campaigns", { campaign_id: c.id })));
};

// ═════════════════════════════ Ads: connect + full targeting ═════════════════════════════
async function adsConnect(body) {
  const r = await act("ads/connect_start", {});
  if (!r) return;
  openOutside(r.url);
  const wait = h("div", null, note("Facebook opened in a new tab. Say yes there and come back; this page notices by itself."));
  body.replaceChildren(wait, btn("Paste the details instead", () => adsManual(body), "small link"));
  const timer = setInterval(async () => {
    let s; try { s = await api("ads/connect_status", { state: r.state }); } catch (e) { clearInterval(timer); return wait.replaceChildren(note(e.message, "bad")); }
    if (s.error) { clearInterval(timer); return wait.replaceChildren(note(s.error, "bad")); }
    if (s.status !== "ready" || !s.options) return;
    clearInterval(timer);
    const o = s.options;
    const v = await form("Which ad account and Page?", [{ key: "ad_account_id", label: "Ad account", type: "select", options: (o.accounts || []).map(a => [a.id, a.name + " (" + a.currency + ")"]) },
      { key: "page_id", label: "Facebook Page the ads come from", type: "select", options: (o.pages || []).map(p => [p.id, p.name]) }], "Connect", null, "Signed in as " + (o.user || "you") + ".");
    if (v && await act("ads/connect_choose", { state: r.state, ...v }, "Ad account connected.")) go("ads");
  }, 3000);
}
async function adsManual(body) {
  const v = await form("Connect an ad account by hand", [{ key: "ad_account_id", label: "Ad account ID (from Ads Manager)", required: true }, { key: "page_id", label: "Facebook Page ID", required: true },
    { key: "token", label: "Access token for this ad account", type: "password", required: true }, { key: "name", label: "A name for it" }], "Connect");
  if (v && await act("ads/connect", v, "Ad account connected.")) go("ads");
}
// search Meta for places, interests or behaviours; the chosen ones show as removable pills
function searchPicker(kind, accountOf, placeholder) {
  const chosen = [], box = h("div", { class: "row" }), results = h("div"), q = h("input", { placeholder });
  const key = x => x.key || x.id;
  const draw = () => box.replaceChildren(...chosen.map((x, i) => h("span", { class: "pill info" }, x.name + (x.type && kind === "geo" ? " · " + x.type : "") + " ", h("a", { href: "#", onclick: e => { e.preventDefault(); chosen.splice(i, 1); draw(); } }, "✕"))));
  const find = async () => {
    if (q.value.trim().length < 2) return;
    try {
      const r = (await api("ads/search", { account_id: accountOf(), kind, q: q.value.trim(), limit: 10 })).results || [];
      results.replaceChildren(...(r.length ? r.map(x => h("div", { class: "row small" }, h("span", { class: "grow" }, x.name + (x.detail ? " · " + x.detail : "")),
        x.size ? h("span", { class: "mute" }, count(x.size[0]) + "–" + count(x.size[1])) : null,
        btn("Add", () => { if (!chosen.some(c => key(c) === key(x))) { chosen.push(x); draw(); } }, "small"))) : [h("p", { class: "small mute" }, "Nothing found. Try another word.")]));
    } catch (e) { results.replaceChildren(note(e.message, "bad")); }
  };
  q.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); find(); } };
  return { chosen, node: h("div", null, h("div", { class: "row" }, q, btn("Search", find, "small")), results, box) };
}
async function newAd(accounts, done) {
  const audiences = await api("audiences/list").then(r => r.audiences || []).catch(() => []);
  const CTA = { website: [["LEARN_MORE", "Learn more"], ["SHOP_NOW", "Shop now"], ["SIGN_UP", "Sign up"], ["CONTACT_US", "Contact us"], ["GET_QUOTE", "Get a quote"], ["BOOK_TRAVEL", "Book now"], ["APPLY_NOW", "Apply now"], ["DOWNLOAD", "Download"], ["ORDER_NOW", "Order now"], ["SUBSCRIBE", "Subscribe"], ["GET_OFFER", "Get offer"]],
    leadform: [["SIGN_UP", "Sign up"], ["LEARN_MORE", "Learn more"], ["GET_QUOTE", "Get a quote"], ["APPLY_NOW", "Apply now"], ["SUBSCRIBE", "Subscribe"], ["CONTACT_US", "Contact us"]] };
  let kind = "ctwa";
  const account = sel(accounts.map(a => [a.id, (a.name || a.ad_account_id || a.id) + (a.currency ? " · " + a.currency : "")]), accounts[0].id);
  const accountOf = () => account.value;
  const kindSel = sel([["ctwa", "A chat on WhatsApp — people tap and a chat opens"], ["website", "Visits to my website"], ["leadform", "A form on Facebook — people leave their details"]], kind, v => { kind = v; drawKind(); });
  const f = { name: h("input"), message: h("textarea", { rows: 3 }), headline: h("input"), description: h("input"), cta: h("select"),
    number: h("input", { placeholder: "Your WhatsApp number, e.g. 919876543210" }), welcome: h("input", { value: "Hi! I saw your ad and would like to know more." }),
    breakers: h("textarea", { rows: 3, placeholder: "Up to 4 questions people can tap, one per line" }),
    link: h("input", { placeholder: "https://…" }), pixel: h("input", { placeholder: "Meta pixel ID (optional)" }), landing: h("input", { type: "checkbox" }),
    privacy: h("input", { placeholder: "Your privacy policy page (needed)" }), thanks: h("input", { placeholder: "Thank-you page (optional)" }), customQ: h("input", { placeholder: "Your own question (optional)" }),
    countries: h("input", { value: "IN" }), ageMin: h("input", { type: "number", value: 18, min: 18, max: 65, style: "width:80px" }), ageMax: h("input", { type: "number", value: 65, min: 18, max: 65, style: "width:80px" }),
    gender: sel([["", "Everyone"], ["1", "Men"], ["2", "Women"]], ""), daily: h("input", { type: "number", value: 300, min: 1 }), total: h("input", { type: "number", value: 5000, min: 1 }),
    budgetKind: sel([["daily", "A budget per day"], ["total", "A total budget"]], "daily", () => drawBudget()), startNow: h("input", { type: "checkbox", checked: true }),
    start: h("input", { type: "datetime-local" }), endOn: h("input", { type: "checkbox" }), end: h("input", { type: "datetime-local" }), autoPlace: h("input", { type: "checkbox", checked: true, onchange: () => drawPlaces() }) };
  const qs = Object.fromEntries([["FULL_NAME", "Full name"], ["PHONE", "Phone"], ["EMAIL", "Email"], ["CITY", "City"], ["COMPANY_NAME", "Company"]].map(([k, l]) => [k, { l, b: h("input", { type: "checkbox", checked: k === "FULL_NAME" || k === "PHONE" }) }]));
  const plat = Object.fromEntries([["facebook", "Facebook"], ["instagram", "Instagram"], ["audience_network", "Audience Network (other apps)"], ["messenger", "Messenger"]].map(([k, l]) => [k, { l, b: h("input", { type: "checkbox", checked: k === "facebook" || k === "instagram" }) }]));
  const aud = audiences.map(a => ({ a, show: h("input", { type: "checkbox" }), hide: h("input", { type: "checkbox" }) }));
  const places = searchPicker("geo", accountOf, "A city, state or country"), interests = searchPicker("interests", accountOf, "e.g. Real estate"), behaviours = searchPicker("behaviors", accountOf, "e.g. Small business owners");
  let picture = null; const picName = h("span", { class: "small mute" }, "No picture");
  const kindBox = h("div"), budgetBox = h("div"), placeBox = h("div"), estimate = h("span", { class: "small mute" }), err = h("div");
  function drawKind() {
    f.cta.replaceChildren(...(CTA[kind] || []).map(([v, l]) => h("option", { value: v }, l)));
    kindBox.replaceChildren(...(kind === "ctwa" ? [lab("WhatsApp number", f.number), lab("First message, filled in for them", f.welcome), lab("Questions to tap", f.breakers)]
      : kind === "website" ? [lab("Web page", f.link), lab("Button", f.cta), lab("Description", f.description), lab("Pixel", f.pixel), h("label", { class: "check" }, f.landing, "Aim for page views, not clicks")]
      : [lab("Button", f.cta), lab("Description", f.description), lab("Questions on the form", h("div", { class: "row" }, Object.values(qs).map(q => h("label", { class: "check", style: "margin:0" }, q.b, q.l)))),
         f.customQ, lab("Privacy policy page", f.privacy), lab("Thank-you page", f.thanks)]));
  }
  function drawBudget() {
    const total = f.budgetKind.value === "total";
    budgetBox.replaceChildren(f.budgetKind, total ? lab("Total (₹)", f.total) : lab("Per day (₹)", f.daily),
      h("div", { class: "row" }, h("label", { class: "check", style: "margin:0" }, f.startNow, "Start as soon as it is approved"), f.start),
      h("div", { class: "row" }, total ? h("span", null, "Ends") : h("label", { class: "check", style: "margin:0" }, f.endOn, "End on"), f.end));
  }
  const drawPlaces = () => placeBox.replaceChildren(h("label", { class: "check" }, f.autoPlace, "Let Meta choose where it shows (recommended, usually cheapest)"),
    f.autoPlace.checked ? null : h("div", { class: "row" }, Object.values(plat).map(p => h("label", { class: "check", style: "margin:0" }, p.b, p.l))));
  drawKind(); drawBudget(); drawPlaces();
  const targeting = () => {
    const geo = {};
    if (places.chosen.length) {
      for (const [type, k] of [["city", "cities"], ["region", "regions"]]) { const x = places.chosen.filter(p => p.type === type).map(p => ({ key: p.key })); if (x.length) geo[k] = x; }
      const c = places.chosen.filter(p => p.type === "country").map(p => p.key); if (c.length) geo.countries = c;
    } else geo.countries = f.countries.value.split(",").map(s => s.trim().toUpperCase()).filter(Boolean);
    const t = { geo_locations: geo, age_min: Number(f.ageMin.value), age_max: Number(f.ageMax.value) };
    if (f.gender.value) t.genders = [Number(f.gender.value)];
    if (interests.chosen.length) t.interests = interests.chosen.map(x => ({ id: x.id, name: x.name || "" }));
    if (behaviours.chosen.length) t.behaviors = behaviours.chosen.map(x => ({ id: x.id, name: x.name || "" }));
    const shown = aud.filter(x => x.show.checked).map(x => ({ id: x.a.meta_id })), hidden = aud.filter(x => x.hide.checked).map(x => ({ id: x.a.meta_id }));
    if (shown.length) t.custom_audiences = shown;
    if (hidden.length) t.excluded_custom_audiences = hidden;
    if (!f.autoPlace.checked) { const p = Object.keys(plat).filter(k => plat[k].b.checked); if (p.length) t.publisher_platforms = p; }
    return t;
  };
  const stamp = v => v ? v + ":00+0530" : null;
  const section = (title, ...kids) => h("div", { class: "card" }, h("h3", null, title), ...kids);
  await modal("New ad", h("div", null,
      section("What it does", lab("Ad account", account), lab("People should", kindSel), lab("Name (only you see it)", f.name)),
      section("The ad", lab("Ad text", f.message), lab("Headline", f.headline), lab("Picture", h("div", { class: "row" }, btn("Choose picture", async () => { const a = await pickAsset("image"); if (a) { picture = a; picName.textContent = a.filename; } }, "small"), picName)), kindBox),
      section("Who sees it", lab("Countries (codes, used when no place is chosen)", f.countries), lab("Places", places.node),
        h("div", { class: "row" }, h("span", null, "Age"), f.ageMin, h("span", null, "to"), f.ageMax, h("span", null, "Gender"), f.gender),
        lab("Interests", interests.node), lab("Behaviours", behaviours.node),
        aud.length ? lab("Your lists", h("div", null, aud.map(x => h("div", { class: "row" }, h("label", { class: "check grow", style: "margin:0" }, x.show, x.a.name), h("label", { class: "check", style: "margin:0" }, x.hide, "keep away"))))) : null,
        lab("Where it shows", placeBox),
        h("div", { class: "row" }, btn("How many people?", async () => {
          estimate.textContent = "Asking Meta…";
          try { const e = (await api("ads/estimate", { account_id: accountOf(), targeting: targeting(), kind })).estimate || {};
            estimate.textContent = e.ready === false || e.daily_low == null ? "Meta cannot say yet for this audience." : `About ${count(e.daily_low)} people a day, ${count(e.monthly_low)} to ${count(e.monthly_high)} a month.`; }
          catch (e) { estimate.textContent = e.message; }
        }, "small"), estimate)),
      section("Budget and dates", budgetBox), err),
    [["Cancel", null], ["Make the ad (it starts paused)", async () => {
      const say = m => { err.replaceChildren(note(m, "bad")); return undefined; };
      if (!f.name.value.trim() || !f.message.value.trim()) return say("Give it a name and ad text.");
      const data = { kind, account_id: accountOf(), name: f.name.value.trim(), targeting: targeting(), message: f.message.value.trim(), headline: f.headline.value.trim() };
      const total = f.budgetKind.value === "total";
      if (total) { if (!f.end.value) return say("A total budget needs an end date."); data.lifetime_budget = Math.round(Number(f.total.value) * 100); }
      else data.daily_budget = Math.round(Number(f.daily.value) * 100);
      if (total || f.endOn.checked) data.end_time = stamp(f.end.value);
      if (!f.startNow.checked) data.start_time = stamp(f.start.value);
      if (kind === "ctwa") Object.assign(data, { whatsapp_number: f.number.value.trim(), welcome_text: f.welcome.value.trim(), ice_breakers: f.breakers.value.split("\n").map(s => s.trim()).filter(Boolean).slice(0, 4) });
      else if (kind === "website") { Object.assign(data, { link: f.link.value.trim(), cta: f.cta.value || "LEARN_MORE", description: f.description.value.trim() }); if (f.pixel.value.trim()) { data.pixel_id = f.pixel.value.trim(); if (f.landing.checked) data.optimize_for = "landing_page_views"; } }
      else { const questions = Object.keys(qs).filter(k => qs[k].b.checked).map(type => ({ type })); if (f.customQ.value.trim()) questions.push({ type: "CUSTOM", label: f.customQ.value.trim() });
        Object.assign(data, { cta: f.cta.value || "SIGN_UP", description: f.description.value.trim(), form: { questions, privacy_url: f.privacy.value.trim(), thank_you_url: f.thanks.value.trim() } }); }
      try {
        if (picture) data.image_hash = (await api("ads/upload_image", { account_id: accountOf(), asset_id: picture.id })).hash;
        await api("ads/create", data);
      } catch (e) { return say(e.message); }
      toast("Made. It starts paused: press Start when you are ready."); done(); return true;
    }, "primary"]]);
}

// ═════════════════════════════ Flows: the picture (boxes and arrows) ═════════════════════════════
const NODE_W = 236, NEXT_KEYS = ["next", "on_success", "on_error", "on_timeout", "else", "on_paid", "on_failed", "on_submit", "default"];
const GROUP = { send_text: "#C8161D", media: "#C8161D", send_location: "#C8161D", template: "#C8161D", buttons: "#1F7A3A", list: "#1F7A3A", ask: "#1F7A3A", location_request: "#1F7A3A",
  condition: "#9A6B00", delay: "#9A6B00", set_attribute: "#57534E", add_tag: "#57534E", remove_tag: "#57534E", api_request: "#6d4fc2", webhook: "#6d4fc2", capi_event: "#6d4fc2", jump_flow: "#6d4fc2",
  send_products: "#b0651a", send_form: "#b0651a", request_payment: "#b0651a", handoff: "#8B1A1A", agent: "#8B1A1A", end: "#8B1A1A" };
const choiceItems = n => [...(n.options || []), ...(n.rows || []), ...(n.rules || []), ...((n.sections || []).flatMap(s => s.rows || []))].filter(i => i && typeof i === "object");
// every way out of a step: [{label, get(), set(v)}]
function exits(n) {
  const out = choiceItems(n).map(i => ({ label: i.title || i.id || "choice", get: () => i.next || "", set: v => { if (v) i.next = v; else delete i.next; } }));
  for (const k of NEXT_KEYS) if (k in n || (k === "next" && !["buttons", "list", "end", "condition"].includes(n.type)))
    out.push({ label: k === "next" ? "then" : k.replace(/_/g, " "), get: () => n[k] || "", set: v => { if (v) n[k] = v; else delete n[k]; } });
  return out;
}
function autoLayout(graph) {
  const nodes = graph.nodes || {}, ids = (graph.order && graph.order.length ? graph.order : Object.keys(nodes)).filter(k => nodes[k]), placed = graph.layout || {};
  const depth = {}, q = nodes[graph.entry] ? [graph.entry] : [];
  if (q.length) depth[graph.entry] = 0;
  while (q.length) { const cur = q.shift(); for (const e of exits(nodes[cur])) { const t = e.get(); if (nodes[t] && !(t in depth)) { depth[t] = depth[cur] + 1; q.push(t); } } }
  const tail = Math.max(-1, ...Object.values(depth)) + 1, cols = {}, out = {};
  ids.forEach(id => { if (!(id in depth)) depth[id] = tail; (cols[depth[id]] = cols[depth[id]] || []).push(id); });
  for (const [d, list] of Object.entries(cols)) { let y = 0; for (const id of list) { out[id] = placed[id] || [d * (NODE_W + 70), y]; y += nodeH(nodes[id]) + 30; } }
  return out;
}
const nodeH = n => 26 + 38 + exits(n).length * 21 + 8;

function flowCanvas(graph, onPick, onChange) {
  const NS = "http://www.w3.org/2000/svg", S = (tag, a = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); return e; };
  const svg = S("svg", { class: "flowsvg" }), world = S("g"), lines = S("g"), cards = S("g");
  const defs = S("defs"), mk = S("marker", { id: "arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" });
  mk.append(S("path", { d: "M0,0 L10,5 L0,10 z", fill: "#78716C" })); defs.append(mk); svg.append(defs, world); world.append(lines, cards);
  let view = { x: 20, y: 20, k: 1 }, pos = autoLayout(graph), drag = null;
  const apply = () => world.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
  const toWorld = e => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left - view.x) / view.k, (e.clientY - r.top - view.y) / view.k]; };
  const portXY = (id, i) => [pos[id][0] + NODE_W, pos[id][1] + 26 + 38 + i * 21 + 10];
  const hit = ([x, y]) => Object.keys(pos).find(id => graph.nodes[id] && x >= pos[id][0] && x <= pos[id][0] + NODE_W && y >= pos[id][1] && y <= pos[id][1] + nodeH(graph.nodes[id]));
  function draw() {
    lines.replaceChildren(); cards.replaceChildren();
    for (const [id, n] of Object.entries(graph.nodes)) {
      if (!pos[id]) pos[id] = [0, 0];
      exits(n).forEach((e, i) => { const t = e.get(); if (!graph.nodes[t] || !pos[t]) return;
        const [x1, y1] = portXY(id, i), x2 = pos[t][0], y2 = pos[t][1] + 13, dx = Math.max(40, Math.abs(x2 - x1) / 2);
        lines.append(S("path", { d: `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`, fill: "none", stroke: "#A8A29E", "stroke-width": 1.6, "marker-end": "url(#arrow)" })); });
      const [x, y] = pos[id], hh = nodeH(n), g = S("g", { transform: `translate(${x},${y})`, class: "fnode" });
      g.append(S("rect", { width: NODE_W, height: hh, rx: 10, fill: "#fff", stroke: id === graph.entry ? "#111110" : "#E7E5E4", "stroke-width": id === graph.entry ? 2 : 1 }));
      g.append(S("rect", { width: NODE_W, height: 26, rx: 10, fill: GROUP[n.type] || "#57534E" }), S("rect", { y: 16, width: NODE_W, height: 10, fill: GROUP[n.type] || "#57534E" }));
      const title = S("text", { x: 10, y: 17, fill: "#fff", "font-size": 12, "font-weight": 600 }); title.textContent = (id === graph.entry ? "▶ " : "") + stepName(n.type) + " · " + id; g.append(title);
      const text = S("text", { x: 10, y: 46, fill: "#44403C", "font-size": 12 }); text.textContent = String(n.text || n.tag || n.save_as || n.reason || "").slice(0, 34); g.append(text);
      exits(n).forEach((e, i) => {
        const ty = 26 + 38 + i * 21 + 14, label = S("text", { x: NODE_W - 16, y: ty, "text-anchor": "end", fill: "#78716C", "font-size": 11 }); label.textContent = e.label.slice(0, 28); g.append(label);
        const dot = S("circle", { cx: NODE_W, cy: ty - 4, r: 6, fill: e.get() ? "#111110" : "#fff", stroke: "#111110", class: "port" });
        dot.addEventListener("pointerdown", ev => { ev.stopPropagation(); svg.setPointerCapture(ev.pointerId); drag = { kind: "link", from: id, exit: e, line: S("path", { fill: "none", stroke: "#C8161D", "stroke-width": 2, "stroke-dasharray": "4 3" }) }; lines.append(drag.line); });
        dot.addEventListener("contextmenu", ev => { ev.preventDefault(); e.set(""); onChange(); draw(); });
        g.append(dot);
      });
      g.addEventListener("pointerdown", ev => { svg.setPointerCapture(ev.pointerId); const [wx, wy] = toWorld(ev); drag = { kind: "move", id, dx: wx - pos[id][0], dy: wy - pos[id][1], moved: false }; });
      cards.append(g);
    }
  }
  svg.addEventListener("pointerdown", ev => { if (!drag) { svg.setPointerCapture(ev.pointerId); drag = { kind: "pan", sx: ev.clientX - view.x, sy: ev.clientY - view.y }; } });
  svg.addEventListener("pointermove", ev => {
    if (!drag) return;
    if (drag.kind === "pan") { view.x = ev.clientX - drag.sx; view.y = ev.clientY - drag.sy; apply(); }
    else if (drag.kind === "move") { const [wx, wy] = toWorld(ev); pos[drag.id] = [Math.round(wx - drag.dx), Math.round(wy - drag.dy)]; drag.moved = true; draw(); }
    else { const i = exits(graph.nodes[drag.from]).findIndex(x => x.label === drag.exit.label), [x1, y1] = portXY(drag.from, Math.max(i, 0)), [x2, y2] = toWorld(ev); drag.line.setAttribute("d", `M${x1},${y1} L${x2},${y2}`); }
  });
  svg.addEventListener("pointerup", ev => {
    if (!drag) return;
    if (drag.kind === "move") { if (drag.moved) { graph.layout = graph.layout || {}; for (const id of Object.keys(graph.nodes)) graph.layout[id] = graph.layout[id] || pos[id]; graph.layout[drag.id] = pos[drag.id]; onChange(); } else onPick(drag.id); }
    if (drag.kind === "link") { const t = hit(toWorld(ev)); if (t && t !== drag.from) drag.exit.set(t); else if (!t) drag.exit.set(""); onChange(); draw(); }
    drag = null;
  });
  svg.addEventListener("wheel", ev => { ev.preventDefault(); const k = Math.min(2, Math.max(0.3, view.k * (ev.deltaY < 0 ? 1.1 : 0.9))), r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
    view.x = mx - (mx - view.x) * k / view.k; view.y = my - (my - view.y) * k / view.k; view.k = k; apply(); }, { passive: false });
  draw(); apply();
  const zoom = f => { view.k = Math.min(2, Math.max(0.3, view.k * f)); apply(); };
  return h("div", null, h("div", { class: "row small mute" }, "Drag a box to move it · drag from a dot to a box to join them (drop on empty space to cut) · right-click a dot to cut · click a box to change it · scroll to zoom",
      h("span", { class: "grow" }), btn("−", () => zoom(0.85), "small"), btn("+", () => zoom(1.15), "small"),
      btn("Tidy up", () => { delete graph.layout; pos = autoLayout(graph); onChange(); draw(); }, "small")), h("div", { class: "flowwrap" }, svg));
}

// Flow results, readable
async function flowResults(id) {
  let days = "30";
  const box = h("div");
  const load = async () => {
    box.replaceChildren(loading());
    try {
      const a = await api("flows/analytics", { flow_id: id, ...isoDays(days) }), t = a.totals || {};
      box.replaceChildren(chips([["7", "7 days"], ["30", "30 days"], ["90", "90 days"]], days, v => { days = v; load(); }),
        h("div", { class: "stats" }, statBox(count(t.started), "started"), statBox(count(t.done), "finished"), statBox(pct(t.completion_rate), "finish rate"),
          statBox(count(t.handed_to_person), "handed to a person"), statBox(count(t.in_progress), "in it now"), statBox(count(t.failed), "failed"), statBox(Number(t.avg_steps || 0).toFixed(1), "steps on average")),
        (a.days || []).length ? bars(a.days, [["started", "Started", "#111110"], ["done", "Finished", "#1F7A3A"]]) : null,
        h("h3", null, "Where people stop"), table([["Step", n => h("b", null, n.node)], ["What it says", n => String(n.text || "").slice(0, 60)], ["Reached", n => count(n.reached)],
          ["Stopped here", n => count(n.stopped) + " (" + pct(n.stopped_pct) + ")"]], a.nodes || []));
    } catch (e) { box.replaceChildren(note(e.message, "bad")); }
  };
  load();
  await modal("How this flow is doing", box, [["Close", null, "primary"]]);
}

let flowView = "picture";      // the flow editor remembers picture or list

// ═════════════════════════════ AI agent results ═════════════════════════════
async function agentResults(agentId) {
  let days = "30";
  const box = h("div");
  const load = async () => {
    box.replaceChildren(loading());
    try {
      const r = await api("ai/analytics", { agent_id: agentId, ...isoDays(days) }), t = r.totals || {};
      box.replaceChildren(chips([["7", "7 days"], ["30", "30 days"], ["90", "90 days"]], days, v => { days = v; load(); }),
        h("div", { class: "stats" }, statBox(count(t.replies), "replies (" + (t.tests || 0) + " tests)"), statBox(count(t.chats), "chats"), statBox(pct(t.settled_rate), "settled without a person"),
          statBox(pct(t.handover_rate), "handed to a person"), statBox(count(t.actions), "actions done"), statBox(count(t.skills_finished), "skills finished")),
        h("p", { class: "small mute" }, t.chats ? "“Settled without a person” only means nobody had to step in. It does not say the customer was happy." : "No customer has chatted with this agent in this time. Publish it, switch it on, and the numbers appear here."),
        (r.days || []).length ? bars(r.days, [["replies", "Replies", "#111110"]]) : null,
        h("h3", null, "Why it handed over"), (r.reasons || []).length ? h("ul", null, r.reasons.map(x => h("li", null, x.reason + " — " + x.count + " times"))) : h("p", { class: "mute" }, "None in this time."),
        h("h3", null, "Questions it could not answer"), (r.gaps || []).length ? table([["Question", g => g.question || g.text], ["Times", g => g.count || 1],
          ["", g => btn("Teach the answer", async () => { const v = await form("Teach the answer", [{ key: "answer", label: g.question || g.text, type: "textarea", required: true }]); if (v && await act("ai/gaps/answer", { gap_id: g.id, answer: v.answer }, "Learned.")) load(); }, "small")]], r.gaps) : h("p", { class: "mute" }, "None — good."));
    } catch (e) { box.replaceChildren(note(e.message, "bad")); }
  };
  load();
  await modal("How this agent is doing", box, [["Close", null, "primary"]]);
}

// Ad results, as on the desktop: spend, results, cost per result, reach, clicks, and a chart per day
async function adResults(ad) {
  const [plural, key] = ({ ctwa: ["Chats started", "conversations"], leadform: ["Leads", "leads"] })[ad.kind] || ["Link clicks", "outbound_clicks"];
  let days = "30"; const box = h("div");
  const load = async () => {
    box.replaceChildren(loading());
    try {
      const r = await api("ads/report", { ad_id: ad.id, since: new Date(Date.now() - (Number(days) - 1) * 864e5).toISOString().slice(0, 10), until: new Date().toISOString().slice(0, 10) }), t = r.totals || {}, list = r.days || [];
      const top = chips([["7", "7 days"], ["30", "30 days"], ["90", "90 days"]], days, v => { days = v; load(); });
      if (!list.length) return box.replaceChildren(top, note("Meta has nothing to report for these days yet. An ad that has not run has no numbers."));
      const cost = { ctwa: t.cost_per_conversation, leadform: t.cost_per_lead }[ad.kind] ?? t.cpc;
      box.replaceChildren(top, h("div", { class: "stats" }, statBox(rupees(t.spend), "spent"), statBox(count(t[key]), plural.toLowerCase()), statBox(cost ? rupees(cost) : "—", "cost each"),
          statBox(count(t.impressions), "times shown · " + count(t.reach) + " people"), statBox(count(t.clicks), "clicks · " + count(t.outbound_clicks) + " went through"), statBox((t.ctr || 0) + "%", "of people who saw it clicked")),
        bars(list.map(d => ({ day: d.day, spend: Math.round(d.spend || 0), results: d[key] || 0 })), [["spend", "Spent (₹)", "#A8A29E"], ["results", plural, "#111110"]]));
    } catch (e) { box.replaceChildren(note(e.message, "bad")); }
  };
  load();
  await modal("Results: " + ad.name, box, [["Close", null, "primary"]]);
}
