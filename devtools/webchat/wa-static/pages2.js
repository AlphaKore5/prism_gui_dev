// Automations · Ads · Shop · Forms · Analytics · Settings — the same screens and service calls as the desktop add-on.
"use strict";

const subTabs = (root, args, options, render) => {
  const cur = args.sub && options.some(o => o[0] === args.sub) ? args.sub : options[0][0];
  const body = h("div", null, loading());
  root.replaceChildren(chips(options, cur, v => go(current, { sub: v })), body);
  Promise.resolve(render(cur, body, args)).catch(e => body.replaceChildren(note(e.message, "bad")));
};
const pre = obj => h("textarea", { rows: 8, style: "font:12px ui-monospace,Menlo,monospace" }, JSON.stringify(obj, null, 2));

// ═════════════════════════════ Automations ═════════════════════════════
PAGES.automations = {
  title: "Automations", feature: "flows",
  render(root, args) {
    subTabs(root, args, [["flows", "Flows"], ["agents", "AI agents"], ["auto", "Automatic messages"], ["replies", "Welcome and away"]], (sub, body, a) =>
      ({ flows: flowsView, agents: agentsView, auto: autosView, replies: autoRepliesView })[sub](body, a));
  },
};

// ── flows: a chatbot that answers by itself ──
const TRIGGERS = [["keyword", "A keyword is sent"], ["first_message", "A new customer's first message"], ["default", "Any message nothing else answers"],
                  ["regex", "A message that matches a pattern"], ["ad", "A click on a click-to-WhatsApp ad"], ["button", "A template button is pressed"]];
const STEP_TYPES = [["send_text", "Say something"], ["buttons", "Ask with buttons"], ["list", "Ask with a list"], ["ask", "Ask a question"], ["condition", "Choose a path"],
  ["set_attribute", "Save a detail"], ["add_tag", "Add a tag"], ["remove_tag", "Remove a tag"], ["delay", "Wait"], ["template", "Send a template"], ["api_request", "Call another system"],
  ["handoff", "Hand over to a person"], ["agent", "Hand over to the AI agent"], ["jump_flow", "Go to another flow"], ["end", "End"], ["media", "Send a file"],
  ["send_location", "Send a location"], ["location_request", "Ask for their location"], ["webhook", "Tell another system"], ["capi_event", "Tell Meta about a result"],
  ["send_products", "Show products"], ["send_form", "Send a form"], ["request_payment", "Ask for payment"]];
const stepName = t => (STEP_TYPES.find(s => s[0] === t) || [t, t])[1];

let flowsView;                                                        // flows.js
async function flowEditor(body, id) {
  const r = await api("flows/get", { flow_id: id }), f = r.flow;
  const graph = JSON.parse(JSON.stringify(f.graph || { entry: "", order: [], nodes: {} }));
  let trigger = { ...(f.trigger || {}) };
  const name = h("input", { value: f.name });
  const steps = h("div"), issues = h("div", null, (r.issues || []).map(i => note(i.message || String(i), i.severity === "error" ? "bad" : "")));
  const order = () => (graph.order && graph.order.length ? graph.order : Object.keys(graph.nodes)).filter(k => graph.nodes[k]);
  const ids = () => order();
  const nextSel = (value, onchange) => h("select", { onchange: e => onchange(e.target.value) }, h("option", { value: "" }, "— then stop —"),
    ids().map(k => h("option", { value: k, selected: k === value }, k)));
  // the desktop's step cards (flowsteps.js): every kind with its own fields
  let issueMap = {};
  const setIssues = list => { issueMap = {}; for (const i of list || []) if (i.node) (issueMap[i.node] = issueMap[i.node] || []).push(i);
    const bad = (list || []).filter(i => i.severity === "error").length, soft = (list || []).length - bad;
    issues.replaceChildren(h("b", { style: `color:var(--${bad ? "err" : soft ? "warn" : "ok"}-ink)` }, bad ? `${bad} problems to fix before publishing` : soft ? `Ready to publish — with ${soft} things to look at` : "No problems found"), ...(list || []).map(i => note((i.node ? i.node + ": " : "") + (i.message || String(i)), i.severity === "error" ? "bad" : ""))); };
  setIssues(r.issues);
  const ctx = { graph, flowId: id, templates: [], agents: [], flows: [], products: [], forms: [], get issues() { return issueMap; },
    edited: edited_, shape: () => { edited_(); drawView(); },
    move: (nid, d) => { const o = order(), i = o.indexOf(nid), j = i + d; if (j < 0 || j >= o.length) return; [o[i], o[j]] = [o[j], o[i]]; graph.order = o; edited_(); drawSteps(); } };
  Promise.all([api("templates/list").then(x => ctx.templates = (x.templates || []).filter(t => String(t.status).toUpperCase() === "APPROVED")),
    api("ai/agents/list").then(x => ctx.agents = x.agents || []), api("flows/list").then(x => ctx.flows = x.flows || []),
    api("forms/list").then(x => ctx.forms = (x.forms || []).filter(f => f.status === "published")), api("catalog/list").then(x => ctx.products = x.products || [])]
    .map(p => p.catch(() => {}))).then(() => { if (flowView === "list") drawSteps(); });
  function drawSteps() { steps.replaceChildren(...order().map(key => stepCard(key, ctx))); }
  drawSteps();
  const viewBar = h("div"), picture = h("div");
  const drawView = () => {
    viewBar.replaceChildren(chips([["picture", "Picture"], ["list", "List of steps"]], flowView, v => { flowView = v; drawView(); }));
    steps.hidden = flowView === "picture";
    if (flowView === "list") { picture.replaceChildren(); return drawSteps(); }
    picture.replaceChildren(flowCanvas(graph, nid => {            // a click on a box opens that step in the list
      flowView = "list"; drawView();
      const el = steps.querySelector(`[data-nid="${nid}"]`);
      if (el) { el.scrollIntoView({ block: "center" }); el.style.outline = "2px solid #C8161D"; setTimeout(() => el.style.outline = "", 1500); }
    }, edited_));
  };
  drawView();
  const trigBox = h("div");
  const drawTrigger = () => trigBox.replaceChildren(h("div", { class: "row" }, h("b", null, "Starts when: "), flowTrigger(trigger), btn("Change", async () => { const v = await triggerDialog(trigger); if (v) { trigger = v; edited_(); drawTrigger(); } }, "small"),
    trigger.type === "keyword" && (trigger.keywords || []).length ? btn("Link and QR code", () => flowLinkDialog(trigger.keywords), "small") : null));
  drawTrigger();
  const save = async quiet => {
    graph.order = order();
    const res = await inLine(() => act("flows/update", { flow_id: id, name: name.value.trim() || f.name, trigger, graph }, quiet ? null : "Saved."));
    if (res) { setIssues(res.issues); if (flowView === "list") drawSteps(); }
    return res;
  };
  body.replaceChildren(h("div", { class: "bar" }, btn("← All flows", () => go("automations", { sub: "flows" }), "small"), name, flowStatus({ ...f, version: f.version || r.version }), savedNote(), h("span", { class: "grow" }),
      btn("Try it", () => { graph.order = order(); flowTry(graph, trigger, setIssues); }),
      btn("Versions", async () => {
        const vr = await api("flows/versions", { flow_id: id }), v = vr.versions || [];
        const live = f.version || Math.max(0, ...v.map(x => x.version));
        await modal("Earlier versions", h("div", null, h("p", { class: "mute" }, "Bring one back and it becomes the live version. Customers already in the flow finish the version they started."),
          ...(v.length ? v.map(x => h("div", { class: "row", style: "margin:6px 0" }, h("b", null, "Version " + x.version), h("span", { class: "grow small mute" }, when(x.published_at)), x.version === live ? pill("Live", "good")
            : btn("Bring it back", async e => { const d = e.currentTarget.closest("dialog"); if (await act("flows/rollback", { flow_id: id, version: x.version }, "Restored.")) { d.close(); d.remove(); flowEditor(body, id); } }, "small"))) : [h("p", { class: "mute" }, "It has never been published.")])), [["Close", null]]);
      }),
      btn("Results", () => flowResults(id)),
      btn("Save", () => save(), ""), btn("Publish", async () => {
        if (!await save(true)) return;
        try { const pr = await api("flows/publish", { flow_id: id }); toast(`Published as version ${pr.version || (f.version || 0) + 1}.` + (f.enabled ? "" : " Switch it on to start answering customers.")); flowEditor(body, id); }
        catch (e) { toast(e.message, true); setIssues((e.detail || {}).issues || [{ message: e.message, severity: "error" }]); if (flowView === "list") drawSteps(); }
      }, "primary"),
      btn(f.enabled ? "Switch off" : "Switch on", async () => { if (await act("flows/set_enabled", { flow_id: id, enabled: !f.enabled })) flowEditor(body, id); })),
    issues, h("div", { class: "card" }, trigBox), viewBar, picture, steps,
    h("div", { class: "row" }, btn("+ Add step", e => addStepMenu(e.currentTarget, type => {
      let k = type, i = 2;
      while (graph.nodes[k]) k = type + "_" + i++;
      graph.nodes[k] = newStepNode(type);
      const o = order(); const last = o[o.length - 1];
      if (last && graph.nodes[last] && !graph.nodes[last].next && !["buttons", "list", "end"].includes(graph.nodes[last].type)) graph.nodes[last].next = k;
      graph.order = [...o, k]; edited_(); if (!graph.entry) graph.entry = k; flowView = "list"; drawView();
      setTimeout(() => { const el = steps.querySelector(`[data-nid="${k}"]`); if (el) el.scrollIntoView({ block: "center" }); }, 0);
    }), "primary")));
  // saves the draft by itself, as the desktop does; customers see it only after Publish
  editing(async () => { graph.order = order(); const res = await api("flows/update", { flow_id: id, name: name.value.trim() || f.name, trigger, graph }); if (name.isConnected) setIssues(res.issues); });
}

