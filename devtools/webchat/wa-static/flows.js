// The Flows list, its dialogs and "Try it", as flows_page.py and flow_ai_dialog.py.
"use strict";

const MATCH_WORDS = { exact: "is exactly", contains: "contains", starts_with: "starts with" };
const AI_LANGS = ["English", "Hindi", "Gujarati", "Marathi", "Tamil", "Telugu", "Bengali", "Kannada", "Malayalam", "Punjabi", "Urdu"];
function flowTrigger(t) {
  t = t || {};
  if (t.type === "keyword") return `A message ${MATCH_WORDS[t.match] || ""} ${(t.keywords || []).slice(0, 3).map(w => `“${w}”`).join(", ")}`;
  if (t.type === "regex") return "A message matching " + t.pattern;
  if (t.type === "ad") return `A click on one of ${(t.ad_ids || []).length} ads`;
  if (t.type === "button") return `The button “${t.payload}” is pressed`;
  return { first_message: "A new customer's first message", default: "Any message no other flow answers" }[t.type] || "Not chosen yet";
}
const flowStatus = f => { const v = f.version ? " · v" + f.version : ""; return !f.published_at ? pill("Draft") : f.enabled ? pill("Live" + v, "good") : pill("Off" + v, "warn"); };

// what starts the flow; resolves the trigger, or null
async function triggerDialog(t) {
  t = t || {};
  const kind = sel(TRIGGERS, t.type || "keyword", () => show()), words = h("input", { value: (t.keywords || []).join(", "), placeholder: "price, rate, quote", oninput: () => show() }), match = sel([["contains", "the message contains one of them"], ["exact", "the message is exactly one of them"], ["starts_with", "the message starts with one of them"]], t.match || "contains");
  const pattern = h("input", { value: t.pattern || "", placeholder: "^\\d{6}$", maxlength: 100 }), ads = h("input", { value: (t.ad_ids || []).join(", ") }), payload = h("input", { value: t.payload || "" }), link = btn("Get a link and QR code for this word", () => flowLinkDialog(commaTags(words.value)), "ghost small");
  const box = { keyword: h("div", null, setField("Keywords", words, "Separate them with commas. Capital letters don't matter."), setField("Match when", match), link), regex: setField("Pattern", pattern, "A regular expression, up to 100 characters."), ad: setField("Ad ids", ads, "The ids of the ads, separated by commas. Several ads can start one flow."), button: setField("Button payload", payload, "The payload you gave the template's button.") };
  const show = () => { for (const [k, n] of Object.entries(box)) n.hidden = k !== kind.value; link.hidden = !commaTags(words.value).length; }; show();
  return modal("What starts this flow", h("div", null, h("p", { class: "mute" }, "When a customer's message fits this, the flow begins."), setField("It starts when", kind), ...Object.values(box)), [["Cancel", null], ["Use this", () => { const k = kind.value;
    return k === "keyword" ? { type: k, match: match.value, keywords: commaTags(words.value) } : k === "regex" ? { type: k, pattern: pattern.value.trim() } : k === "ad" ? { type: k, ad_ids: commaTags(ads.value) } : k === "button" ? { type: k, payload: payload.value.trim() } : { type: k }; }, "primary"]]);
}

