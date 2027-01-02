// Ads, audiences, suggestions and automatic messages, as ads_page.py, ad_audiences.py, autos_page.py and template_choice.py.
"use strict";

const ZONES = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "Australia/Sydney", "UTC"];
const commaTags = s => String(s || "").split(",").map(x => x.trim()).filter(Boolean);
const plainRs = paise => "₹" + Math.round((paise || 0) / 100).toLocaleString("en-IN");
const checkLine = (input, words) => h("label", { class: "check" }, input, words);

// ═════════════════════════════ Ads ═════════════════════════════
const AD_KIND = { ctwa: "WhatsApp chats", website: "Website visits", leadform: "Facebook leads" };
const AD_META = { ACTIVE: ["Running", "good"], PAUSED: ["Paused", ""], PENDING_REVIEW: ["In review at Meta", "info"], IN_PROCESS: ["Meta is processing it", "info"], DISAPPROVED: ["Turned down by Meta", "bad"],
  WITH_ISSUES: ["Running with problems", "warn"], CAMPAIGN_PAUSED: ["Its campaign is paused", ""], ADSET_PAUSED: ["Its audience is paused", ""], ARCHIVED: ["Archived", ""], DELETED: ["Removed", ""], PENDING_BILLING_INFO: ["Meta needs payment details", "warn"] };
const AD_OURS = { PAUSED: ["Paused", ""], ACTIVE: ["Running", "good"], FAILED: ["Problem", "bad"], ERROR: ["Problem", "bad"], DELETED: ["Removed", ""], ARCHIVED: ["Archived", ""] };
const adState = a => AD_META[String(a.meta_status || "").toUpperCase()] || AD_OURS[String(a.status || "").toUpperCase()] || [a.status || "—", ""];
const budgetWords = b => b && b.lifetime ? plainRs(b.lifetime) + " in all" : b && b.daily ? plainRs(b.daily) + " a day" : "";

async function adsView(body) {
  const again = () => adsView(body), accounts = (await api("ads/accounts")).accounts || [];
  const connect = e => popMenu(e.currentTarget, [["Continue with Facebook", () => adsConnect(body)], ["Paste an access token", () => adsManual(body)]]);
  const make = () => newAd(accounts, again);
  if (!accounts.length) return body.replaceChildren(emptyState("🎯", "Connect your ad account", "Ads are made in your own Meta ad account. Connect it once, then make your first ad.", btn("Connect ad account", connect, "primary")));
  const ads = (await api("ads/list")).ads || [];
  const row = a => {
    const [words, tone] = adState(a), st = String(a.status || "").toUpperCase();
    return h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, a.name || ""), pill(AD_KIND[a.kind || "ctwa"] || a.kind), pill(words, tone)),
      h("div", { class: "small mute" }, [budgetWords(a.budget), a.created_at ? "Made " + when(a.created_at) : ""].filter(Boolean).join("  ·  ")),
      ...((a.review || {}).reasons || []).slice(0, 3).map(r => h("div", { class: "small errtext" }, "•  " + r)), a.last_error ? h("div", { class: "small errtext" }, a.last_error) : null,
      h("div", { class: "row end" }, btn("Results", () => adResults(a), "ghost small"),
        ["ACTIVE", "PAUSED"].includes(st) ? btn("Check with Meta", async () => {
          const r = await act("ads/status", { ad_id: a.id }); if (r) { toast("Meta says: " + (r.words || "—") + "." + ((r.reasons || []).length ? " " + r.reasons.join("; ") : "")); again(); } }, "ghost small") : null,
        st === "PAUSED" ? btn("Turn on…", async () => {
          if (await confirmIt("Turn on this ad?", `“${a.name}” will start running and Meta will start spending from your ad account, up to the limit you set. You can pause it at any time.`, "Turn it on")
            && await act("ads/activate", { ad_id: a.id, confirm: true }, "It is running.")) again(); }, "small") : null,
        st === "ACTIVE" ? btn("Pause", async () => { if (await act("ads/pause", { ad_id: a.id }, "Paused.")) again(); }, "small") : null));
  };
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Ads on Facebook and Instagram that open a WhatsApp chat, take people to your website, or collect their details. Every ad is made paused — nothing is spent until you turn it on."),
      btn("Connect ad account", connect), btn("New ad", make, "primary")),
    ...(ads.length ? ads.map(row) : [emptyState("🎯", "No ads yet", "Make your first ad. It is created paused.", btn("New ad", make, "primary"))]));
}