// ── AI agents ──
async function agentsView(body, args) {
  if (args.agent_id) return agentEditor(body, args.agent_id);
  const [list, st] = await Promise.all([api("ai/agents/list").then(r => r.agents || []), api("ai/status").catch(() => ({}))]);
  const u = st.usage || {};
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "An AI agent answers customers from what you teach it, and hands over to your team when it should." +
      (u.limit ? ` ${u.replies || 0} of ${u.limit} AI replies used this month.` : "")),
    btn("Questions it could not answer", () => agentGaps()),
    btn("New agent", async () => { const r = await act("ai/agents/create", { name: "New agent", instructions: "" }); if (r) agentsView(body, { agent_id: r.agent_id }); }, "primary")),
    table([["Name", a => h("b", null, a.name)], ["Status", a => h("div", { class: "row" }, status(a.status || (a.enabled ? "live" : "draft")), a.is_default ? pill("Default", "info") : null)],
           ["Knows", a => (a.documents || 0) + " documents"], ["", a => h("div", { class: "row" },
             btn(a.enabled ? "Switch off" : "Switch on", async () => { if (await act("ai/agents/set_enabled", { agent_id: a.id, enabled: !a.enabled })) agentsView(body, {}); }, "small"),
             a.is_default ? null : btn("Make default", async () => { if (await act("ai/agents/set_default", { agent_id: a.id }, "This agent answers new chats.")) agentsView(body, {}); }, "small"),
             btn("Delete", async () => { if (await confirmIt("Delete " + a.name + "?", "What it learned goes too.", "Delete", "danger") && await act("ai/agents/delete", { agent_id: a.id }, "Deleted.")) agentsView(body, {}); }, "small danger"))]],
      list, a => agentsView(body, { agent_id: a.id })));
  if (!list.length) body.lastElementChild.replaceWith(emptyState("🤖", "No AI agent yet", "Make one, teach it about your business, and it answers customers day and night.", btn("New agent", () => body.querySelector(".bar .primary").click(), "primary")));
}

async function agentGaps() {
  const gaps = (await api("ai/gaps/list")).gaps || [];
  await modal("Questions it could not answer", gaps.length ? h("div", null, gaps.map(g => h("div", { class: "card" }, h("b", null, g.question || g.text), h("div", { class: "small mute" }, (g.count || 1) + " times"),
    h("div", { class: "row" }, btn("Answer it", async () => { const v = await form("Teach the answer", [{ key: "answer", label: g.question || g.text, type: "textarea", required: true }]); if (v) act("ai/gaps/answer", { gap_id: g.id, answer: v.answer }, "Learned."); }, "small"),
      btn("Ignore", () => act("ai/gaps/ignore", { gap_id: g.id }, "Ignored."), "small"))))) : empty("Nothing yet — good."), [["Close", null]]);
}

async function agentEditor(body, id) {
  const a = (await api("ai/agents/get", { agent_id: id })).agent;
  const fields = [{ key: "name", label: "Name", value: a.name, required: true },
    { key: "instructions", label: "How it should behave", type: "textarea", rows: 6, value: a.instructions, placeholder: "e.g. You answer for Patel Constructions. Be short and polite. Never promise a price; offer a site visit." },
    { key: "handoff_words", label: "Hand over to a person when the customer says", type: "tags", value: a.handoff_words },
    { key: "max_replies", label: "Most replies in one chat before handing over", type: "number", value: a.max_replies },
    { key: "business_hours_only", label: "Only answer outside business hours", type: "check", value: a.business_hours_only }];
  const formBox = h("div", null, fields.map(field));
  const know = h("div", null, loading()), test = h("div", { class: "msgs", style: "min-height:160px;border-radius:var(--in)" }), said = [];
  const loadKnow = async () => {
    const k = (await api("ai/knowledge/list", { agent_id: id })).documents || [];
    know.replaceChildren(table([["What", d => h("b", null, d.title || d.source || d.url || "Text")], ["Kind", d => d.kind || ""], ["Size", d => (d.characters || 0) + " characters"],
      ["", d => h("div", { class: "row" }, d.url ? btn("Read again", () => act("ai/knowledge/refresh", { agent_id: id, document_id: d.id }, "Reading it again."), "small") : null,
        btn("Remove", async () => { if (await act("ai/knowledge/delete", { agent_id: id, document_id: d.id }, "Removed.")) loadKnow(); }, "small danger"))]], k));
  };
  const teach = async kind => {
    const f = { text: [{ key: "title", label: "Title", required: true }, { key: "body", label: "What it should know", type: "textarea", rows: 8, required: true }],
      url: [{ key: "url", label: "Web page", required: true }, { key: "title", label: "Title" }], site: [{ key: "url", label: "Your website (it reads the pages it finds)", required: true }],
      faq: [{ key: "question", label: "Question", required: true }, { key: "answer", label: "Answer", type: "textarea", required: true }] }[kind];
    const v = await form("Teach it", f, "Add");
    if (!v) return;
    const route = { text: "ai/knowledge/add_text", url: "ai/knowledge/add_url", site: "ai/knowledge/add_site", faq: "ai/knowledge/add_faq" }[kind];
    if (await act(route, { agent_id: id, ...(kind === "text" ? { kind: "text", source: "" } : {}), ...v }, "Added.")) loadKnow();
  };
  const save = async quiet => {
    const v = readFields(formBox, fields);
    return act("ai/agents/update", { agent_id: id, changes: v }, quiet ? null : "Saved.");
  };
  const ask = h("input", { placeholder: "Ask it what a customer would ask", onkeydown: e => e.key === "Enter" && sendTest() });
  async function sendTest() {
    const q = ask.value.trim(); if (!q) return;
    if (!await save(true)) return;
    said.push({ from: "customer", text: q }); ask.value = "";
    test.append(h("div", { class: "bubble in" }, q));
    const r = await act("ai/test", { agent_id: id, messages: said });
    const ans = (r && r.answer) || {};
    const reply = ans.handoff ? "[hands over to your team" + (ans.reason ? ": " + ans.reason : "") + "]" : ans.reply || (r ? "" : "[it could not answer]");
    said.push({ from: "bot", text: ans.reply || "" }); test.append(h("div", { class: "bubble out" }, reply)); test.scrollTop = test.scrollHeight;
  }
  body.replaceChildren(h("div", { class: "bar" }, btn("← All agents", () => go("automations", { sub: "agents" }), "small"), h("h2", { style: "margin:0" }, a.name), status(a.status), h("span", { class: "grow" }),
      btn("Results", () => agentResults(id)), btn("Save", () => save()), btn("Publish", async () => { if (await save(true) && await act("ai/agents/publish", { agent_id: id }, "Published. Customers get this version.")) agentEditor(body, id); }, "primary"),
      a.published_at ? btn("Unpublish", async () => { if (await act("ai/agents/unpublish", { agent_id: id }, "Unpublished.")) agentEditor(body, id); }) : null),
    h("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:12px" },
      h("div", { class: "card" }, h("h3", null, "How it behaves"), formBox),
      h("div", null, h("div", { class: "card" }, h("h3", null, "What it knows"), h("div", { class: "row" }, btn("Add text", () => teach("text"), "small"), btn("Add a web page", () => teach("url"), "small"),
          btn("Read my website", () => teach("site"), "small"), btn("Add a question and answer", () => teach("faq"), "small")), know),
        h("div", { class: "card" }, h("h3", null, "Try it"), test, h("div", { class: "row", style: "margin-top:8px" }, ask, btn("Ask", sendTest, "primary"))))));
  loadKnow();
}