async function flowLibrary() {
  let lib; try { lib = (await api("flows/library")).library || []; } catch (e) { return toast(e.message, true); }
  const topics = [...new Set(lib.map(x => x.topic || "General"))].sort(), q = h("input", { type: "search", class: "search", placeholder: "Search the ready-made flows", oninput: () => draw() }), chipBox = h("div"), list = h("div"); let topic = "";
  const use = async (x, el) => { const r = await act("flows/from_library", { key: x.key }, "Added."); if (r) { const d = el.closest("dialog"); d.close(); d.remove(); go("automations", { sub: "flows", flow_id: r.flow_id }); } };
  const draw = () => { chipBox.replaceChildren(chips([["", "All"], ...topics.map(t => [t, t])], topic, v => { topic = v; draw(); })); const s = q.value.trim().toLowerCase(), rows = lib.filter(x => (!topic || (x.topic || "General") === topic) && (!s || (x.title + " " + x.description).toLowerCase().includes(s)));
    list.replaceChildren(...(rows.length ? rows.map(x => h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, x.title), pill(x.topic || "General")), h("div", { class: "small" }, x.description), h("div", { class: "small mute" }, flowTrigger(x.trigger)),
      h("div", { class: "row" }, x.needs_files ? h("span", { title: "It sends a file. Choose one from your Media Library after you pick it — it cannot be published until you do." }, pill("You add your own files", "warn")) : null, x.needs_edit ? h("span", { title: "It has an example address or place in it. Replace it with yours before you publish." }, pill("Change the details", "warn")) : null,
        h("span", { class: "grow" }), btn("Use this one", e => use(x, e.currentTarget), "small")))) : [h("p", { class: "mute" }, "Nothing matches. Try another topic or word.")])); };
  draw(); await modal("Start from a ready-made flow", h("div", null, h("p", { class: "mute" }, "Pick one and change the words to your own."), chipBox, q, list), [["Cancel", null]]);
}

async function flowAI() {
  const what = h("textarea", { rows: 4, placeholder: "When someone asks for a quote, ask the type of work, the area and the city, then pass them to my team." }), biz = h("input", { placeholder: "e.g. We build boundary walls and houses in Vadodara" }), lang = sel(AI_LANGS.map(x => [x, x]), "English"), out = h("div"); let draft = null;
  const write = async d => {
    if (what.value.trim().split(/\s+/).length < 3) { out.replaceChildren(note("Say what the bot should do, in a sentence.", "bad")); return undefined; }
    const [, w, use] = d.querySelectorAll(".foot button"); w.disabled = use.disabled = true; out.replaceChildren(loading("Writing…"));
    try {
      const r = await api("flows/generate", { description: what.value.trim(), business: biz.value.trim(), language: lang.value, _timeout: 120 }), g = r.graph || {}, nodes = g.nodes || {}, errors = (r.issues || []).filter(i => i.severity === "error"), ids = (g.order && g.order.length ? g.order : Object.keys(nodes)).filter(k => nodes[k]);
      draft = { name: r.name || "New flow", trigger: r.trigger || {}, graph: g };
      out.replaceChildren(h("h3", null, draft.name), h("p", null, "Starts when: " + flowTrigger(draft.trigger)), ...ids.map((k, i) => h("div", { class: "small" }, `${i + 1}.  ${stepTypeName(nodes[k].type)} — ${describeStep(nodes[k])}`)),
        errors.length ? note(`${errors.length} things still need fixing — you can fix them in the editor: ` + errors.slice(0, 5).map(i => i.message).join("; "), "bad") : note("It passes the checks." + (r.repairs ? ` It needed ${r.repairs} repairs to pass.` : ""), "good"),
        h("p", { class: "small mute" }, "Read every message before you publish it. The checks catch mistakes in the shape of the flow, not in what it says."));
      w.textContent = "Write it again"; use.disabled = !ids.length;
    } catch (e) { out.replaceChildren(note(e.message, "bad")); }
    w.disabled = false; return undefined;
  };
  const box = h("div", null, h("p", { class: "mute" }, "Say what the bot should do. You get a draft to read and change before anything goes live."), setField("What should the bot do?", what, "A sentence or two is enough. Say who it talks to and when it hands over to a person."), setField("About your business (optional)", biz), setField("Language of the messages", lang), out);
  const wait = modal("Write a flow with AI", box, [["Cancel", null], ["Write the flow", write], ["Use this flow", async () => { const r = await act("flows/create", draft); return r ? r : undefined; }, "primary"]]);
  [...box.closest("dialog").querySelectorAll(".foot button")].pop().disabled = true;
  const made = await wait; if (made) go("automations", { sub: "flows", flow_id: made.flow_id });
}