// AdWriterDialog: three versions to choose from
async function writeAd(goal, use) {
  const offer = h("textarea", { rows: 3, placeholder: "What you sell or offer, and what makes it worth a look. Only facts you want in the ad." }), who = h("input", { placeholder: "e.g. people building a house in Vadodara" });
  const lang = sel(["English", "Hindi", "Gujarati", "Marathi"].map(x => [x, x]), "English"), out = h("div");
  const go_ = btn("Write three versions", async () => {
    if (offer.value.trim().length < 8) return fieldErr(offer, "Say a little more about the offer first.");
    go_.disabled = true; out.replaceChildren(loading("Writing…"));
    try {
      const r = await api("ads/copy", { goal, offer: offer.value.trim(), audience: who.value.trim(), language: lang.value, _timeout: 120 });
      out.replaceChildren(...(r.variants || []).map(v => h("div", { class: "card" }, h("div", { style: "white-space:pre-wrap" }, v.message || ""), v.headline ? h("div", { class: "small mute" }, "Headline: " + v.headline) : null,
        h("div", { class: "row end" }, btn("Use this one", e => { use(v); const d = e.currentTarget.closest("dialog"); d.querySelector(".foot button").click(); }, "small")))));
    } catch (e) { out.replaceChildren(note(e.message, "bad")); }
    go_.disabled = false;
  });
  await modal("Write the ad for me", h("div", null, h("p", { class: "mute" }, "Tell it about the offer. You get three versions to choose from and change."), lab("The offer", offer), lab("Who it is for (optional)", who), lab("Language", lang), go_, out), [["Cancel", null]]);
}

async function audiencesView(body) {
  const again = () => audiencesView(body), [accounts, list] = await Promise.all([api("ads/accounts").then(r => r.accounts || []), api("audiences/list").then(r => r.audiences || [])]);
  const make = async () => {
    if (!accounts.length) return toast("Connect an ad account first.", true);
    let segs; try { segs = (await api("segments/list")).segments || []; } catch (e) { return toast(e.message, true); }
    if (!segs.length) return toast("Save a segment in Contacts first.", true);
    const v = await form("Make a list from a segment", [{ key: "segment_id", label: "Segment", type: "select", options: segs.map(s => [s.id, s.name]) }, { key: "name", label: "Name (optional)" }], "Send it to Meta", null,
      "Prism sends Meta scrambled codes of the phone numbers, never the numbers themselves. Meta needs about 100 people it can match before it can use a list.");
    if (!v) return;
    const r = await act("audiences/from_segment", { account_id: accounts[0].id, ...v });
    if (r) { toast(`Sent ${r.sent || 0} people to Meta. It can take a while before Meta can use the list.`); again(); }
  };
  const alike = async a => {
    const v = await form("Find people like them", [{ key: "country", label: "Country (two letters)", value: "IN", required: true }, { key: "pct", label: "How wide (%)", type: "number", min: 1, max: 20, value: 1, hint: "1% is the closest match to your people; a higher number reaches more people who are less alike." }], "Make the list",
      x => /^[A-Za-z]{2}$/.test(x.country) ? x.pct >= 1 && x.pct <= 20 ? x : "Choose a number from 1 to 20." : "Write the country as two letters, like IN.", `People on Facebook and Instagram who are like the ones in “${a.name}”.`);
    if (!v) return;
    const r = await act("audiences/lookalike", { account_id: a.account_id, audience_id: a.id, country: v.country.toUpperCase(), ratio: v.pct / 100 });
    if (r) { toast(`Made “${r.name || a.name}”.`); again(); }
  };
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Show ads to your own contacts, or to people like them. These lists live in your Meta ad account."), btn("Make a list from a segment", make, "primary")),
    ...(list.length ? list.map(a => { const src = a.source || {};
      return h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, a.name || ""), pill(a.kind === "lookalike" ? "People like a list" : "From a segment"),
          a.kind === "segment" ? btn("Find people like them", () => alike(a), "ghost small") : null,
          btn("Remove", async () => { if (await confirmIt("Remove this list", `Remove “${a.name}” from Prism and from your Meta ad account? Ads that use it will lose it.`, "Remove", "danger") && await act("audiences/delete", { audience_id: a.id }, "Removed.")) again(); }, "ghost small danger")),
        h("div", { class: "small mute" }, [a.size ? count(a.size) + " people sent" : "", a.kind === "lookalike" ? `${src.country || ""}, ${Math.round((src.ratio || 0) * 100)}% wide` : "", a.created_at ? "made " + when(a.created_at) : ""].filter(Boolean).join("  ·  "))); })
      : [emptyState("👥", "No lists yet", "Make one from a segment of your contacts.")]));
}