// ── automatic messages: on a date, or a drip ──
const AUTO_PRESETS = [["birthday", "date", "Birthday message", "Every year, on the day.", { match: "yearly", offset_days: 0, time: "10:00" }],
  ["anniversary", "date", "Anniversary message", "Every year, on the day.", { match: "yearly", offset_days: 0, time: "10:00" }],
  ["appointment", "date", "Appointment reminder", "The day before, once.", { match: "once", offset_days: -1, time: "09:00" }],
  ["payment_due", "date", "Payment reminder", "Three days before it is due.", { match: "once", offset_days: -3, time: "10:00" }],
  ["payment_late", "date", "Payment overdue reminder", "Three days after it was due.", { match: "once", offset_days: 3, time: "10:00" }],
  ["welcome", "drip", "Welcome series", "For everyone who gets a tag; three messages over a week.", { trigger: { type: "tag", tag: "new-lead" }, steps: [{ delay_minutes: 0 }, { delay_minutes: 2880 }, { delay_minutes: 7200 }], stop: { on_reply: true, tags: [] } }],
  ["followup", "drip", "Follow-up after an enquiry", "You add the people; two messages.", { trigger: { type: "manual" }, steps: [{ delay_minutes: 0 }, { delay_minutes: 4320 }], stop: { on_reply: true, tags: [] } }]];

// ── welcome, away, business hours (inbox settings) ──
const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];
async function autoRepliesView(body) {
  const st = (await api("inbox/settings/get")).settings || {};
  const hours = st.business_hours, w = st.welcome || {}, o = st.off_hours || {};
  const always = h("input", { type: "checkbox", checked: !hours });
  const rows = DAYS.map(([k, l]) => { const span = hours && hours.days && hours.days[k] && hours.days[k][0];
    return { k, on: h("input", { type: "checkbox", checked: !!span || (!hours && !["sun"].includes(k)) }), a: h("input", { type: "time", value: span ? span[0] : "10:00" }), b: h("input", { type: "time", value: span ? span[1] : "19:00" }), l }; });
  const tpls = api("templates/list").then(r => (r.templates || []).filter(t => String(t.status).toUpperCase() === "APPROVED")).catch(() => []);
  // auto_reply.py: words (and a file if you like) or an approved template
  const block = (title, x, hint) => {
    const on = h("input", { type: "checkbox", role: "switch", checked: !!x.enabled, "aria-label": "Send it" });
    const mode = h("select", { "aria-label": "What is sent" }, h("option", { value: "text" }, "Words, and a file if you like"), h("option", { value: "template" }, "An approved template"));
    mode.value = x.template ? "template" : "text";
    const text = h("textarea", { rows: 3, "aria-label": "The words" }, x.text || ""), every = h("input", { type: "number", "aria-label": "At most once in this many hours", min: 1, max: 168, value: x.once_per_hours || 12, style: "width:80px" });
    let assetId = x.asset_id || null;
    const fileName = h("span", { class: "grow small" }, assetId ? "File " + assetId : "No file — words only");
    if (assetId) api("media/list").then(r => { const a = (r.assets || []).find(m => m.id === assetId); if (a) fileName.textContent = a.name || a.file_name || a.id; }).catch(() => {});
    const words = h("div", null, text, h("label", { class: "f" }, h("span", null, "File under the words"), h("div", { class: "row" }, fileName,
      btn("Choose…", async () => { const a = await pickMedia(); if (a) { assetId = a.id; fileName.textContent = a.name || a.file_name || a.id; } }, "small"),
      btn("Remove", () => { assetId = null; fileName.textContent = "No file — words only"; }, "ghost small")), h("small", null, "With a file, the words become its caption.")));
    const picker = h("select", { "aria-label": "Template" }), blanks = h("div"); let list = [], edits = [];
    const drawBlanks = () => {
      const t = list[picker.value], saved = x.template && t && x.template.name === t.name ? x.template.body || [] : [];
      const ns = t ? [...new Set((bodyText(t).match(/\{\{\s*(\d+)\s*\}\}/g) || []).map(m => Number(m.replace(/\D/g, ""))))].sort((p, q) => p - q) : [];
      edits = ns.map((n, k) => h("input", { value: saved[k] || "", placeholder: "What to put for value " + n }));
      blanks.replaceChildren(...edits.map((e, k) => h("label", { class: "f" }, h("span", null, "Value " + ns[k]), e)));
    };
    picker.onchange = drawBlanks;
    tpls.then(ts => { list = ts; picker.replaceChildren(h("option", { value: "" }, ts.length ? "Choose a template" : "No approved template yet"), ...ts.map((t, i) => h("option", { value: i }, t.name + " · " + (t.language || "")))); 
      const i = x.template ? ts.findIndex(t => t.name === x.template.name) : -1; picker.value = i >= 0 ? i : ""; drawBlanks(); });
    const tpl = h("div", null, picker, blanks);
    const show = () => { words.hidden = mode.value === "template"; tpl.hidden = mode.value !== "template"; };
    mode.onchange = show; show();
    return { node: h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { class: "grow", style: "margin:0" }, title), on), h("p", { class: "small mute" }, hint), mode, words, tpl,
        h("div", { class: "row small mute" }, "At most once every", every, "hours to the same person")),
      value: () => { const t = list[picker.value];
        return { ...x, enabled: on.checked, once_per_hours: Number(every.value) || 12, text: text.value.trim(), asset_id: mode.value === "text" ? assetId : null,
          template: mode.value === "template" && t ? { name: t.name, language: t.language || "en_US", body: edits.map(e => e.value.trim()) } : null }; } };
  };
  const welcome = block("Welcome message", w, "Sent when someone writes to you for the first time."), away = block("Away message", o, "Sent when someone writes outside business hours or on a holiday.");
  // holidays.py: a dated list, at most 60, each day once
  const hol = (st.holidays || []).map(x => typeof x === "string" ? { date: x, name: "" } : { date: x.date, name: x.name || "" });
  const holBox = h("div");
  const drawHol = () => holBox.replaceChildren(...(hol.length ? hol.map((d, i) => h("div", { class: "row", style: "flex-wrap:nowrap;margin:4px 0" },
      h("input", { type: "date", value: d.date, style: "width:170px", oninput: e => d.date = e.target.value }),
      h("input", { value: d.name, maxlength: 60, placeholder: "What it is, e.g. Diwali", oninput: e => d.name = e.target.value }),
      btn("✕", () => { hol.splice(i, 1); drawHol(); }, "ghost small"))) : [h("p", { class: "small mute" }, "No holidays. Add the days you are closed and a flow can answer differently on them.")]),
    h("div", { class: "row" }, hol.length < 60 ? btn("+ Add a day", () => { hol.push({ date: new Date().toISOString().slice(0, 10), name: "" }); drawHol(); }, "ghost small") : null,
      btn("Add national holidays", () => {
        const t = new Date(), iso = d => d.toISOString().slice(0, 10), fixed = [[0, 26, "Republic Day"], [7, 15, "Independence Day"], [9, 2, "Gandhi Jayanti"]];
        const year = fixed.some(([m, d]) => new Date(t.getFullYear(), m, d, 12) >= t) ? t.getFullYear() : t.getFullYear() + 1;
        for (const [m, d, n] of fixed) { const day = new Date(Date.UTC(year, m, d)); if ((year !== t.getFullYear() || day >= new Date(iso(t))) && !hol.some(x => x.date === iso(day))) hol.push({ date: iso(day), name: n }); }
        hol.sort((p, q) => p.date.localeCompare(q.date)); drawHol();
      }, "ghost small")));
  drawHol();
  const cleanHol = () => { const seen = new Set(); return hol.filter(x => x.date && !seen.has(x.date) && seen.add(x.date)).map(x => x.name.trim() ? { date: x.date, name: x.name.trim().slice(0, 60) } : { date: x.date })
    .sort((p, q) => p.date.localeCompare(q.date)).slice(0, 60); };
  body.replaceChildren(h("div", { class: "card" }, h("h3", null, "Business hours"), h("label", { class: "check" }, always, "Always open"),
      h("div", { class: "hoursbox" }, rows.map(r => h("div", { class: "row", style: "margin:4px 0" }, h("label", { class: "check", style: "width:140px;margin:0" }, r.on, r.l), r.a, h("span", null, "to"), r.b))),
      h("div", { class: "sect" }, "Holidays"), h("div", null, holBox, h("small", null, "Days you are closed. A flow can check “Is today a holiday?” and answer differently."))),
    welcome.node, away.node,
    h("div", { class: "row end", style: "margin-top:12px" }, btn("Save", async () => {
      const days = {}; rows.forEach(r => { if (r.on.checked) days[r.k] = [[r.a.value, r.b.value]]; });
      const settings = { ...st, business_hours: always.checked ? null : { tz: "Asia/Kolkata", days }, welcome: welcome.value(), off_hours: away.value(), holidays: cleanHol() };
      act("inbox/settings/save", { settings }, "Saved.");
    }, "primary")));
}