flowsView = async function (body, args) {
  if (args.flow_id) return flowEditor(body, args.flow_id);
  const again = () => flowsView(body, {}), flows = (await api("flows/list")).flows || [];
  const blank = async () => { const r = await act("flows/create", { name: "New flow", trigger: { type: "keyword", match: "contains", keywords: ["hello"] }, graph: { entry: "welcome", order: ["welcome"], nodes: { welcome: { type: "send_text", text: "" } } } }); if (r) go("automations", { sub: "flows", flow_id: r.flow_id }); };
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A flow answers customers by itself: greet them, ask questions, save the answers, hand over to your team."), btn("Ready-made", flowLibrary), btn("✦ Write with AI", flowAI), btn("New flow", blank, "primary")),
    ...(flows.length ? flows.map(f => h("div", { class: "card lcard" }, h("div", { class: "row" }, h("b", { class: "grow" }, f.name), flowStatus(f)), h("div", { class: "small mute" }, flowTrigger(f.trigger)), h("div", { class: "small mute" }, [f.live ? f.live + " customers in it now" : "", (f.total_runs || 0) + " runs"].filter(Boolean).join("  ·  ")),
      h("div", { class: "row end" }, btn(f.enabled ? "Switch off" : "Switch on", async () => { if (await act("flows/set_enabled", { flow_id: f.id, enabled: !f.enabled }, f.enabled ? "The flow is off." : "The flow is on.")) again(); }, "ghost small"),
        btn("Delete", async () => { if (await confirmIt("Delete " + f.name + "?", "People in it now stop where they are.", "Delete", "danger") && await act("flows/delete", { flow_id: f.id }, "Deleted.")) again(); }, "ghost small danger"), btn("Open", () => go("automations", { sub: "flows", flow_id: f.id }), "small"))))
      : [emptyState("🔀", "No flows yet", "Start from a ready-made one, or say what you want and let AI write it.", btn("Ready-made", flowLibrary, "primary"))]));
};

// talk to the flow without sending anything
async function flowTry(graph, trigger, onIssues) {
  const holidays = await api("inbox/settings/get").then(r => ((r.settings || {}).holidays || []).map(x => typeof x === "object" ? x.date : x)).catch(() => []);
  const inputs = [], chat = h("div", { class: "msgs", style: "min-height:220px;max-height:45vh;overflow:auto;border-radius:10px" }), say = h("input", { placeholder: "What the customer sends", onkeydown: e => e.key === "Enter" && send(say.value) }), state = h("div");
  const useClock = h("input", { type: "checkbox", onchange: () => { clock.disabled = !useClock.checked; run(); } }), clock = h("input", { type: "datetime-local", disabled: true, "aria-label": "Pretend date and time", value: new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16), onchange: () => run() }), open = h("input", { type: "checkbox", checked: true, onchange: () => run() });
  const pretend = h("div", { class: "card", hidden: true }, h("div", { class: "row" }, h("label", { class: "check", style: "margin:0" }, useClock, "Pretend it is"), clock), checkLine(open, "Pretend you are open"), h("p", { class: "small mute" }, holidays.length ? `${holidays.length} holidays are set in Settings, Team and inbox.` : "No holidays are set. Add them in Settings, Team and inbox, and a “Whether today is a holiday” condition can use them."));
  const send = v => { if (typeof v === "string") { v = v.trim(); if (!v) return; } inputs.push(v); say.value = ""; run(); };
  const bubble = (m, last) => {
    const who = m.from === "customer" ? "in" : "out", opts = m.options || m.rows || [], text = who === "in" && !m.text ? "Shared a location" : m.kind === "media" ? `[${MEDIA_NAMES[m.media] || "File"}] ${m.text || ""}` : m.kind === "location" ? `Map pin: ${m.name || ""} ${m.address || ""} (${m.latitude}, ${m.longitude})` : m.kind === "template" ? `[template ${m.name}]` : m.text || (m.kind ? `[${m.kind}]` : "");
    return h("div", null, h("div", { class: "bubble " + who }, text), m.kind === "location_request" && last ? btn("Share a location", () => send({ text: "", location: { latitude: 22.3072, longitude: 73.1812, name: "Alkapuri, Vadodara", address: "" } }), "small") : null, opts.length ? h("div", { class: "row" }, opts.map(o => btn(o.title, () => send(o.title), "small"))) : null);
  };
  const run = async () => {
    try {
      const r = await api("flows/test", { graph, trigger, inputs, name: "Asha Patel", open_now: open.checked, holidays, ...(useClock.checked && clock.value ? { local: clock.value + ":00" } : {}) });
      if (r.state === "invalid") { onIssues(r.issues || []); return chat.replaceChildren(note("Fix the problems listed first, then try again.", "bad"), ...(r.issues || []).map(i => note(i.message, "bad"))); }
      const list = r.transcript || []; chat.replaceChildren(...list.map((m, i) => bubble(m, i === list.length - 1))); chat.scrollTop = chat.scrollHeight;
      state.replaceChildren(r.error ? note("The flow stopped: " + r.error, "bad") : r.state === "done" ? note("The flow has finished.") : "");
    } catch (e) { state.replaceChildren(note(e.message, "bad")); }
  };
  send((trigger.keywords || ["hello"])[0] || "hello");
  await modal("Try the flow (nothing is sent)", h("div", null, h("div", { class: "row end" }, btn("Pretend…", () => pretend.hidden = !pretend.hidden, "ghost small"), btn("Start again", () => { const f = inputs[0]; inputs.length = 0; send(f); }, "ghost small")), pretend, chat, state, h("div", { class: "row", style: "margin-top:8px;flex-wrap:nowrap" }, say, btn("Send", () => send(say.value), "primary"))), [["Close", null]]);
}