const IDEA = { pause: ["Pause “{n}”", "Pause it"], budget_up: ["Spend more on “{n}”", "Raise the budget"], budget_down: ["Spend less on “{n}”", "Lower the budget"], new_creative: ["Try a new picture or first line for “{n}”", "Done"] };
async function suggestionsView(body, items) {
  const list = items || (await api("ads/suggestions")).suggestions || [];
  const chip = [...document.querySelectorAll("#main .chips button")].find(b => b.textContent.startsWith("Suggestions"));
  if (chip) chip.textContent = list.length ? `Suggestions (${list.length})` : "Suggestions";
  const decide = async (s, apply) => { if (await act("ads/decide", { suggestion_id: s.id, apply }, apply ? "Done." : "Left as it is.")) suggestionsView(body); };
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "What to change, from the last seven days. Nothing happens until you say yes."),
      btn("Look at my ads now", async () => { const r = await act("ads/suggest", {}); if (r) { const s = r.suggestions || []; toast(s.length ? "Looked at your running ads." : "Nothing to change right now."); suggestionsView(body, s); } }, "primary")),
    ...(list.length ? list.map(s => { const [title, yes] = IDEA[s.kind] || ["{n}", "Yes"], p = s.params;
      return h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, title.replace("{n}", s.ad_name || "")), btn(yes, () => decide(s, true), "small"), btn("Not now", () => decide(s, false), "ghost small")),
        h("div", { class: "small" }, s.reason || ""), ["budget_up", "budget_down"].includes(s.kind) && p ? h("div", { class: "small mute" }, `A day: ${plainRs(p.from)} to ${plainRs(p.to)}`) : null); })
      : [emptyState("💡", "No suggestions", "Press “Look at my ads now” after an ad has been running for a few days.")]));
}