// ═════════════════════════════ Ads ═════════════════════════════
PAGES.ads = {
  title: "Ads", feature: "ads_manager",
  render(root, args) { subTabs(root, args, [["ads", "Ads"], ["audiences", "Audiences"], ["suggestions", "Suggestions"]], (sub, body) => ({ ads: adsView, audiences: audiencesView, suggestions: suggestionsView })[sub](body)); },
};
// ═════════════════════════════ Shop ═════════════════════════════
PAGES.shop = {
  title: "Shop", feature: "commerce",
  render(root, args) { subTabs(root, args, [["products", "Products"], ["orders", "Orders"], ["payments", "Payments"], ["settings", "Settings"]], (sub, body) => ({ products: productsView, orders: ordersView, payments: paymentsView, settings: shopSettings })[sub](body)); },
};
// shop_orders.py: one order, from orders/get, with its payments and the moves its state allows
const ORDER_NEXT = { draft: ["awaiting_payment", "cancelled"], awaiting_payment: ["paid", "failed", "cancelled", "draft"], failed: ["awaiting_payment", "cancelled", "draft"],
  paid: ["processing", "shipped", "completed", "refunded", "cancelled"], processing: ["shipped", "completed", "refunded", "cancelled"], shipped: ["completed", "refunded"], completed: ["refunded"] };
async function orderDialog(orderId) {
  const box = h("div", null, loading()), msg = h("input", { placeholder: "Optional words for the customer, like a tracking number" }), err = h("div");
  const say = (t, bad) => err.replaceChildren(note(t, bad ? "bad" : "good"));
  const run = async (route, data, done) => { try { const r = await api(route, data); say(done); draw(r.order || (await api("orders/get", { order_id: orderId })).order); } catch (e) { say(e.message, true); } };
  function draw(o) {
    const cur = o.currency, m = v => money(v, cur), pays = o.payments || [], st = o.status;
    const sums = [["Items", "subtotal_paise"], ["Discount", "discount_paise"], ["Tax", "tax_paise"], ["Shipping", "shipping_paise"]].filter(([, k]) => o[k] || k === "subtotal_paise")
      .map(([l, k]) => h("div", { class: "row small mute" }, h("span", { class: "grow" }, l), m(k === "discount_paise" ? -o[k] : o[k])));
    const acts = [];
    if (["draft", "failed", "awaiting_payment"].includes(st) && o.contact_id) acts.push(
      btn(st === "awaiting_payment" ? "Ask again in the chat" : "Ask the customer to pay", () => run("payments/request", { order_id: o.id, send: true }, "Asked in the chat."), "primary"),
      btn("Make a link only", () => run("payments/request", { order_id: o.id, send: false }, "Link made. Copy it from the payment below.")));
    else if (["draft", "failed"].includes(st)) acts.push(h("span", { class: "small mute" }, "Choose a customer for this order before asking for payment."));
    for (const s of (ORDER_NEXT[st] || []).filter(x => ["processing", "shipped", "completed"].includes(x)))
      acts.push(btn("Mark: " + { processing: "Being prepared", shipped: "Shipped", completed: "Done" }[s], () => run("orders/status", { order_id: o.id, status: s, note: msg.value.trim() }, "Updated. The customer was told in the chat.")));
    if (!["cancelled", "refunded", "completed"].includes(st)) acts.push(btn("Cancel order", async () => {
      if (await confirmIt("Cancel order", `Cancel order ${o.reference_id}? Any open payment request is cancelled too.`, "Cancel order", "danger")) run("orders/cancel", { order_id: o.id }, "Cancelled."); }, "ghost danger"));
    box.replaceChildren(h("div", { class: "row" }, h("b", { class: "grow" }, (o.contact_name || "No customer chosen") + (o.contact_phone ? "  ·  " + phone(o.contact_phone) : "")), orderPill(st)),
      ...(o.items || []).map(i => h("div", { class: "row" }, h("span", { class: "grow" }, i.quantity + " × " + i.name), m(i.line_paise))), ...sums,
      h("div", { class: "row" }, h("b", { class: "grow" }, "Total"), h("b", null, m(o.total_paise))), o.note ? h("p", { class: "small mute" }, "Note: " + o.note) : null,
      h("div", { class: "sect" }, "Payments"),
      ...(pays.length ? pays.map(p => h("div", { class: "row", title: ["failed", "expired"].includes(p.status) ? p.last_error || "" : "" },
        h("span", { class: "grow small" }, [PAY_HOW[p.provider] || p.provider, m(p.amount_paise), (p.method || "").toUpperCase(), p.refunded_paise ? m(p.refunded_paise) + " given back" : "", when(p.paid_at || p.created_at)].filter(Boolean).join("  ·  ")), payPill(p.status),
        ["created", "pending"].includes(p.status) && p.link_url ? btn("Copy link", () => navigator.clipboard.writeText(p.link_url).then(() => toast("Copied the payment link.")), "ghost small") : null,
        ["created", "pending"].includes(p.status) ? btn("Check", () => run("payments/check", { payment_id: p.id }, "Checked."), "ghost small") : null,
        ["captured", "partially_refunded"].includes(p.status) ? btn("Give money back…", async () => { if (await refundDialog(p.id)) { say("Recorded."); draw((await api("orders/get", { order_id: o.id })).order); } }, "ghost small") : null))
        : [h("p", { class: "small mute" }, "No payment asked for yet.")]),
      h("label", { class: "f" }, h("span", null, "Tell the customer"), msg), h("div", { class: "row" }, ...acts), err);
  }
  api("orders/get", { order_id: orderId }).then(r => draw(r.order)).catch(e => box.replaceChildren(note(e.message, "bad")));
  await modal("Order", box, [["Close", null, "primary"]]);
}
// RefundDialog: payments/get, then give back through Razorpay or just record it
async function refundDialog(paymentId) {
  let p; try { p = (await api("payments/get", { payment_id: paymentId })).payment; } catch (e) { toast(e.message, true); return false; }
  const left = p.amount_paise - (p.refunded_paise || 0), cur = p.currency;
  const amount = h("input", { value: (left / 100).toFixed(2), inputmode: "decimal" }), speed = h("select", null, h("option", { value: "normal" }, "Normal (about 5 to 7 days)"), h("option", { value: "instant" }, "Instant, when the bank allows it"));
  const reason = h("input", { placeholder: "For your records" }), err = h("div");
  const go = async recordOnly => {
    const v = Number(amount.value); if (!(v > 0) || Math.round(v * 100) > left) { err.replaceChildren(note("Write an amount up to " + money(left, cur) + ".", "bad")); return undefined; }
    try { await api("payments/refund", { payment_id: p.id, amount: amount.value.trim(), speed: speed.value, reason: reason.value.trim(), record_only: recordOnly }); return true; }
    catch (e) { err.replaceChildren(note(e.message, "bad")); return undefined; }
  };
  return !!await modal("Give money back", h("div", null, h("p", { class: "mute" }, `Received ${money(p.amount_paise, cur)} for order ${p.reference_id || ""}.`),
    h("label", { class: "f" }, h("span", null, "Amount (Rs)"), amount, h("small", null, "Up to " + money(left, cur) + ", what is left of this payment.")),
    h("label", { class: "f" }, h("span", null, "How fast"), speed), h("label", { class: "f" }, h("span", null, "Reason"), reason),
    h("p", { class: "small mute" }, "If you already refunded this in your Razorpay dashboard, record it instead."), err),
    [["Cancel", null], ["I refunded it elsewhere — just record it", () => go(true)], ["Give it back", () => go(false), "primary"]]);
}
// ═════════════════════════════ Forms ═════════════════════════════
PAGES.forms = { title: "Forms", feature: "forms" };                  // render: shop.js
const FIELD_KINDS = [["text", "Short answer"], ["paragraph", "Long answer"], ["phone", "Phone"], ["email", "Email"], ["number", "Number"], ["date", "Date"], ["dropdown", "Pick one (list)"],
                     ["radio", "Pick one (buttons)"], ["checkbox", "Pick several"], ["optin", "Agree box"]];