flowResults = async function (id) {
  let days = "30"; const box = h("div");
  const load = async () => {
    box.replaceChildren(loading());
    try {
      const a = await api("flows/analytics", { flow_id: id, ...isoDays(days) }), t = a.totals || {}, nodes = a.nodes || [], worst = nodes.reduce((m, n) => (n.stopped || 0) > (m ? m.stopped : 0) ? n : m, null), top = Math.max(1, ...nodes.map(n => n.reached || 0));
      box.replaceChildren(chips([["7", "7 days"], ["30", "30 days"], ["90", "90 days"]], days, v => { days = v; load(); }),
        h("div", { class: "stats" }, statBox(count(t.started), `Started (${count(t.in_progress)} still in it)`), statBox(count(t.done), `Finished (${pct(t.completion_rate)} of those who started)`), statBox(count(t.handed_to_person), "Handed to a person"), statBox(Number(t.avg_steps || 0).toFixed(1), "Steps each"), t.failed ? statBox(count(t.failed), "Failed") : null),
        (a.days || []).length ? bars(a.days, [["started", "Started", "#111110"]]) : null, h("h3", null, "Step by step"),
        ...(nodes.length ? nodes.map(n => h("div", { class: "rstep", style: n === worst ? "border-left:3px solid #C8161D;padding-left:8px" : "" }, h("div", { class: "row" }, h("b", { class: "grow" }, n.text ? String(n.text).slice(0, 60) : n.node), h("span", { class: "small" }, count(n.reached) + " reached it")), h("div", { class: "barline" }, h("i", { style: `width:${(n.reached || 0) / top * 100}%` })),
          n.stopped ? h("div", { class: "small " + (n === worst ? "errtext" : "mute") }, `${count(n.stopped)} stopped here (${pct(n.stopped_pct)})`) : null)) : [h("p", { class: "mute" }, "Nobody has used this flow in this time.")]));
    } catch (e) { box.replaceChildren(note(e.message, "bad")); }
  };
  load(); await modal("How this flow is doing", box, [["Close", null, "primary"]]);
};