// ═════════════════════════════ an approved template and what goes in each blank (template_choice.py) ═════════════════════════════
function templateChoice(templates, spec) {
  let cur = { name: (spec || {}).name || "", language: (spec || {}).language || "en_US", variables: { ...((spec || {}).variables || {}) } };
  const pick = h("select", { "aria-label": "Template" }), words = h("div", { class: "small mute", style: "white-space:pre-wrap;margin:6px 0" }), rows = h("div"), warn = h("div");
  const idx = () => templates.findIndex(t => t.name === cur.name && (t.language || "en_US") === cur.language);
  pick.append(h("option", { value: "" }, "Choose a template"), ...templates.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
  if (cur.name && idx() < 0) pick.append(h("option", { value: "old" }, cur.name + " (not approved)"));
  pick.value = !cur.name ? "" : idx() >= 0 ? idx() : "old";
  const draw = () => {
    const t = templates[pick.value], text = t ? bodyText(t) : "", map = cur.variables;
    words.textContent = text; warn.replaceChildren(pick.value === "old" ? note("This template is not approved, so nothing can be sent until it is.") : "");
    rows.replaceChildren(...varsOf(text).filter(n => /^\d+$/.test(n)).map(n => {
      const s = map[n] || {}, src = sel(VAR_SOURCES.filter(x => x[0] !== "tracked_link").map(x => [x[0], x[1]]), s.source === "field" ? s.field : s.source || "first_name"), ed = h("input", { value: s.key || s.value || "", placeholder: "The text", "aria-label": "Text for blank " + n });
      const sync = () => { ed.hidden = !["attribute", "static"].includes(src.value); map[n] = variableSpec(src.value, ed.value); };
      src.onchange = sync; ed.oninput = sync; sync();
      return h("div", { class: "row", style: "flex-wrap:nowrap;margin:4px 0" }, h("b", { style: "min-width:44px" }, "{{" + n + "}}"), src, ed);
    }));
  };
  pick.onchange = () => { const t = templates[pick.value]; if (pick.value !== "old") cur = { name: t ? t.name : "", language: t ? t.language || "en_US" : "en_US", variables: {} }; draw(); };
  draw();
  return { node: h("div", null, pick, words, rows, warn), value: () => ({ name: cur.name, language: cur.language, variables: { ...cur.variables } }) };
}

// ═════════════════════════════ Automatic messages ═════════════════════════════
const delayWords = m => !m ? "Right away" : m % 1440 === 0 ? `After ${m / 1440} days` : m % 60 === 0 ? `After ${m / 60} hours` : `After ${m} minutes`;
function autoSummary(a) {
  const c = a.config || {}, n = c.offset_days || 0;
  if (a.kind === "date") return [c.attribute || "—", n ? `${Math.abs(n)} days ${n < 0 ? "before" : "after"}` : "on the day", c.match === "yearly" ? "every year" : "once"].join(" · ");
  const t = c.trigger || {};
  return (t.type === "tag" ? `When someone gets “${t.tag || ""}”` : t.type === "opt_in" ? "When someone opts in" : "People you add") + ` · ${(c.steps || []).length} messages`;
}
async function autosView(body, args) {
  if (args.auto) return autoEditor(body, args.auto);
  const again = () => autosView(body, {}), list = (await api("autos/list")).autos || [];
  const start = p => autoEditor(body, { id: null, kind: p[1], name: p[2], enabled: false, config: JSON.parse(JSON.stringify(p[4])) });
  const menu = e => popMenu(e.currentTarget, AUTO_PRESETS.map(p => [p[2] + " — " + p[3], () => start(p)]));
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Messages that go by themselves: on a birthday or a due date, or a series after someone gets a tag."), btn("New", menu, "primary")),
    ...(list.length ? list.map(a => h("div", { class: "card clickcard", role: "button", tabindex: 0, onkeydown: e => e.key === "Enter" && e.target === e.currentTarget && e.currentTarget.click(),
        onclick: async () => { try { autoEditor(body, (await api("autos/get", { auto_id: a.id })).auto || a); } catch (e) { toast(e.message, true); } } },
      h("div", { class: "row" }, h("b", { class: "grow" }, a.name), a.enabled ? pill("On", "good") : pill("Off", "warn")),
      h("div", { class: "small mute" }, (a.kind === "date" ? "On a date" : "Drip") + " · " + autoSummary(a)),
      h("div", { class: "small mute" }, `${a.sent || 0} sent` + (a.kind === "drip" ? `  ·  ${a.active || 0} in it now` : "")))) :
      [emptyState("📅", "Nothing automatic yet", "Send a birthday message, remind people of an appointment or a payment, or run a short series after someone enquires.", btn("New", menu, "primary"))]));
}