let formEditor;                                                       // settings.js

// ═════════════════════════════ Analytics ═════════════════════════════
let range = "30";
PAGES.analytics = {
  title: "Analytics",
  async render(root) {
    const span = isoDays(range), r = await api("reports/dashboard", span);
    const days = (r.overview || {}).days || [];
    const sum = k => days.reduce((a, d) => a + (d[k] || 0), 0);
    const stat = (v, l) => h("div", { class: "stat" }, h("b", null, v), h("span", null, l));
    const dl = kind => btn("Download " + kind, async () => { const x = await act("reports/download", { kind, ...span }); if (x) download(kind + ".csv", x.csv || ""); }, "small");
    root.replaceChildren(h("div", { class: "bar" }, chips([["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["month", "This month"]], range, v => { range = v; PAGES.analytics.render(root); }), h("span", { class: "grow" }),
        r.can_download ? h("div", { class: "row" }, dl("messages"), dl("campaigns"), dl("agents")) : null),
      h("div", { class: "stats" }, stat(sum("sent"), "Sent"), stat(sum("delivered"), "Delivered"), stat(sum("read"), "Read"), stat(sum("received"), "Received"), stat(sum("failed"), "Failed"),
        stat(sum("new_chats"), "New chats"), stat(sum("new_contacts"), "New contacts"), stat(r.open_chats ?? 0, "Open chats now")),
      h("div", { class: "card" }, h("h3", null, "Messages each day"), bars(days, [["sent", "Sent", "#111110"], ["read", "Read", "#1F7A3A"], ["received", "Received", "#C8161D"]])),
      h("div", { class: "card" }, h("h3", null, "Opt-ins and opt-outs"), (r.optins || {}).now ? h("div", { class: "stats" }, stat(count(r.optins.now.opted_in), "can be messaged now"),
        stat(count(r.optins.now.opted_out), "opted out"), stat(count((r.optins.totals || {}).opt_in), "opted in in this time"), stat(count((r.optins.totals || {}).opt_out), "opted out in this time")) : null,
        bars((r.optins || {}).days || [], [["opt_in", "Opted in", "#1F7A3A"], ["opt_out", "Opted out", "#C8161D"]])),
      h("div", { class: "card" }, h("h3", null, "Campaigns"), table([["Campaign", c => c.name], ["Sent", c => c.sent], ["Read", c => c.read + " (" + ((c.rates || {}).read ?? 0) + "%)"], ["Replied", c => c.replied],
        ["Clicked", c => c.clicked], ["Failed", c => c.failed], ["Spend", c => rupees(c.spend)]], r.campaigns || [], c => go("campaigns", { campaign_id: c.id }))),
      h("div", { class: "card" }, h("h3", null, "Your team"), table([["Who", a => h("b", null, a.name)], ["Role", a => a.role || ""], ["Chats", a => count(a.chats)], ["Replies", a => count(a.replies)],
        ["Closed", a => count(a.resolved)], ["Open now", a => count(a.open_now)], ["Average reply time", a => a.avg_reply_seconds == null ? "" : a.avg_reply_seconds < 60 ? Math.round(a.avg_reply_seconds) + " s" : Math.round(a.avg_reply_seconds / 60) + " min"]],
        Array.isArray(r.agents) ? r.agents : (r.agents || {}).agents || [])),
      r.usage ? usageCard(r.usage) : null);
  },
};
function usageCard(u) {
  const t = u.totals || {}, CAT = { MARKETING: "Marketing", UTILITY: "Utility", AUTHENTICATION: "Authentication", SERVICE: "Service (replies within 24 hours)" };
  const stat = (v, l) => h("div", { class: "stat" }, h("b", null, v), h("span", null, l));
  return h("div", { class: "card" }, h("h3", null, "What it cost"),
    h("div", { class: "stats" }, stat(count(t.messages), "messages"), stat(count(t.billable), "charged by Meta"), stat(rupees(t.cost), "cost"), stat(rupees(t.cost_with_gst), "with 18% GST")),
    table([["Kind", c => CAT[c.category] || c.category], ["Messages", c => count(c.messages)], ["Charged", c => count(c.billable)], ["Each", c => c.rate ? "₹" + Number(c.rate).toFixed(4) : "Free"], ["Cost", c => rupees(c.cost)]], u.by_category || []),
    (u.days || []).length ? bars(u.days.map(d => ({ day: d.day, cost: Math.round(d.cost) })), [["cost", "Cost each day (₹)", "#C8161D"]]) : null);
}

// ═════════════════════════════ Settings ═════════════════════════════
const SETTINGS = [["connection", "Connection"], ["test", "Test message"], ["team", "Team and inbox"], ["replies", "Quick replies"], ["media", "Media library"], ["tags", "Tags and attributes"],
  ["compliance", "Opt-in and opt-out"], ["profile", "Business profile"], ["plan", "Plan and usage"], ["acquire", "Links and QR"], ["bluetick", "Blue tick"], ["stores", "Stores"],
  ["developers", "Developers"], ["capi", "Meta conversions"], ["audit", "Audit log"], ["sso", "Single sign-on"], ["partner", "Branding and resellers"]];
const SETTING_GROUPS = [["Your number", ["connection", "test", "profile", "bluetick", "acquire"]], ["Daily work", ["team", "replies", "media", "tags", "notifications", "compliance"]],
  ["Plan and business", ["plan", "stores", "partner"]], ["Advanced", ["developers", "capi", "audit", "sso"]]];
PAGES.settings = {
  title: "Settings",
  render(root, args) {
    const cur = SETTINGS.some(s => s[0] === args.section) ? args.section : "connection";
    const body = h("div", null, loading()), placed = SETTING_GROUPS.flatMap(g => g[1]);
    const groups = [...SETTING_GROUPS, ["More", SETTINGS.map(s => s[0]).filter(k => !placed.includes(k))]].map(([g, ks]) => [g, SETTINGS.filter(s => ks.includes(s[0])).sort((a, b) => ks.indexOf(a[0]) - ks.indexOf(b[0]))]).filter(g => g[1].length);
    const pick = h("select", { class: "menupick", "aria-label": "Settings page", onchange: () => go("settings", { section: pick.value }) }, groups.map(([g, ks]) => h("optgroup", { label: g }, ks.map(([k, l]) => h("option", { value: k }, l)))));      // phones
    pick.value = cur;
    root.replaceChildren(h("div", { class: "split" }, h("div", { class: "menu" }, groups.flatMap(([g, ks]) => [h("div", { class: "sect" }, g), ...ks.map(([k, l]) => h("button", { type: "button", class: k === cur ? "cur" : "", onclick: () => go("settings", { section: k }) }, l))])), pick, body));
    Promise.resolve(SECTION[cur](body)).catch(e => body.replaceChildren(note(e.message, "bad")));
  },
};
const card = (title, ...kids) => h("div", { class: "card" }, h("h3", null, title), ...kids);
const scopeWords = s => ({ "messages:send": "Send messages", "messages:read": "Read messages", "template_messages:send": "Send template messages", "contacts:read": "Read contacts", "contacts:write": "Add and change contacts", "templates:read": "Read templates", "campaigns:read": "Read campaigns", "campaigns:write": "Create and send campaigns" })[s] || s;
const SECTION = {
  async connection(b) {
    const n = await api("numbers/limits"), co = await api("coexistence/numbers").catch(() => ({ numbers: [] }));
    b.replaceChildren(card("Your WhatsApp number", (n.numbers || []).length ? table([["Number", x => h("b", null, x.display)], ["Name", x => x.verified_name || ""], ["Status", x => status(x.status)],
        ["Quality", x => status(x.quality)], ["Can message a day", x => x.unlimited ? "Unlimited" : (x.daily_limit || "") + (x.next_limit ? " (next: " + x.next_limit + ")" : "")]], n.numbers) : empty("No number connected yet."),
      h("div", { class: "row", style: "margin-top:10px" }, btn("Check again", async () => { if (await act("numbers/refresh", {}, "Up to date.")) SECTION.connection(b); }),
        btn("Connect a number", async () => { const r = await act("onboarding/link", {}); if (r && r.url) { openOutside(r.url); toast("Meta opened in a new tab. Finish there, then press Check again."); } }, "primary"),
        btn("Keep using the WhatsApp Business app too", async () => { const r = await act("onboarding/link", { coexistence: true }); if (r && r.url) openOutside(r.url); }))),
      (co.numbers || []).some(x => x.coexistence) ? card("Business app and Prism together", table([["Number", x => x.display], ["State", x => x.state || ""], ["", x => btn("Bring chats across", () => act("coexistence/sync", { number_id: x.id }, "Bringing your chats."), "small")]], co.numbers)) : null);
  },
  async test(b) {
    const ts = ((await api("templates/list")).templates || []).filter(t => t.status === "APPROVED");
    const fields = [{ key: "to", label: "Send to (your own number)", required: true, placeholder: "9198xxxxxxxx" }, { key: "template", label: "Template", type: "select", options: ts.map(t => [t.name, t.name]) }];
    const box = h("div", null, fields.map(field));
    b.replaceChildren(card("Send yourself a test", h("p", { class: "mute" }, "Check that your number works by sending an approved template to your own phone."), box,
      btn("Send test", () => { const v = readFields(box, fields), t = ts.find(x => x.name === v.template) || {}; act("campaigns/test", { to: v.to, template_name: v.template, language: t.language || "en_US", variables: Object.fromEntries(varsOf(bodyText(t)).map(n => [n, { source: "static", value: "Test" }])) }, "Sent. Check your phone."); }, "primary")));
  },
  async team(b) {
    const a = await api("inbox/agents/list"), st = (await api("inbox/settings/get")).settings || {};
    const rules = [{ key: "routing", label: "When a chat needs a person", type: "select", value: st.routing, options: [["least_busy", "Give it to the teammate with the fewest open chats"], ["round_robin", "Take turns"], ["manual", "Nobody — people pick up chats themselves"]] },
      { key: "sla_minutes", label: "Warn if nobody answers within (minutes)", type: "number", value: st.sla_minutes }, { key: "auto_resolve_hours", label: "Close a quiet chat after (hours)", type: "number", value: st.auto_resolve_hours }];
    const box = h("div", null, rules.map(field));
    b.replaceChildren(card("Your team", h("p", { class: "mute small" }, "Teammates sign in with their own Prism seat. Change what each can do here."),
        table([["Name", x => h("b", null, x.name)], ["Role", x => h("select", { onchange: e => act("inbox/agents/update", { agent_id: x.id, changes: { role: e.target.value } }, "Saved.") },
            [["owner", "Owner"], ["manager", "Manager"], ["agent", "Agent"]].map(([v, l]) => h("option", { value: v, selected: v === x.role }, l)))],
          ["Taking chats", x => h("input", { type: "checkbox", checked: x.available, onchange: e => act("inbox/agents/update", { agent_id: x.id, changes: { available: e.target.checked } }, "Saved.") })],
          ["Hide customer numbers", x => h("input", { type: "checkbox", checked: x.masked, onchange: e => act("inbox/agents/update", { agent_id: x.id, changes: { masked: e.target.checked } }, "Saved.") })],
          ["Active", x => h("input", { type: "checkbox", checked: x.active, onchange: e => act("inbox/agents/update", { agent_id: x.id, changes: { active: e.target.checked } }, "Saved.") })]], a.agents || [])),
      card("How chats are shared", box, h("div", { class: "row end" }, btn("Save", () => act("inbox/settings/save", { settings: { ...st, ...readFields(box, rules) } }, "Saved."), "primary"))),
      card("Supervise", btn("See who is answering what, now", async () => {
        const r = await act("inbox/monitor", {}), m = r && (r.monitor || r); if (!m) return;
        info("Right now", h("div", { class: "stats" }, ...Object.entries(m.by_state || {}).map(([k, v]) => statBox(v, k.replace(/_/g, " ") + " chats")),
            statBox(m.unassigned_requests || 0, "waiting for a person"), statBox(m.sla_breaches || 0, "waited too long")),
          table([["Who", x => h("b", null, x.name)], ["Role", x => x.role], ["Taking chats", x => x.available ? pill("Yes", "good") : pill("No")], ["Open chats", x => x.open]], m.per_agent || []));
      })));
  },
  async replies(b) {
    const list = (await api("inbox/canned/list")).canned || [];
    b.replaceChildren(card("Quick replies", h("p", { class: "mute small" }, "Type / and the shortcut in a chat to use one. {{first_name}} becomes the customer's name."),
      table([["Shortcut", c => h("b", null, "/" + c.shortcut)], ["Message", c => c.body], ["", c => btn("Delete", async () => { if (await act("inbox/canned/delete", { shortcut: c.shortcut }, "Deleted.")) SECTION.replies(b); }, "small danger")]], list),
      h("div", { class: "row", style: "margin-top:10px" }, btn("New quick reply", async () => {
        const v = await form("New quick reply", [{ key: "shortcut", label: "Shortcut", required: true, placeholder: "hours" }, { key: "body", label: "Message", type: "textarea", required: true }]);
        if (v && await act("inbox/canned/save", { ...v, asset_id: null }, "Saved.")) SECTION.replies(b);
      }, "primary"))));
  },
  async media(b) {
    const r = await api("media/list"), q = r.quota || {};
    const up = h("input", { type: "file", multiple: true, hidden: true, onchange: async () => { for (const f of up.files) { if (f.size > 16e6) { toast(f.name + " is over 16 MB.", true); continue; } await act("media/upload", { filename: f.name, mime: f.type, data: await fileB64(f), _timeout: 120 }, "Uploaded " + f.name); } SECTION.media(b); } });
    b.replaceChildren(card("Media library", h("p", { class: "mute small" }, `${r.total || 0} files · ${Math.round((q.used || 0) / 1024)} KB of ${Math.round((q.limit || 0) / 1048576)} MB used`),
      table([["File", a => h("b", null, a.filename)], ["Kind", a => a.kind], ["Size", a => Math.round(a.size / 1024) + " KB"], ["Added", a => when(a.created_at)],
             ["", a => btn("Delete", async () => { if (await confirmIt("Delete " + a.filename + "?", "Templates and flows that use it stop showing it.", "Delete", "danger") && await act("media/delete", { asset_id: a.id }, "Deleted.")) SECTION.media(b); }, "small danger")]], r.assets || []),
      h("div", { class: "row", style: "margin-top:10px" }, up, btn("Upload files", () => up.click(), "primary"))));
  },
  async tags(b) {
    const attrs = (await api("attributes/list")).attributes || [];
    b.replaceChildren(await tagsView(), card("Details (attributes)", h("p", { class: "mute small" }, "Details you keep on each contact, like City or Birthday. A shared one has one value for everyone."),
      table([["Detail", a => h("b", null, a.key)], ["Kind", a => a.type], ["Filled for", a => a.global ? "Shared: " + (a.value ?? "") : (a.filled || 0) + " people"],
             ["", a => h("div", { class: "row" }, a.global ? btn("Set value", async () => { const v = await form(a.key, [{ key: "value", label: "Value for everyone", value: a.value ?? "" }]); if (v && await act("attributes/set_global", { key: a.key, value: v.value }, "Saved.")) SECTION.tags(b); }, "small") : null,
               btn("Delete", async () => { if (await confirmIt("Delete " + a.key + "?", "It comes off every contact.", "Delete", "danger") && await act("attributes/delete", { key: a.key }, "Deleted.")) SECTION.tags(b); }, "small danger"))]], attrs),
      h("div", { class: "row", style: "margin-top:10px" }, btn("New detail", async () => {
        const v = await form("New detail", [{ key: "key", label: "Name", required: true, hint: "Letters, numbers and _" }, { key: "type", label: "Kind", type: "select", options: [["string", "Words"], ["number", "Number"], ["date", "Date"], ["boolean", "Yes / no"], ["select", "One of a list"]] },
          { key: "options", label: "The list (for one of a list), separated by commas", type: "tags" }, { key: "global", label: "One shared value for everyone", type: "check" }]);
        if (v && await act("attributes/define", { ...v, options: v.type === "select" ? v.options : null }, "Added.")) SECTION.tags(b);
      }, "primary"))));
  },
  async compliance(b) {
    const s = (await api("consent/get")).settings || {};
    const fields = [{ key: "opt_out_keywords", label: "Words that unsubscribe someone", type: "tags", value: s.opt_out_keywords }, { key: "opt_out_reply", label: "Reply when they unsubscribe", type: "textarea", value: s.opt_out_reply },
      { key: "opt_in_keywords", label: "Words that subscribe them again", type: "tags", value: s.opt_in_keywords }, { key: "opt_in_reply", label: "Reply when they subscribe", type: "textarea", value: s.opt_in_reply },
      { key: "confirm", label: "Send those replies", type: "check", value: s.confirm }];
    const box = h("div", null, fields.map(field));
    b.replaceChildren(card("Opt-in and opt-out", h("p", { class: "mute small" }, "People who unsubscribe are never sent campaigns. Meta requires this."), box,
      h("div", { class: "row end" }, btn("Save", () => act("consent/save", { settings: readFields(box, fields) }, "Saved."), "primary"))));
  },
  async profile(b) {
    const r = await api("profile/get"), p = r.profile || {};
    const fields = [{ key: "about", label: "About (up to 139 characters)", value: p.about }, { key: "description", label: "Description", type: "textarea", value: p.description },
      { key: "address", label: "Address", value: p.address }, { key: "email", label: "Email", value: p.email }, { key: "site1", label: "Website", value: (p.websites || [])[0] || "" },
      { key: "site2", label: "Second website", value: (p.websites || [])[1] || "" },
      { key: "vertical", label: "Business type", type: "select", value: p.vertical || "", options: [["", "—"], ["PROF_SERVICES", "Professional services"], ["RETAIL", "Shopping and retail"], ["AUTO", "Automotive"], ["EDU", "Education"], ["HEALTH", "Medical and health"], ["FINANCE", "Finance and banking"], ["TRAVEL", "Travel and transport"], ["HOTEL", "Hotel and lodging"], ["RESTAURANT", "Restaurant"], ["EVENT_PLAN", "Event planning"], ["GROCERY", "Food and grocery"], ["APPAREL", "Clothing"], ["BEAUTY", "Beauty, spa and salon"], ["ENTERTAIN", "Entertainment"], ["GOVT", "Public service"], ["NONPROFIT", "Non-profit"], ["OTHER", "Other"]] }];
    const box = h("div", null, fields.map(field));
    b.replaceChildren(card("Business profile", h("p", { class: "mute small" }, "What customers see when they tap your name on " + (r.number || "your number") + "."), box,
      h("div", { class: "row end" }, btn("Save", () => { const v = readFields(box, fields); act("profile/save", { profile: { about: v.about, description: v.description, address: v.address, email: v.email, websites: [v.site1, v.site2].filter(Boolean), vertical: v.vertical || null } }, "Saved."); }, "primary"))));
  },
  async plan(b) {
    const p = await api("usage/plan"), rates = await api("usage/rates").catch(() => null);
    b.replaceChildren(card("Your plan: " + (p.label || p.plan), table([["What", l => l.key.replace(/_/g, " ")], ["Used", l => l.used], ["Allowed", l => l.limit == null ? "Unlimited" : l.limit]], p.limits || []),
        h("div", { class: "row", style: "margin-top:10px" }, btn("Ask for a bigger plan", async () => { const v = await form("Ask for a bigger plan", [{ key: "want", label: "Which plan", type: "select", options: [["standard", "Standard"], ["pro", "Pro"], ["premium", "Premium"], ["enterprise", "Enterprise"]] }], "Ask");
          if (v) act("plan/request", { want: v.want, note: "Asked from Prism on the web" }, "Asked. We will be in touch."); }, "primary"))),
      rates ? card("What each message costs you (for estimates)", (() => { const f = Object.entries(rates.rates || {}).map(([k, v]) => ({ key: k, label: k.toLowerCase() + " (₹ per message)", value: v, type: "number", step: "0.0001" }));
        const box = h("div", null, f.map(field)); return h("div", null, box, h("p", { class: "small mute" }, "Plus " + Math.round((rates.gst || 0) * 100) + "% GST."),
          h("div", { class: "row end" }, btn("Save", () => act("usage/rates_save", { rates: readFields(box, f) }, "Saved."), "primary"))); })()) : null);
  },
  async acquire(b) {
    const n = (await api("numbers/list")).numbers || [], num = ((n[0] || {}).display || "").replace(/\D/g, "");
    const text = h("input", { value: "Hello, I would like to know more." }), link = h("input", { readonly: true });
    const upd = () => link.value = "https://wa.me/" + num + "?text=" + encodeURIComponent(text.value);
    text.oninput = upd; upd();
    b.replaceChildren(card("A link that opens a chat with you", h("p", { class: "mute small" }, "Put it on your website, emails or visiting card. The words are filled in for the customer."),
      h("label", { class: "f" }, h("span", null, "First message"), text), h("label", { class: "f" }, h("span", null, "Your link"), link),
      h("div", { class: "row" }, btn("Copy link", () => navigator.clipboard.writeText(link.value).then(() => toast("Copied.")), "primary"), btn("Open", () => openOutside(link.value)))));
  },
  async bluetick(b) {
    const n = await api("numbers/limits");
    b.replaceChildren(card("Blue tick", h("p", null, "Meta gives the blue tick to well-known businesses. It looks at press coverage and how people search for you; there is no fee."),
      table([["Number", x => x.display], ["Display name", x => x.verified_name || ""], ["Name approval", x => status(x.name_status)]], n.numbers || []),
      h("p", { class: "small mute" }, "Ask for it in Meta Business Manager → WhatsApp Manager → your number → Official business account."),
      btn("Open Meta Business Manager", () => openOutside("https://business.facebook.com/wa/manage/phone-numbers/"))));
  },
  async stores(b) {
    const list = (await api("integrations/list")).integrations || [];
    b.replaceChildren(card("Online stores", h("p", { class: "mute small" }, "Connect Shopify or WooCommerce: order updates and abandoned-cart reminders go out on WhatsApp."),
      table([["Store", x => h("b", null, x.name || x.kind)], ["Kind", x => x.kind], ["Status", x => x.enabled ? pill("On", "good") : pill("Off")],
             ["", x => h("div", { class: "row" }, btn(x.enabled ? "Switch off" : "Switch on", async () => { if (await act("integrations/update", { integration_id: x.id, changes: { enabled: !x.enabled } }, "Saved.")) SECTION.stores(b); }, "small"),
               btn("Remove", async () => { if (await confirmIt("Remove " + (x.name || x.kind) + "?", "Messages from it stop.", "Remove", "danger") && await act("integrations/delete", { integration_id: x.id }, "Removed.")) SECTION.stores(b); }, "small danger"))]], list),
      h("div", { class: "row", style: "margin-top:10px" }, btn("Connect a store", async () => {
        const v = await form("Connect a store", [{ key: "kind", label: "Store", type: "select", options: [["shopify", "Shopify"], ["woocommerce", "WooCommerce"]] }, { key: "name", label: "Name", required: true }, { key: "shop_url", label: "Store address", required: true }]);
        if (!v) return; const r = await act("integrations/create", v, "Connected.");
        if (r) { if (r.webhook_url) info("One more step", h("p", null, "In your store's settings, send webhooks to:"), h("code", null, r.webhook_url)); SECTION.stores(b); }
      }, "primary"))));
  },
  async developers(b) {
    const [k, w, ac] = await Promise.all([api("api_keys/list"), api("webhooks/list"), api("api_campaigns/list").catch(() => ({ campaigns: [] }))]);
    b.replaceChildren(card("API keys", h("p", { class: "mute small" }, "Let your own software send messages. Base address: ", h("code", null, k.base_url || "")),
        ...((k.keys || []).length ? k.keys.map(x => h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, x.name || ""), x.revoked_at ? pill("Revoked") : pill("Active", "good")), h("div", { class: "small mute" }, (x.prefix || "") + "…  ·  " + (x.last_used_at ? "last used " + when(x.last_used_at) : "never used")), h("div", { class: "small" }, (x.scopes || []).map(scopeWords).join(", ")),
          x.revoked_at ? null : h("div", { class: "row end" }, btn("Revoke", async () => { if (await confirmIt("Revoke key", `Revoke “${x.name}”? Anything using it stops working at once. This can't be undone.`, "Revoke", "danger") && await act("api_keys/revoke", { key_id: x.id }, "Revoked.")) SECTION.developers(b); }, "ghost small danger")))) : [h("p", { class: "mute" }, "No keys yet.")]),
        h("div", { class: "row", style: "margin-top:10px" }, btn("New API key", async () => {
          const v = await form("New API key", [{ key: "name", label: "Name", required: true, placeholder: "What it is for, e.g. Website contact form" }, ...(k.scopes || []).map(s => ({ key: "s:" + s, label: scopeWords(s), type: "check" })), { key: "rate", label: "Limit (calls a minute)", type: "number", min: 1, max: 6000, value: 60, hint: "Calls beyond this in a minute are refused." }], "Create key",
            x => (k.scopes || []).some(s => x["s:" + s]) ? x : "Choose at least one thing it may do.", "Choose what this key may do. You can't change it later — make a new key instead.");
          if (!v) return;
          const r = await act("api_keys/create", { name: v.name, scopes: (k.scopes || []).filter(s => v["s:" + s]), rate_limit_per_minute: Math.min(6000, Math.max(1, v.rate || 60)) }), made = r && (r.key && typeof r.key === "object" ? r.key : r), secret = made && (made.secret || made.key || made.token || "");
          if (r) { await info("The API key", note("Copy it now. This is the only time it is shown.", "bad"), h("code", { style: "word-break:break-all" }, secret), btn("Copy", () => navigator.clipboard.writeText(secret).then(() => toast("Copied.")), "small"), h("p", { class: "small mute" }, "Send it with each request as the header  Authorization: Bearer <key>.  Keep it out of web pages and shared files.")); SECTION.developers(b); }
        }, "primary"))),
      card("Webhooks", h("p", { class: "mute small" }, "Prism tells your server when something happens."),
        table([["Address", x => h("b", null, x.url)], ["Tells it about", x => (x.events || []).join(", ")], ["Status", x => x.enabled === false ? pill("Off") : pill("On", "good")],
               ["", x => h("div", { class: "row" }, btn("Test", () => act("webhooks/test", { endpoint_id: x.id }, "Test sent."), "small"),
                 btn("Deliveries", async () => { const d = (await api("webhooks/deliveries", { endpoint_id: x.id })).deliveries || []; info("Deliveries", table([["Event", y => y.event], ["Result", y => y.status_code || y.status], ["When", y => when(y.created_at)], ["", y => btn("Again", () => act("webhooks/replay", { delivery_id: y.id }, "Sent again."), "small")]], d)); }, "small"),
                 btn("New secret", async () => { const r = await act("webhooks/rotate_secret", { endpoint_id: x.id }); if (r) info("New signing secret", note("Copy it now.", "bad"), h("code", null, r.secret || "")); }, "small"),
                 btn("Delete", async () => { if (await act("webhooks/delete", { endpoint_id: x.id }, "Deleted.")) SECTION.developers(b); }, "small danger"))]], w.endpoints || []),
        h("div", { class: "row", style: "margin-top:10px" }, btn("New webhook", async () => {
          const v = await form("New webhook", [{ key: "url", label: "Your server's address (https)", required: true }, { key: "description", label: "What it is for" },
            ...Object.entries(w.events || {}).map(([e, l]) => ({ key: "e:" + e, label: l, type: "check", value: true }))], "Add");
          if (!v) return;
          const r = await act("webhooks/create", { url: v.url, description: v.description, events: Object.keys(w.events || {}).filter(e => v["e:" + e]) });
          if (r) { if (r.secret) await info("Signing secret", note("Copy it now. It is shown only once.", "bad"), h("code", null, r.secret)); SECTION.developers(b); }
        }, "primary"))),
      card("Campaigns your software starts", table([["Name", x => x.name], ["Template", x => x.template_name], ["Live", x => h("input", { type: "checkbox", checked: x.live, onchange: e => act("api_campaigns/set_live", { campaign_id: x.id, live: e.target.checked }, "Saved.") })],
        ["", x => btn("Delete", async () => { if (await act("api_campaigns/delete", { campaign_id: x.id }, "Deleted.")) SECTION.developers(b); }, "small danger")]], ac.campaigns || [])));
  },
  async capi(b) {
    const c = (await api("capi/get")).config || (await api("capi/get"));
    const fields = [{ key: "dataset_id", label: "Meta dataset (pixel) ID", value: c.dataset_id || "" }, { key: "access_token", label: "Access token" + (c.token_set ? " (saved — leave empty to keep)" : ""), type: "password" },
      { key: "enabled", label: "Tell Meta about leads and sales from ads", type: "check", value: c.enabled }];
    const box = h("div", null, fields.map(field));
    b.replaceChildren(card("Meta conversions", h("p", { class: "mute small" }, "When a chat that came from an ad turns into a lead or a sale, Prism tells Meta so your ads learn."), box,
      h("div", { class: "row end" }, btn("Test", () => act("capi/test", {}, "Meta got the test.")), btn("Save", () => { const v = readFields(box, fields); if (!v.access_token) delete v.access_token; act("capi/save", v, "Saved."); }, "primary"))));
  },
  async audit(b) {
    const r = await api("audit/list", { limit: 200 });
    b.replaceChildren(card("Audit log", h("div", { class: "row end" }, btn("Download", async () => { const x = await act("audit/export", {}); if (x) download("audit.csv", x.csv || ""); }, "small")),
      table([["When", e => when(e.at)], ["Who", e => e.actor || ""], ["What", e => e.summary || e.action], ["From", e => e.source || ""]], r.entries || [])));
  },
  async sso(b) {
    const c = (await api("sso/config")).config || {};
    const fields = [{ key: "enabled", label: "Let my team sign in with our company account", type: "check", value: c.enabled }, { key: "issuer", label: "Issuer", value: c.issuer || "" },
      { key: "client_id", label: "Client ID", value: c.client_id || "" }, { key: "client_secret", label: "Client secret" + (c.client_secret_set ? " (saved — leave empty to keep)" : ""), type: "password" },
      { key: "allowed_domains", label: "Email domains allowed", type: "tags", value: c.allowed_domains }, { key: "default_role", label: "New people start as", type: "select", value: c.default_role, options: [["agent", "Agent"], ["manager", "Manager"]] },
      { key: "require_sso", label: "Only allow the company sign-in", type: "check", value: c.require_sso }];
    const box = h("div", null, fields.map(field));
    b.replaceChildren(card("Single sign-on", box, h("div", { class: "row end" }, btn("Test", () => act("sso/test", {}, "It works.")),
      btn("Save", () => { const v = readFields(box, fields); if (!v.client_secret) delete v.client_secret; act("sso/save", v, "Saved."); }, "primary"))));
  },
  async partner(b) {
    const r = await api("partner/branding/get"), br = r.branding || {};
    const fields = [{ key: "name", label: "Your brand name", value: br.name || "" }, { key: "colour", label: "Colour", value: br.colour || "", placeholder: "#C8161D" },
      { key: "support_email", label: "Support email", value: br.support_email || "" }, { key: "support_url", label: "Support page", value: br.support_url || "" },
      { key: "hide_vendor", label: "Hide Prism's name from your customers", type: "check", value: br.hide_vendor }];
    const box = h("div", null, fields.map(field));
    let customers = []; try { customers = (await api("partner/customers")).customers || []; } catch (e) { /* only resellers have customers */ }
    b.replaceChildren(card("Branding", box, h("div", { class: "row end" }, btn("Save", () => act("partner/branding/save", { branding: readFields(box, fields) }, "Saved."), "primary"))),
      card("Your customers (for resellers)", table([["Customer", x => x.name || x.workspace], ["Plan", x => x.plan || ""], ["Since", x => when(x.linked_at || x.created_at)],
        ["", x => btn("Unlink", async () => { if (await act("partner/unlink", { customer_id: x.id }, "Unlinked.")) SECTION.partner(b); }, "small danger")]], customers),
        h("div", { class: "row", style: "margin-top:10px" }, btn("Invite a customer", async () => { const v = await form("Invite a customer", [{ key: "email", label: "Their email", required: true }]); if (v) act("partner/invite", v, "Invited."); }),
          btn("Use an invite code", async () => { const v = await form("Use an invite code", [{ key: "code", label: "Code", required: true }]); if (v) act("partner/redeem", v, "Done."); }))));
  },
};