async function autoEditor(body, auto) {
  const [templates, attrs] = await Promise.all([api("templates/list").then(r => (r.templates || []).filter(t => String(t.status).toUpperCase() === "APPROVED")), api("attributes/list").then(r => r.attributes || [])]);
  const cfg = auto.config || {}, name = h("input", { value: auto.name, maxlength: 80, class: "agname", "aria-label": "Name" }), tz = sel((ZONES.includes(cfg.tz || ZONES[0]) ? ZONES : [cfg.tz, ...ZONES]).map(z => [z, z]), cfg.tz || ZONES[0]);
  const kids = []; let value;
  if (auto.kind === "date") {
    const attr = h("select", { "aria-label": "The date to go by" }), fill = cur => { const ds = attrs.filter(a => a.type === "date"); attr.replaceChildren(...(ds.length ? ds.map(a => h("option", { value: a.key }, a.key)) : [h("option", { value: "" }, "No date details yet — add one")])); if (cur && ds.some(a => a.key === cur)) attr.value = cur; };
    fill(cfg.attribute);
    const match = sel([["yearly", "Every year — a birthday, an anniversary"], ["once", "Once — an appointment, a due date"]], cfg.match || "yearly"), n = cfg.offset_days || 0;
    const days = h("input", { type: "number", min: 1, max: 60, value: Math.abs(n) || 1, style: "width:80px", "aria-label": "How many days" }), way = sel([["on", "On the day"], ["before", "Days before"], ["after", "Days after"]], n ? n < 0 ? "before" : "after" : "on", v => days.hidden = v === "on");
    days.hidden = !n;
    const time = h("input", { type: "time", value: cfg.time || "10:00" }), tags = h("input", { value: (cfg.tags || []).join(", "), placeholder: "Everyone — or e.g. vip, customer" }), tpl = templateChoice(templates, cfg.template), prev = h("div", { class: "small" });
    const nDays = () => Math.min(60, Math.max(1, Math.round(Number(days.value)) || 1));
    value = () => ({ attribute: attr.value, match: match.value, offset_days: way.value === "on" ? 0 : way.value === "before" ? -nDays() : nDays(), time: time.value || "10:00", tz: tz.value, tags: commaTags(tags.value), template: tpl.value() });
    kids.push(card("When", h("p", { class: "small mute" }, "Based on a date held in a detail of each contact."),
        setField("The date to go by", h("div", { class: "row", style: "flex-wrap:nowrap" }, attr, btn("New date detail", async () => {
          const v = await form("New date detail", [{ key: "key", label: "Name", required: true, placeholder: "Birthday", hint: "Letters, numbers and underscores; it starts with a letter." }], "Add it", async x => {
            const key = x.key.replace(/ /g, "_"); if (!/^[A-Za-z][A-Za-z0-9_]{0,39}$/.test(key)) return { wrong: ["key", "A name starts with a letter and uses letters, numbers and underscores."] };
            await api("attributes/define", { key, type: "date" }); return { key }; }, "A detail every contact can have, holding a date. You can fill it in on a contact, or import it.");
          if (v) { attrs.push({ key: v.key, type: "date" }); fill(v.key); toast(`Added the detail “${v.key}”. Fill it in on your contacts, or import it.`); } }, "small"))),
        setField("It comes round", match), setField("Send it", h("div", { class: "row", style: "flex-wrap:nowrap" }, way, days)), h("div", { class: "row two" }, setField("At", time), setField("Time zone", tz)),
        setField("Only to people with one of these tags (optional)", tags, "Separate tags with commas.")),
      card("The message", h("p", { class: "small mute" }, "An approved template. A message that is not a reply can only be a template."), tpl.node),
      card("Who it would reach", h("p", { class: "small mute" }, "What this would do over the next seven days, from the dates you have now. Nothing is sent by looking."), btn("Show me", async () => {
        prev.replaceChildren(loading("Looking…"));
        try { const r = await api("autos/preview", { config: value(), days: 7 });
          prev.replaceChildren(...(r.total ? (r.days || []).filter(d => d.count).map(d => h("div", null, `${d.date} — ${d.count} people: ${(d.names || []).join(", ")}${d.count > (d.names || []).length ? " …" : ""}`)) : [h("p", { class: "mute" }, "Nobody in the next seven days. Check the detail has dates on your contacts.")])); }
        catch (e) { prev.replaceChildren(note(e.message, "bad")); } }), prev));
  } else {
    const t = cfg.trigger || { type: "manual" }, stop = cfg.stop || {}, q = cfg.quiet;
    const tag = h("input", { value: t.tag || "", placeholder: "new-lead" }), existing = h("input", { type: "checkbox", checked: !!cfg.include_existing }), tagBox = h("div", null, setField("The tag", tag, "Only people who get it after you switch the drip on start it."), checkLine(existing, "Also start it for people who already have the tag"));
    const optNote = h("p", { class: "small mute" }, "People who opt in after you switch the drip on start it."), addBox = h("div", null, btn("+ Add people now", () => enrol(), "small"));
    const trig = sel([["tag", "Someone gets a tag"], ["opt_in", "Someone opts in"], ["manual", "I add the people myself"]], t.type, () => showTrig()), showTrig = () => { tagBox.hidden = trig.value !== "tag"; optNote.hidden = trig.value !== "opt_in"; addBox.hidden = trig.value !== "manual"; };
    showTrig();
    const steps = [], stepsBox = h("div"), MAX = 10;
    const addStep = s => { const m = s.delay_minutes || 0, u = m && m % 1440 === 0 ? 1440 : m && m % 60 === 0 ? 60 : 1; const amount = h("input", { type: "number", min: 0, value: m / u, style: "width:90px", "aria-label": "Wait for" }), unit = sel([[1, "minutes"], [60, "hours"], [1440, "days"]], u);
      const row = { minutes: () => Math.max(0, Math.round(Number(amount.value) || 0)) * Number(unit.value), tpl: templateChoice(templates, s.template), amount, unit }; amount.oninput = unit.onchange = () => hints(); row.hint = h("div", { class: "small mute" }); steps.push(row); };
    const hints = () => steps.forEach((s, i) => s.hint.textContent = !i && !s.minutes() ? "Sent when they start." : delayWords(s.minutes()) + (i ? " after the message before" : " after they start"));
    const drawSteps = () => { edited_(); hints(); stepsBox.replaceChildren(...steps.map((s, i) => h("div", { class: "flow-node" }, h("div", { class: "row", style: "flex-wrap:nowrap" }, h("b", { class: "grow" }, "Message " + (i + 1)), h("span", { class: "small mute" }, "Wait"), s.amount, h("div", null, s.unit),
        steps.length > 1 ? btn("✕", () => { steps.splice(i, 1); drawSteps(); }, "ghost small danger") : null), s.hint, s.tpl.node)), steps.length < MAX ? btn("+ Add a message", () => { addStep({ delay_minutes: 1440 }); drawSteps(); }, "ghost small") : null); };
    (cfg.steps && cfg.steps.length ? cfg.steps : [{ delay_minutes: 0 }]).forEach(addStep); drawSteps();
    const onReply = h("input", { type: "checkbox", checked: stop.on_reply !== false }), stopTags = h("input", { value: (stop.tags || []).join(", "), placeholder: "customer, do-not-disturb" });
    const qf = h("input", { type: "time", value: q ? q.from : "09:00" }), qt = h("input", { type: "time", value: q ? q.to : "20:00" }), qOn = h("input", { type: "checkbox", checked: !!q, onchange: () => qf.disabled = qt.disabled = !qOn.checked }); qf.disabled = qt.disabled = !q;
    value = () => ({ trigger: { type: trig.value, ...(trig.value === "tag" ? { tag: tag.value.trim() } : {}) }, steps: steps.map(s => ({ delay_minutes: s.minutes(), template: s.tpl.value() })), stop: { on_reply: onReply.checked, tags: commaTags(stopTags.value) }, tz: tz.value,
      include_existing: existing.checked && trig.value === "tag", ...(qOn.checked ? { quiet: { from: qf.value, to: qt.value } } : {}) });
    kids.push(card("Starts when", trig, tagBox, optNote, addBox), card("The messages", h("p", { class: "small mute" }, "Each one waits after the one before it. Only approved templates can be sent."), stepsBox),
      card("Stop when", h("p", { class: "small mute" }, "So nobody is chased after they answered."), checkLine(onReply, "They reply"), setField("They get one of these tags", stopTags, "Separate tags with commas. Anyone who opts out always stops.")),
      card("Quiet hours", h("p", { class: "small mute" }, "A message due outside these hours waits until they open."), checkLine(qOn, "Only send between"), h("div", { class: "row two" }, setField("From", qf), setField("To", qt)), setField("Time zone", tz)));
  }
  const save = async () => {
    const v = { name: name.value.trim() || auto.name, config: value() };
    const r = auto.id ? await act("autos/update", { auto_id: auto.id, ...v }) : await act("autos/create", { kind: auto.kind, ...v });
    if (!r) return false;
    auto = { ...auto, ...v, id: auto.id || r.auto_id || (r.auto || {}).id }; return true;
  };
  const enrol = async () => {
    let segs; try { segs = (await api("segments/list")).segments || []; } catch (e) { return toast(e.message, true); }
    const v = await form("Add people to this drip", [{ key: "seg", label: "A saved segment", type: "select", options: [["", "Choose a segment"], ...segs.map(s => [s.id, s.name])] }, { key: "tags", label: "Or everyone with a tag", type: "tags", placeholder: "hot lead, vip", hint: "Separate tags with commas." }], "Add them",
      x => x.seg || x.tags.length ? x : "Choose a segment or write a tag.", "They start at the first message. Anyone already in it, or who has opted out, is left out.");
    if (!v || !await save()) return;
    const r = await act("autos/enrol", { auto_id: auto.id, audience: v.seg ? { segment_id: v.seg } : { tags: v.tags } });
    if (r) toast(`Added ${r.enrolled || 0} people.` + (r.left_out ? ` ${r.left_out} left out (opted out or unreachable).` : ""));
    autoEditor(body, auto);
  };
  const on = h("input", { type: "checkbox", role: "switch", checked: !!auto.enabled, disabled: !auto.id, "aria-label": "On", onchange: async () => {
    const want = on.checked; if (await save() && await act("autos/set_enabled", { auto_id: auto.id, enabled: want }, want ? "Switched on. It will run at the time you chose." : "Switched off.")) { auto.enabled = want; autoEditor(body, auto); } else on.checked = !want; } });
  const log = h("div");
  body.replaceChildren(h("div", { class: "bar" }, btn("← All automatic messages", () => go("automations", { sub: "auto" }), "small"), name, pill(auto.kind === "date" ? "On a date" : "Drip"), !auto.id ? pill("Not saved yet") : auto.enabled ? pill("On", "good") : pill("Off", "warn"), h("span", { class: "grow" }), on,
      btn("Save", async () => { const fresh = !auto.id; if (await save()) { toast(fresh ? "Saved. Switch it on when you are ready." : "Saved."); autoEditor(body, auto); } }, "primary"),
      auto.id ? btn("Delete", async () => { if (await confirmIt("Delete", `Delete “${auto.name}”? What it already sent stays sent. This can't be undone.`, "Delete", "danger") && await act("autos/delete", { auto_id: auto.id }, "Deleted.")) go("automations", { sub: "auto" }); }, "ghost danger") : null),
    auto.id ? null : note("Choose the template to send, then save it."), ...kids, auto.id ? card("What it has done", log) : null);
  editing();
  if (auto.id) api("autos/log", { auto_id: auto.id, limit: 12 }).then(r => {
    const s = r.stats || {}, bits = [`${s.sent || 0} sent`, s.skipped ? `${s.skipped} skipped` : "", s.failed ? `${s.failed} failed` : "", ...(auto.kind === "drip" ? [`${s.active || 0} still in it`, `${s.done || 0} finished`, `${s.stopped || 0} stopped`] : [])].filter(Boolean);
    log.replaceChildren(h("p", null, bits.join("  ·  ")), ...(r.log || []).map(e => h("div", { class: "small " + (e.state === "failed" ? "errtext" : "mute") }, `${e.name || e.phone || ""} — ${e.state}${e.reason ? ` (${e.reason})` : ""}    ${when(e.at)}`)),
      ...(s.stopped_why || []).map(w => h("div", { class: "small mute" }, `Stopped: ${w.reason || "—"} (${w.count})`)));
  }).catch(e => log.replaceChildren(note(e.message, "bad")));
}
