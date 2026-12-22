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
const triggerWords = t => t ? (TRIGGERS.find(x => x[0] === t.type) || [, t.type])[1] + (t.keywords ? ": " + t.keywords.join(", ") : "") : "";

async function flowsView(body, args) {
  if (args.flow_id) return flowEditor(body, args.flow_id);
  const flows = (await api("flows/list")).flows || [];
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A flow answers customers by itself: greet them, ask questions, save the answers, hand over to your team."),
    btn("Ready-made", async () => {
      const lib = (await api("flows/library")).library || [];
      await modal("Ready-made flows", h("div", null, lib.map(x => h("div", { class: "card" }, h("b", null, x.title), h("p", { class: "small mute" }, x.description),
        btn("Use this", async () => { const r = await act("flows/from_library", { key: x.key }, "Added."); if (r) { const d = document.querySelector("dialog"); d.close(); d.remove(); go("automations", { sub: "flows", flow_id: r.flow_id }); } }, "small")))), [["Close", null]]);
    }),
    btn("Write with AI", async () => {
      const v = await form("Write a flow with AI", [{ key: "description", label: "What should it do?", type: "textarea", required: true, placeholder: "e.g. Greet new customers, ask if they want a quote or a site visit, take their city, then hand over" },
        { key: "business", label: "Your business, in a line" }, { key: "language", label: "Language", type: "select", options: [["en", "English"], ["hi", "Hindi"], ["gu", "Gujarati"]] }], "Write");
      if (!v) return;
      const r = await act("flows/generate", v);
      if (r && (r.flow || r.graph)) {
        const f = r.flow || r;
        const made = await act("flows/create", { name: f.name || "New flow", trigger: f.trigger || { type: "keyword", match: "contains", keywords: ["hello"] }, graph: f.graph }, "Written. Check it, then publish.");
        if (made) flowsView(body, { flow_id: made.flow_id });
      }
    }),
    btn("New flow", async () => {
      const r = await act("flows/create", { name: "New flow", trigger: { type: "keyword", match: "contains", keywords: ["hello"] }, graph: { entry: "welcome", order: ["welcome"], nodes: { welcome: { type: "send_text", text: "" } } } });
      if (r) flowsView(body, { flow_id: r.flow_id });
    }, "primary")),
    table([["Name", f => h("b", null, f.name)], ["Starts when", f => triggerWords(f.trigger)], ["Status", f => f.enabled ? pill("On", "good") : pill("Off")],
           ["Runs", f => (f.total_runs || 0) + (f.live ? " · " + f.live + " now" : "")], ["Published", f => f.published_at ? when(f.published_at) : "Not yet"],
           ["", f => h("div", { class: "row" }, btn(f.enabled ? "Switch off" : "Switch on", async () => { if (await act("flows/set_enabled", { flow_id: f.id, enabled: !f.enabled }, f.enabled ? "The flow is off." : "The flow is on.")) flowsView(body, {}); }, "small"),
             btn("Delete", async () => { if (await confirmIt("Delete " + f.name + "?", "People in it now stop where they are.", "Delete", "danger") && await act("flows/delete", { flow_id: f.id }, "Deleted.")) flowsView(body, {}); }, "small danger"))]],
      flows, f => flowsView(body, { flow_id: f.id })));
}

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
  function drawSteps() {
    steps.replaceChildren(...order().map((key, i) => {
      const n = graph.nodes[key], set = (k, v) => { if (v === "" || v == null) delete n[k]; else n[k] = v; };
      const lines = (n.options || n.rows || []).map(o => (o.title || o.id) + (o.next ? " -> " + o.next : "")).join("\n");
      const kids = [h("div", { class: "row" }, h("b", null, (key === graph.entry ? "▶ " : "") + key), pill(stepName(n.type)), h("span", { class: "grow" }),
        key !== graph.entry ? btn("Make first", () => { graph.entry = key; drawSteps(); }, "small link") : null,
        i ? btn("↑", () => { const o = order(); [o[i - 1], o[i]] = [o[i], o[i - 1]]; graph.order = o; drawSteps(); }, "small") : null,
        btn("Delete", () => { delete graph.nodes[key]; graph.order = order(); drawSteps(); }, "small danger"))];
      if ("text" in n || ["send_text", "buttons", "list", "ask", "handoff", "media", "send_form", "send_products"].includes(n.type))
        kids.push(h("label", { class: "f" }, h("span", null, "Message"), h("textarea", { rows: 2, oninput: e => set("text", e.target.value) }, n.text || "")));
      if (n.type === "buttons" || n.type === "list")
        kids.push(h("label", { class: "f" }, h("span", null, (n.type === "buttons" ? "Buttons (up to 3)" : "Choices (up to 10)") + ", one per line — write  Choice -> step  to go somewhere"),
          h("textarea", { rows: 3, oninput: e => { const opts = e.target.value.split("\n").map(s => s.trim()).filter(Boolean).map((s, j) => { const [t, nx] = s.split("->").map(x => x.trim()); return { id: (t || "opt").toLowerCase().replace(/\W+/g, "_").slice(0, 40) || "opt" + j, title: t, ...(nx ? { next: nx } : {}) }; }); if (n.type === "list") n.rows = opts; else n.options = opts; } }, lines)));
      if (n.type === "ask") kids.push(h("label", { class: "f" }, h("span", null, "Keep the answer as (e.g. attr:City)"), h("input", { value: n.save_as || "", oninput: e => set("save_as", e.target.value) })));
      if (n.type === "add_tag" || n.type === "remove_tag") kids.push(h("label", { class: "f" }, h("span", null, "Tag"), h("input", { value: n.tag || "", oninput: e => set("tag", e.target.value) })));
      if (n.type === "delay") kids.push(h("label", { class: "f" }, h("span", null, "Wait (minutes)"), h("input", { type: "number", value: n.minutes || n.delay_minutes || 5, oninput: e => set("minutes", Number(e.target.value)) })));
      if (n.type === "handoff") kids.push(h("label", { class: "f" }, h("span", null, "Why (your team sees this)"), h("input", { value: n.reason || "", oninput: e => set("reason", e.target.value) })));
      if (!["buttons", "list", "end", "condition"].includes(n.type)) kids.push(h("label", { class: "f" }, h("span", null, "Then go to"), nextSel(n.next || "", v => set("next", v))));
      const raw = pre(n);
      kids.push(h("details", null, h("summary", { class: "small mute" }, "Every setting of this step"), raw,
        btn("Use these settings", () => { try { graph.nodes[key] = JSON.parse(raw.value); drawSteps(); } catch (e) { toast("That is not valid: " + e.message, true); } }, "small")));
      return h("div", { class: "flow-node" }, ...kids);
    }));
  }
  drawSteps();
  const trigBox = h("div");
  const drawTrigger = () => trigBox.replaceChildren(h("div", { class: "row" }, h("b", null, "Starts when: "), triggerWords(trigger), btn("Change", async () => {
    const v = await form("What starts this flow", [{ key: "type", label: "When", type: "select", value: trigger.type, options: TRIGGERS },
      { key: "keywords", label: "Keywords (for a keyword), separated by commas", type: "tags", value: trigger.keywords || [] },
      { key: "match", label: "Match", type: "select", value: trigger.match || "contains", options: [["contains", "The message contains a keyword"], ["exact", "The message is exactly a keyword"]] },
      { key: "pattern", label: "Pattern (for a pattern)", value: trigger.pattern || "" }]);
    if (v) { trigger = { type: v.type }; if (v.type === "keyword") Object.assign(trigger, { keywords: v.keywords, match: v.match }); if (v.type === "regex") trigger.pattern = v.pattern; drawTrigger(); }
  }, "small")));
  drawTrigger();
  const save = async quiet => {
    graph.order = order();
    const res = await act("flows/update", { flow_id: id, name: name.value.trim() || f.name, trigger, graph }, quiet ? null : "Saved.");
    if (res) issues.replaceChildren(...(res.issues || []).map(i => note(i.message || String(i), i.severity === "error" ? "bad" : "")));
    return res;
  };
  body.replaceChildren(h("div", { class: "bar" }, btn("← All flows", () => go("automations", { sub: "flows" }), "small"), name, f.enabled ? pill("On", "good") : pill("Off"), h("span", { class: "grow" }),
      btn("Test", async () => {
        graph.order = order();
        const inputs = [], chat = h("div", { class: "msgs", style: "min-height:220px;border-radius:10px" }), say = h("input", { placeholder: "What the customer sends" });
        const run = async () => {
          try {
            const r = await api("flows/test", { graph, trigger, inputs, name: "Asha Patel" });
            if (r.state === "invalid") return chat.replaceChildren(...(r.issues || []).map(i => note(i.message, "bad")));
            chat.replaceChildren(...(r.transcript || []).map(m => h("div", { class: "bubble " + (m.from === "customer" ? "in" : "out") },
              m.text || (m.kind ? "[" + m.kind + "]" : ""), m.options ? h("div", { class: "small mute" }, m.options.map(o => o.title).join(" · ")) : null)));
            chat.scrollTop = chat.scrollHeight;
          } catch (e) { chat.replaceChildren(note(e.message, "bad")); }
        };
        const send = () => { if (say.value.trim()) { inputs.push(say.value.trim()); say.value = ""; run(); } };
        say.onkeydown = e => e.key === "Enter" && send();
        inputs.push((trigger.keywords || ["hello"])[0]); run();
        await modal("Try the flow (nothing is sent)", h("div", null, chat, h("div", { class: "row", style: "margin-top:8px" }, say, btn("Send", send, "primary"))), [["Close", null]]);
      }),
      btn("Versions", async () => {
        const vr = await api("flows/versions", { flow_id: id }), v = vr.versions || [];
        await modal("Published versions", table([["Version", x => x.version], ["When", x => when(x.published_at)], ["", x => btn("Go back to this", async () => { if (await act("flows/rollback", { flow_id: id, version: x.version }, "Restored.")) { document.querySelector("dialog").remove(); flowEditor(body, id); } }, "small")]], v), [["Close", null]]);
      }),
      btn("Results", async () => {
        const a = await act("flows/analytics", { flow_id: id, since: new Date(Date.now() - 30 * 864e5).toISOString(), until: new Date().toISOString() });
        if (!a) return;
        const st = a.steps || a.nodes || [];
        info("Last 30 days", h("div", { class: "stats" }, ["started", "finished", "handed_over", "dropped"].filter(k => a[k] != null).map(k => h("div", { class: "stat" }, h("b", null, a[k]), h("span", null, k.replace("_", " "))))),
          Array.isArray(st) && st.length ? table([["Step", x => x.node || x.id], ["Reached", x => x.reached ?? x.count ?? ""], ["Left here", x => x.dropped ?? ""]], st) : pre(a));
      }),
      btn("Save", () => save(), ""), btn("Publish", async () => {
        if (!await save(true)) return;
        try { await api("flows/publish", { flow_id: id }); toast("Published. New chats use this version."); flowEditor(body, id); }
        catch (e) { toast(e.message, true); issues.replaceChildren(...((e.detail || {}).issues || [{ message: e.message, severity: "error" }]).map(i => note(i.message, "bad"))); }
      }, "primary"),
      btn(f.enabled ? "Switch off" : "Switch on", async () => { if (await act("flows/set_enabled", { flow_id: id, enabled: !f.enabled })) flowEditor(body, id); })),
    issues, h("div", { class: "card" }, trigBox), steps,
    h("div", { class: "row" }, h("select", { id: "addType" }, STEP_TYPES.map(([v, l]) => h("option", { value: v }, l))), btn("Add step", () => {
      const type = body.querySelector("#addType").value; let k = type, i = 2;
      while (graph.nodes[k]) k = type + "_" + i++;
      graph.nodes[k] = { type, ...(type === "send_text" ? { text: "" } : {}) };
      const o = order(); const last = o[o.length - 1];
      if (last && graph.nodes[last] && !graph.nodes[last].next && !["buttons", "list", "end"].includes(graph.nodes[last].type)) graph.nodes[last].next = k;
      graph.order = [...o, k]; if (!graph.entry) graph.entry = k; drawSteps();
    })));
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
  const know = h("div", null, loading()), test = h("div", { class: "msgs", style: "min-height:160px;border-radius:10px" }), said = [];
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
      btn("Save", () => save()), btn("Publish", async () => { if (await save(true) && await act("ai/agents/publish", { agent_id: id }, "Published. Customers get this version.")) agentEditor(body, id); }, "primary"),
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

async function autosView(body, args) {
  const list = (await api("autos/list")).autos || [];
  const startNew = async key => { const p = AUTO_PRESETS.find(x => x[0] === key); autoEditor(body, { id: null, kind: p[1], name: p[2], enabled: false, config: JSON.parse(JSON.stringify(p[4])) }); };
  if (args.auto) return autoEditor(body, args.auto);
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Messages that go by themselves: on a birthday or a due date, or a series after someone gets a tag."),
    h("select", { onchange: e => e.target.value && startNew(e.target.value) }, h("option", { value: "" }, "New automatic message…"), AUTO_PRESETS.map(p => h("option", { value: p[0] }, p[2] + " — " + p[3])))),
    table([["Name", x => h("b", null, x.name)], ["Kind", x => x.kind === "date" ? "On a date" : "Drip"], ["Status", x => x.enabled ? pill("On", "good") : pill("Off")],
           ["", x => h("div", { class: "row" }, btn(x.enabled ? "Switch off" : "Switch on", async () => { if (await act("autos/set_enabled", { auto_id: x.id, enabled: !x.enabled })) autosView(body, {}); }, "small"),
             btn("Delete", async () => { if (await confirmIt("Delete " + x.name + "?", "Messages already sent stay sent.", "Delete", "danger") && await act("autos/delete", { auto_id: x.id }, "Deleted.")) autosView(body, {}); }, "small danger"))]],
      list, async x => autoEditor(body, (await api("autos/get", { auto_id: x.id })).auto || x)));
}

async function autoEditor(body, auto) {
  const [templates, attrs] = await Promise.all([api("templates/list").then(r => (r.templates || []).filter(t => t.status === "APPROVED")), api("attributes/list").then(r => r.attributes || [])]);
  const cfg = auto.config || {};
  const tplSel = (cur, onpick) => h("select", { onchange: e => onpick(e.target.value ? { name: e.target.value, language: (templates.find(t => t.name === e.target.value) || {}).language || "en_US", body: [] } : {}) },
    h("option", { value: "" }, "Choose an approved template"), templates.map(t => h("option", { value: t.name, selected: cur && cur.name === t.name }, t.name)));
  const name = h("input", { value: auto.name });
  const box = h("div");
  if (auto.kind === "date") {
    const dates = attrs.filter(a => a.type === "date");
    box.append(h("label", { class: "f" }, h("span", null, "The date it goes by (a detail on each contact)"),
        h("select", { onchange: e => cfg.attribute = e.target.value }, dates.length ? dates.map(a => h("option", { value: a.key, selected: a.key === cfg.attribute }, a.key)) : h("option", { value: "" }, "No date detail yet — add one in Settings → Tags and attributes"))),
      h("label", { class: "f" }, h("span", null, "Days from that date (−1 = the day before)"), h("input", { type: "number", value: cfg.offset_days || 0, oninput: e => cfg.offset_days = Number(e.target.value) })),
      h("label", { class: "f" }, h("span", null, "At"), h("input", { type: "time", value: cfg.time || "10:00", oninput: e => cfg.time = e.target.value })),
      h("label", { class: "f" }, h("span", null, "How often"), h("select", { onchange: e => cfg.match = e.target.value }, [["yearly", "Every year"], ["once", "Once"]].map(([v, l]) => h("option", { value: v, selected: v === cfg.match }, l)))),
      h("label", { class: "f" }, h("span", null, "Message"), tplSel(cfg.template, t => cfg.template = t)));
    if (!cfg.attribute && dates[0]) cfg.attribute = dates[0].key;
    cfg.tz = cfg.tz || "Asia/Kolkata";
  } else {
    const trig = cfg.trigger || (cfg.trigger = { type: "manual" });
    box.append(h("label", { class: "f" }, h("span", null, "Who joins"), h("select", { onchange: e => { trig.type = e.target.value; } }, [["tag", "Anyone who gets a tag"], ["manual", "People I add"]].map(([v, l]) => h("option", { value: v, selected: v === trig.type }, l)))),
      h("label", { class: "f" }, h("span", null, "The tag (if by tag)"), h("input", { value: trig.tag || "", oninput: e => trig.tag = e.target.value.trim() })),
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: (cfg.stop || {}).on_reply !== false, onchange: e => (cfg.stop = cfg.stop || {}).on_reply = e.target.checked }), "Stop when they reply"));
    const stepsBox = h("div");
    const drawSteps = () => stepsBox.replaceChildren(...cfg.steps.map((s, i) => h("div", { class: "flow-node row" }, h("b", null, "Message " + (i + 1)),
      h("span", null, "after"), h("input", { type: "number", style: "width:80px", value: Math.round((s.delay_minutes || 0) / 1440 * 10) / 10, oninput: e => s.delay_minutes = Math.round(Number(e.target.value) * 1440) }), h("span", null, "days"),
      tplSel(s.template, t => s.template = t), btn("Remove", () => { cfg.steps.splice(i, 1); drawSteps(); }, "small danger"))),
      btn("Add a message", () => { cfg.steps.push({ delay_minutes: 1440, template: {} }); drawSteps(); }, "small"));
    drawSteps(); box.append(stepsBox);
  }
  const log = h("div");
  body.replaceChildren(h("div", { class: "bar" }, btn("← All automatic messages", () => go("automations", { sub: "auto" }), "small"), name, h("span", { class: "grow" }),
      auto.kind === "drip" && auto.id ? btn("Add people", async () => {
        const v = await form("Add people to " + auto.name, [{ key: "tags", label: "Everyone with these tags", type: "tags", required: true }], "Add");
        if (v) act("autos/enrol", { auto_id: auto.id, filter: { field: "tags", op: "has_any", value: v.tags } }, "Added.");
      }) : null,
      btn("Save", async () => {
        const v = { name: name.value.trim() || auto.name, config: cfg };
        const r = auto.id ? await act("autos/update", { auto_id: auto.id, ...v }, "Saved.") : await act("autos/create", { kind: auto.kind, ...v }, "Saved. Switch it on when ready.");
        if (r && !auto.id) { auto.id = r.auto_id || (r.auto || {}).id; autoEditor(body, { ...auto, ...v }); }
      }, "primary"),
      auto.id ? btn(auto.enabled ? "Switch off" : "Switch on", async () => { const r = await act("autos/set_enabled", { auto_id: auto.id, enabled: !auto.enabled }); if (r) { auto.enabled = !auto.enabled; autoEditor(body, auto); } }) : null),
    h("div", { class: "card" }, box), auto.id ? h("div", { class: "card" }, h("h3", null, "What it did"), log) : null);
  if (auto.id) api("autos/log", { auto_id: auto.id }).then(r => log.replaceChildren(table([["Who", x => x.contact_name || x.contact_id || ""], ["When", x => when(x.at || x.sent_at)], ["What", x => x.status || x.kind || ""]], r.log || r.entries || []))).catch(e => log.replaceChildren(note(e.message, "bad")));
}

// ── welcome, away, business hours (inbox settings) ──
const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];
async function autoRepliesView(body) {
  const st = (await api("inbox/settings/get")).settings || {};
  const hours = st.business_hours, w = st.welcome || {}, o = st.off_hours || {};
  const always = h("input", { type: "checkbox", checked: !hours });
  const rows = DAYS.map(([k, l]) => { const span = hours && hours.days && hours.days[k] && hours.days[k][0];
    return { k, on: h("input", { type: "checkbox", checked: !!span || (!hours && !["sun"].includes(k)) }), a: h("input", { type: "time", value: span ? span[0] : "10:00" }), b: h("input", { type: "time", value: span ? span[1] : "19:00" }), l }; });
  const block = (title, x, hint) => { const on = h("input", { type: "checkbox", checked: !!x.enabled }), text = h("textarea", { rows: 3 }, x.text || ""), every = h("input", { type: "number", value: x.once_per_hours || 12, style: "width:80px" });
    return { node: h("div", { class: "card" }, h("h3", null, title), h("p", { class: "small mute" }, hint), h("label", { class: "check" }, on, "Send it"), text, h("div", { class: "row small mute" }, "At most once every", every, "hours to the same person")),
             value: () => ({ ...x, enabled: on.checked, text: text.value.trim(), once_per_hours: Number(every.value) || 12 }) }; };
  const welcome = block("Welcome message", w, "Sent when someone writes to you for the first time."), away = block("Away message", o, "Sent when someone writes outside business hours or on a holiday.");
  const holidays = h("input", { value: (st.holidays || []).map(x => x.date || x).join(", "), placeholder: "e.g. 2026-10-20, 2026-11-08" });
  body.replaceChildren(h("div", { class: "card" }, h("h3", null, "Business hours"), h("label", { class: "check" }, always, "Always open"),
      h("div", null, rows.map(r => h("div", { class: "row", style: "margin:4px 0" }, h("label", { class: "check", style: "width:140px;margin:0" }, r.on, r.l), r.a, h("span", null, "to"), r.b))),
      h("label", { class: "f" }, h("span", null, "Holidays (closed all day), separated by commas"), holidays)),
    welcome.node, away.node,
    h("div", { class: "row end", style: "margin-top:12px" }, btn("Save", async () => {
      const days = {}; rows.forEach(r => { if (r.on.checked) days[r.k] = [[r.a.value, r.b.value]]; });
      const settings = { ...st, business_hours: always.checked ? null : { tz: "Asia/Kolkata", days }, welcome: welcome.value(), off_hours: away.value(),
                         holidays: holidays.value.split(",").map(s => s.trim()).filter(Boolean).map(date => ({ date })) };
      act("inbox/settings/save", { settings }, "Saved.");
    }, "primary")));
}

// ═════════════════════════════ Ads ═════════════════════════════
PAGES.ads = {
  title: "Ads", feature: "ads_manager",
  render(root, args) { subTabs(root, args, [["ads", "Ads"], ["audiences", "Audiences"], ["suggestions", "Suggestions"]], (sub, body) => ({ ads: adsView, audiences: audiencesView, suggestions: suggestionsView })[sub](body)); },
};
async function adsConnect(body) {
  const r = await act("ads/connect_start", {});
  if (!r) return;
  openOutside(r.url);
  body.replaceChildren(note("Facebook opened in a new tab. Say yes there; this page notices by itself."), btn("I have said yes", () => go("ads")));
  const t = setInterval(async () => { try { const s = await api("ads/connect_status", { state: r.state }); if (s.connected || s.done || s.status === "connected") { clearInterval(t); toast("Facebook connected."); go("ads"); } } catch (e) { clearInterval(t); } }, 3000);
}
async function adsView(body) {
  const accounts = (await api("ads/accounts")).accounts || [];
  if (!accounts.length) return body.replaceChildren(empty("Connect your Facebook ad account to make ads that open a WhatsApp chat with you.", btn("Connect Facebook", () => adsConnect(body), "primary")));
  const ads = (await api("ads/list")).ads || [];
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, accounts.length + " ad account(s) connected."), btn("Connect another", () => adsConnect(body)), btn("New ad", () => newAd(accounts, () => adsView(body)), "primary")),
    table([["Ad", a => h("b", null, a.name)], ["Kind", a => ({ ctwa: "WhatsApp chats", website: "Website visits", leadform: "Facebook leads" })[a.kind] || a.kind], ["Status", a => status(a.status)],
           ["Budget", a => a.daily_budget ? money(a.daily_budget) + " a day" : a.lifetime_budget ? money(a.lifetime_budget) + " in all" : ""],
           ["", a => h("div", { class: "row" }, String(a.status).toUpperCase() === "ACTIVE" ? btn("Pause", async () => { if (await act("ads/pause", { ad_id: a.id }, "Paused.")) adsView(body); }, "small") : btn("Start", async () => { if (await act("ads/activate", { ad_id: a.id }, "Started.")) adsView(body); }, "small"),
             btn("Results", async () => { const r = await act("ads/report", { ad_id: a.id }); if (r) info("Results: " + a.name, pre(r.report || r)); }, "small"),
             btn("Copy", async () => { if (await act("ads/copy", { ad_id: a.id }, "Copied.")) adsView(body); }, "small"))]], ads));
}
async function newAd(accounts, done) {
  const fields = [{ key: "kind", label: "What should people do?", type: "select", options: [["ctwa", "Start a chat on WhatsApp"], ["website", "Visit my website"], ["leadform", "Fill in a form on Facebook"]] },
    { key: "account_id", label: "Ad account", type: "select", options: accounts.map(a => [a.id, a.name || a.id]) }, { key: "name", label: "Name", required: true },
    { key: "message", label: "Ad text", type: "textarea", required: true }, { key: "headline", label: "Headline" }, { key: "daily", label: "Budget a day (₹)", type: "number", value: 300, required: true },
    { key: "countries", label: "Countries (codes)", value: "IN" }, { key: "age_min", label: "Youngest", type: "number", value: 18 }, { key: "age_max", label: "Oldest", type: "number", value: 65 },
    { key: "welcome_text", label: "First message in the chat (for WhatsApp)", value: "Hi! I saw your ad." }, { key: "link", label: "Web page (for a website ad)" },
    { key: "image", label: "Picture", type: "file", accept: "image/*" }];
  await form("New ad", fields, "Make the ad (it starts paused)", async v => {
    const data = { kind: v.kind, account_id: v.account_id, name: v.name, message: v.message, headline: v.headline, daily_budget: Math.round(v.daily * 100),
      targeting: { geo_locations: { countries: v.countries.split(",").map(s => s.trim().toUpperCase()).filter(Boolean) }, age_min: v.age_min, age_max: v.age_max } };
    if (v.kind === "ctwa") Object.assign(data, { welcome_text: v.welcome_text, ice_breakers: [] });
    if (v.kind === "website") Object.assign(data, { link: v.link, cta: "LEARN_MORE" });
    if (v.kind === "leadform") data.form = { questions: [{ type: "FULL_NAME" }, { type: "PHONE" }], privacy_url: v.link, thank_you_url: v.link };
    if (v.image) { const up = await api("media/upload", { filename: v.image.name, mime: v.image.type, data: await fileB64(v.image), _timeout: 120 }); const img = await api("ads/upload_image", { account_id: v.account_id, asset_id: (up.asset || up).id }); data.image_hash = img.hash; }
    await api("ads/create", data); toast("Made. It starts paused: press Start when you are ready."); done(); return true;
  });
}
async function audiencesView(body) {
  const list = (await api("audiences/list")).audiences || [];
  const segs = (await api("segments/list")).segments || [];
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Show ads to your own contacts, or to people like them."),
    btn("From a saved group", async () => { const v = await form("Make an audience", [{ key: "segment_id", label: "Saved group", type: "select", options: segs.map(s => [s.id, s.name]) }]); if (v && await act("audiences/from_segment", v, "Made.")) audiencesView(body); }, "primary")),
    table([["Audience", a => h("b", null, a.name)], ["Size", a => a.size || a.approximate_count || ""], ["", a => h("div", { class: "row" },
      btn("People like them", async () => { if (await act("audiences/lookalike", { audience_id: a.id }, "Made.")) audiencesView(body); }, "small"),
      btn("Delete", async () => { if (await act("audiences/delete", { audience_id: a.id }, "Deleted.")) audiencesView(body); }, "small danger"))]], list));
}
async function suggestionsView(body) {
  const list = (await api("ads/suggestions")).suggestions || [];
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "grow" }), btn("Look for ideas", async () => { if (await act("ads/suggest", {}, "Looking. Ideas appear here.")) suggestionsView(body); }, "primary")),
    list.length ? list.map(s => h("div", { class: "card" }, h("b", null, s.title || s.kind), h("p", null, s.text || s.reason || ""),
      h("div", { class: "row" }, btn("Do it", async () => { if (await act("ads/decide", { suggestion_id: s.id, decision: "accept" }, "Done.")) suggestionsView(body); }, "small primary"),
        btn("No", async () => { if (await act("ads/decide", { suggestion_id: s.id, decision: "reject" })) suggestionsView(body); }, "small")))) : empty("No ideas yet."));
}

// ═════════════════════════════ Shop ═════════════════════════════
PAGES.shop = {
  title: "Shop", feature: "commerce",
  render(root, args) { subTabs(root, args, [["products", "Products"], ["orders", "Orders"], ["payments", "Payments"], ["settings", "Settings"]], (sub, body) => ({ products: productsView, orders: ordersView, payments: paymentsView, settings: shopSettings })[sub](body)); },
};
async function pickContact(title) {
  const people = (await api("contacts/list", { filter: { all: [] }, limit: 500 })).contacts || [];
  const v = await form(title, [{ key: "id", label: "Who", type: "select", options: people.map(k => [k.id, (k.name || "—") + " · " + phone(k.phone)]) }], "Choose");
  return v && v.id;
}
async function productsView(body) {
  const list = (await api("catalog/list")).products || [];
  const edit = p => form(p ? "Edit product" : "New product", [{ key: "name", label: "Name", value: p && p.name, required: true }, { key: "price", label: "Price (₹)", value: p ? p.price_paise / 100 : "", required: true },
      { key: "sale_price", label: "Sale price (₹, optional)", value: p && p.sale_price_paise ? p.sale_price_paise / 100 : "" }, { key: "retailer_id", label: "Your item code", value: p && p.retailer_id },
      { key: "category", label: "Category", value: p && p.category }, { key: "description", label: "Description", type: "textarea", value: p && p.description },
      { key: "image_url", label: "Picture link", value: p && p.image_url }, { key: "url", label: "Web page", value: p && p.url }, { key: "available", label: "In stock", type: "check", value: p ? p.available : true }],
    "Save", async v => { if (!v.sale_price) delete v.sale_price; await api("catalog/save", p ? { ...v, id: p.id } : v); toast("Saved."); productsView(body); return true; });
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Products customers can see and order inside WhatsApp."),
      btn("Bring from Meta", async () => { const r = await act("catalog/pull", {}, "Brought from Meta."); if (r) productsView(body); }),
      btn("Send to Meta", () => act("catalog/push", {}, "Sent to Meta.")),
      btn("Import CSV", async () => { const v = await form("Import products", [{ key: "file", label: "CSV with name, price, retailer_id…", type: "file", accept: ".csv" }], "Import"); if (v && v.file) { const r = await act("catalog/import", { csv: await fileText(v.file) }); if (r) { toast("Imported."); productsView(body); } } }),
      btn("Send the catalogue", async () => { const id = await pickContact("Send your catalogue to"); if (id) act("catalog/send", { kind: "catalog", contact_id: id, body: "Here is our catalogue." }, "Sent."); }),
      btn("New product", () => edit(null), "primary")),
    table([["Product", p => h("div", null, h("b", null, p.name), h("div", { class: "small mute" }, p.retailer_id || ""))], ["Price", p => p.sale_price_paise ? h("span", null, h("s", { class: "faint" }, money(p.price_paise)), " ", money(p.sale_price_paise)) : money(p.price_paise)],
           ["Category", p => p.category || ""], ["Stock", p => p.available ? pill("In stock", "good") : pill("Out of stock", "bad")], ["At Meta", p => p.synced_at ? when(p.synced_at) : "Not sent yet"],
           ["", p => h("div", { class: "row" }, btn("Send", async () => { const id = await pickContact("Send " + p.name + " to"); if (id) act("catalog/send", { kind: "product", retailer_id: p.retailer_id, contact_id: id, body: "" }, "Sent."); }, "small"),
             btn("Delete", async () => { if (await confirmIt("Delete " + p.name + "?", "It comes off your WhatsApp shop.", "Delete", "danger") && await act("catalog/delete", { product_id: p.id }, "Deleted.")) productsView(body); }, "small danger"))]],
      list, edit));
}
async function ordersView(body) {
  const list = (await api("orders/list")).orders || [];
  const open = async o => {
    const STAT = [["draft", "Draft"], ["awaiting_payment", "Waiting for payment"], ["paid", "Paid"], ["packed", "Packed"], ["shipped", "Shipped"], ["delivered", "Delivered"], ["cancelled", "Cancelled"]];
    const msg = h("input", { placeholder: "Message to the customer (optional)" });
    await modal("Order " + o.reference_id, h("div", null, h("p", null, (o.contact_name || "") + " · " + phone(o.contact_phone)),
      table([["Item", i => i.name], ["Qty", i => i.quantity], ["Each", i => money(i.unit_paise)], ["Total", i => money(i.line_paise)]], o.items || []),
      h("p", null, "Tax " + money(o.tax_paise) + " · Shipping " + money(o.shipping_paise) + " · ", h("b", null, "Total " + money(o.total_paise))),
      h("div", { class: "row" }, "Status:", status(o.status)), h("label", { class: "f" }, h("span", null, "Move to"), h("select", { id: "st" }, STAT.map(([v, l]) => h("option", { value: v, selected: v === o.status }, l)))), msg),
      [["Close", null], ["Cancel order", async () => { if (await act("orders/cancel", { order_id: o.id }, "Cancelled.")) { ordersView(body); return true; } }, "danger"],
       ["Ask for payment", async () => { if (await act("payments/request", { order_id: o.id, send: true }, "Payment link sent.")) { ordersView(body); return true; } }],
       ["Save", async d => { if (await act("orders/status", { order_id: o.id, status: d.querySelector("#st").value, note: msg.value.trim() }, "Saved.")) { ordersView(body); return true; } }, "primary"]]);
  };
  body.replaceChildren(h("div", { class: "bar" }, h("span", { class: "grow" }), btn("New order", async () => {
      const products = (await api("catalog/list")).products || [];
      const id = await pickContact("New order for"); if (!id) return;
      const v = await form("Items", [...products.map(p => ({ key: "q:" + p.retailer_id, label: p.name + " · " + money(p.sale_price_paise || p.price_paise), type: "number", value: 0, min: 0 })),
        { key: "shipping", label: "Shipping (₹)", value: "0" }, { key: "discount", label: "Discount (₹)", value: "0" }, { key: "note", label: "Note" }], "Make order");
      if (!v) return;
      const items = Object.entries(v).filter(([k, q]) => k.startsWith("q:") && q > 0).map(([k, q]) => ({ retailer_id: k.slice(2), quantity: q }));
      if (!items.length) return toast("Add at least one item.", true);
      if (await act("orders/create", { contact_id: id, items, shipping: v.shipping, discount: v.discount, ...(v.note ? { note: v.note } : {}) }, "Order made.")) ordersView(body);
    }, "primary")),
    table([["Order", o => h("b", null, o.reference_id)], ["Customer", o => o.contact_name || phone(o.contact_phone)], ["Items", o => (o.items || []).map(i => i.quantity + " × " + i.name).join(", ")],
           ["Total", o => money(o.total_paise)], ["Status", o => status(o.status)], ["When", o => when(o.created_at)]], list, open));
}
async function paymentsView(body) {
  const [d, list] = await Promise.all([api("payments/dashboard"), api("payments/list").then(r => r.payments || [])]);
  const stat = (v, l) => h("div", { class: "stat" }, h("b", null, v), h("span", null, l));
  body.replaceChildren(h("div", { class: "stats" }, stat(money(d.received_paise), d.received_count + " received"), stat(money(d.refunded_paise), "given back"), stat(money((d.pending || {}).paise), (d.pending || {}).count + " waiting"),
      stat(d.abandoned || 0, "carts left"), stat((d.conversion_percent || 0) + "%", "of orders paid")),
    h("div", { class: "bar" }, h("span", { class: "grow" }), btn("Remind people who did not pay", () => act("payments/retarget", {}, "Reminders sent."))),
    table([["Order", p => p.reference_id], ["Customer", p => p.contact_name || phone(p.contact_phone)], ["Amount", p => money(p.amount_paise) + (p.refunded_paise ? " (−" + money(p.refunded_paise) + ")" : "")],
           ["Status", p => status(p.status)], ["How", p => p.method || ""], ["When", p => when(p.paid_at || p.created_at)],
           ["", p => h("div", { class: "row" }, btn("Check", async () => { if (await act("payments/check", { payment_id: p.id }, "Checked.")) paymentsView(body); }, "small"),
             p.link_url ? btn("Link", () => openOutside(p.link_url), "small") : null,
             p.status === "captured" ? btn("Give back", async () => {
               const v = await form("Give money back", [{ key: "amount", label: "How much (₹)", value: (p.amount_paise - p.refunded_paise) / 100 }, { key: "reason", label: "Why" },
                 { key: "speed", label: "Speed", type: "select", options: [["normal", "Normal (free)"], ["optimum", "Instant if possible (Razorpay charges)"]] }, { key: "record_only", label: "I already gave it back myself; just note it", type: "check" }], "Give back");
               if (v && await act("payments/refund", { payment_id: p.id, ...v }, "Done.")) paymentsView(body);
             }, "small") : null)]], list));
}
async function shopSettings(body) {
  const c = (await api("commerce/config/get")).config || {};
  const fields = [{ key: "catalog_id", label: "Meta catalogue ID", value: c.catalog_id }, { key: "catalog_name", label: "Catalogue name", value: c.catalog_name }, { key: "currency", label: "Currency", value: c.currency || "INR" },
    { key: "tax_percent", label: "Tax %", value: c.tax_percent }, { key: "shipping", label: "Shipping (₹)", value: (c.shipping_paise || 0) / 100 }, { key: "order_expiry_hours", label: "An unpaid order expires after (hours)", value: c.order_expiry_hours },
    { key: "gateway", label: "Payments through", type: "select", value: c.gateway, options: [["razorpay", "Razorpay payment links"], ["meta", "WhatsApp Pay (Meta)"], ["", "None — I collect myself"]] },
    { key: "payment_configuration", label: "WhatsApp Pay configuration name (for WhatsApp Pay)", value: c.payment_configuration || "" },
    { key: "razorpay_key_id", label: "Razorpay key ID", value: c.razorpay_key_id || "" },
    { key: "razorpay_secret", label: "Razorpay key secret" + (c.razorpay_secret_set ? " (saved — leave empty to keep)" : ""), type: "password" },
    { key: "razorpay_webhook_secret", label: "Razorpay webhook secret" + (c.razorpay_webhook_set ? " (saved — leave empty to keep)" : ""), type: "password" }];
  const box = h("div", null, fields.map(field));
  body.replaceChildren(h("div", { class: "card" }, c.ready ? note("Your shop is ready to take payments.", "good") : note("Fill these in to take payments on WhatsApp."), box,
    c.webhook_url ? h("p", { class: "small" }, "In Razorpay, send webhooks to: ", h("code", null, c.webhook_url), " ", btn("Copy", () => navigator.clipboard.writeText(c.webhook_url).then(() => toast("Copied.")), "small link")) : null,
    h("div", { class: "row end" }, btn("Save", async () => { const v = readFields(box, fields); if (!v.razorpay_secret) delete v.razorpay_secret; if (!v.razorpay_webhook_secret) delete v.razorpay_webhook_secret; if (await act("commerce/config/save", v, "Saved.")) shopSettings(body); }, "primary"))));
}

// ═════════════════════════════ Forms ═════════════════════════════
PAGES.forms = {
  title: "Forms", feature: "forms",
  async render(root, args) {
    if (args.form_id) return formEditor(root, args.form_id);
    const [list, resp] = await Promise.all([api("forms/list").then(r => r.forms || []), api("forms/responses", {}).then(r => r.responses || []).catch(() => [])]);
    root.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Forms open inside the chat: an enquiry, a booking, feedback. Answers come here."),
      btn("New form", async () => {
        const t = (await api("forms/templates")).templates || [];
        const v = await form("New form", [{ key: "template", label: "Start from", type: "select", options: [["", "An empty form"], ...t.map(x => [x.key, x.name + " — " + x.about])] }], "Make it");
        if (!v) return;
        const r = await act("forms/create", v.template ? { template: v.template } : { name: "New form", screens: [{ id: "SCREEN_A", title: "Your details", button: "Send", texts: [], fields: [] }] }, "Made.");
        if (r) go("forms", { form_id: r.form.id });
      }, "primary")),
      table([["Form", f => h("b", null, f.name)], ["Kind", f => (f.categories || []).join(", ").toLowerCase().replace(/_/g, " ")], ["Status", f => status(f.status || (f.published_at ? "published" : "draft"))],
             ["", f => h("div", { class: "row" }, btn("Send", () => sendForm(f), "small"), btn("Copy", async () => { if (await act("forms/duplicate", { form_id: f.id }, "Copied.")) go("forms"); }, "small"),
               btn("Answers CSV", async () => { const r = await act("forms/export", { form_id: f.id }); if (r) download(f.name + ".csv", r.csv || ""); }, "small"),
               btn("Delete", async () => { if (await confirmIt("Delete " + f.name + "?", "Its answers stay in the CSV you downloaded, if any.", "Delete", "danger") && await act("forms/delete", { form_id: f.id }, "Deleted.")) go("forms"); }, "small danger"))]],
        list, f => go("forms", { form_id: f.id })),
      h("h3", null, "Latest answers"), table([["Form", r => r.form], ["Who", r => r.contact_name || (r.answers || {}).name || ""], ["Answers", r => Object.entries(r.answers || {}).map(([k, v]) => k + ": " + v).join(" · ")], ["When", r => when(r.created_at)]], resp));
  },
};
async function sendForm(f) {
  const id = await pickContact("Send " + f.name + " to"); if (!id) return;
  const v = await form("Send " + f.name, [{ key: "body", label: "Message with it", value: "Please fill this in." }, { key: "button", label: "Button words", value: "Open" }], "Send");
  if (v) act("forms/send", { form_id: f.id, contact_id: id, ...v }, "Sent.");
}
const FIELD_KINDS = [["text", "Short answer"], ["paragraph", "Long answer"], ["phone", "Phone"], ["email", "Email"], ["number", "Number"], ["date", "Date"], ["dropdown", "Pick one (list)"],
                     ["radio", "Pick one (buttons)"], ["checkbox", "Pick several"], ["optin", "Agree box"]];
async function formEditor(root, id) {
  const f = (await api("forms/get", { form_id: id })).form;
  const screens = JSON.parse(JSON.stringify(f.screens || []));
  const name = h("input", { value: f.name }), box = h("div");
  const draw = () => box.replaceChildren(...screens.map((s, si) => h("div", { class: "card" },
    h("div", { class: "row" }, h("b", null, "Screen " + (si + 1)), h("input", { value: s.title || "", oninput: e => s.title = e.target.value, style: "max-width:320px" }), h("span", { class: "grow" }),
      screens.length > 1 ? btn("Remove screen", () => { screens.splice(si, 1); draw(); }, "small danger") : null),
    h("label", { class: "f" }, h("span", null, "Words at the top"), h("textarea", { rows: 2, oninput: e => s.texts = e.target.value ? [{ style: "body", text: e.target.value }] : [] }, (s.texts || []).map(t => t.text).join("\n"))),
    ...(s.fields || []).map((fd, fi) => h("div", { class: "flow-node row" },
      h("select", { onchange: e => fd.kind = e.target.value }, FIELD_KINDS.map(([v, l]) => h("option", { value: v, selected: v === fd.kind }, l))),
      h("input", { value: fd.label || "", placeholder: "Question", oninput: e => { fd.label = e.target.value; if (!fd.name) fd.name = e.target.value.toLowerCase().replace(/\W+/g, "_").slice(0, 40); }, style: "max-width:260px" }),
      ["dropdown", "radio", "checkbox"].includes(fd.kind) ? h("input", { value: (fd.options || []).map(o => o.title).join(", "), placeholder: "Choices, separated by commas",
        oninput: e => fd.options = e.target.value.split(",").map(x => x.trim()).filter(Boolean).map(t => ({ id: t.toLowerCase().replace(/\W+/g, "_"), title: t })), style: "max-width:260px" }) : null,
      h("label", { class: "check", style: "margin:0" }, h("input", { type: "checkbox", checked: !!fd.required, onchange: e => fd.required = e.target.checked }), "Needed"),
      btn("✕", () => { s.fields.splice(fi, 1); draw(); }, "small danger"))),
    h("div", { class: "row" }, btn("Add a question", () => { (s.fields = s.fields || []).push({ kind: "text", name: "", label: "", required: false }); draw(); }, "small"),
      h("label", { class: "f", style: "margin:0" }, h("span", null, "Button"), h("input", { value: s.button || "Next", oninput: e => s.button = e.target.value, style: "width:140px" }))))),
    btn("Add a screen", () => { screens.push({ id: "SCREEN_" + String.fromCharCode(65 + screens.length), title: "More", button: "Send", texts: [], fields: [] }); draw(); }, "small"));
  draw();
  const save = quiet => act("forms/update", { form_id: id, name: name.value.trim() || f.name, screens, categories: f.categories }, quiet ? null : "Saved.");
  root.replaceChildren(h("div", { class: "bar" }, btn("← All forms", () => go("forms"), "small"), name, status(f.status || (f.published_at ? "published" : "draft")), h("span", { class: "grow" }),
      btn("Check", async () => { if (!await save(true)) return; const r = await act("forms/check", { form_id: id }); if (r) info("Check", ...((r.issues || []).length ? r.issues.map(i => note(i.message || String(i), "bad")) : [note("No problems found.", "good")])); }),
      btn("Preview", async () => { if (!await save(true)) return; const r = await act("forms/preview", { form_id: id }); if (r && (r.url || r.preview_url)) openOutside(r.url || r.preview_url); }),
      btn("Save", () => save()), btn("Publish", async () => { if (await save(true) && await act("forms/publish", { form_id: id }, "Published. You can send it now.")) formEditor(root, id); }, "primary"),
      f.published_at ? btn("Retire", async () => { if (await confirmIt("Retire this form?", "People who already have it can no longer send it.", "Retire", "danger") && await act("forms/retire", { form_id: id }, "Retired.")) formEditor(root, id); }) : null,
      btn("Answers", async () => { const r = (await api("forms/responses", { form_id: id })).responses || []; info("Answers", table([["Who", x => x.contact_name || ""], ["Answers", x => Object.entries(x.answers || {}).map(([k, v]) => k + ": " + v).join(" · ")], ["When", x => when(x.created_at)]], r)); })),
    box);
}

// ═════════════════════════════ Analytics ═════════════════════════════
let range = "30";
PAGES.analytics = {
  title: "Analytics",
  async render(root) {
    const until = new Date(), since = new Date(until - Number(range) * 86400e3);
    const r = await api("reports/dashboard", { since: since.toISOString(), until: until.toISOString() });
    const days = (r.overview || {}).days || [];
    const sum = k => days.reduce((a, d) => a + (d[k] || 0), 0);
    const stat = (v, l) => h("div", { class: "stat" }, h("b", null, v), h("span", null, l));
    const dl = kind => btn("Download " + kind, async () => { const x = await act("reports/download", { kind, since: since.toISOString(), until: until.toISOString() }); if (x) download(kind + ".csv", x.csv || ""); }, "small");
    root.replaceChildren(h("div", { class: "bar" }, chips([["7", "7 days"], ["30", "30 days"], ["90", "90 days"]], range, v => { range = v; PAGES.analytics.render(root); }), h("span", { class: "grow" }),
        r.can_download ? h("div", { class: "row" }, dl("messages"), dl("campaigns"), dl("agents")) : null),
      h("div", { class: "stats" }, stat(sum("sent"), "Sent"), stat(sum("delivered"), "Delivered"), stat(sum("read"), "Read"), stat(sum("received"), "Received"), stat(sum("failed"), "Failed"),
        stat(sum("new_chats"), "New chats"), stat(sum("new_contacts"), "New contacts"), stat(r.open_chats ?? 0, "Open chats now")),
      h("div", { class: "card" }, h("h3", null, "Messages each day"), bars(days, [["sent", "Sent", "#111110"], ["read", "Read", "#1F7A3A"], ["received", "Received", "#C8161D"]])),
      h("div", { class: "card" }, h("h3", null, "Opt-ins and opt-outs"), bars((r.optins || {}).days || [], [["opt_in", "Opted in", "#1F7A3A"], ["opt_out", "Opted out", "#C8161D"]])),
      h("div", { class: "card" }, h("h3", null, "Campaigns"), table([["Campaign", c => c.name], ["Sent", c => c.sent], ["Read", c => c.read + " (" + ((c.rates || {}).read ?? 0) + "%)"], ["Replied", c => c.replied],
        ["Clicked", c => c.clicked], ["Failed", c => c.failed], ["Spend", c => rupees(c.spend)]], r.campaigns || [], c => go("campaigns", { campaign_id: c.id }))),
      h("div", { class: "card" }, h("h3", null, "Your team"), table([["Who", a => a.name], ["Chats", a => a.chats ?? a.handled ?? ""], ["Replies", a => a.replies ?? ""], ["First reply", a => a.first_reply_minutes != null ? a.first_reply_minutes + " min" : ""]],
        Array.isArray(r.agents) ? r.agents : (r.agents || {}).agents || [])),
      r.usage ? h("div", { class: "card" }, h("h3", null, "What it cost"), pre(r.usage)) : null);
  },
};

// ═════════════════════════════ Settings ═════════════════════════════
const SETTINGS = [["connection", "Connection"], ["test", "Test message"], ["team", "Team and inbox"], ["replies", "Quick replies"], ["media", "Media library"], ["tags", "Tags and attributes"],
  ["compliance", "Opt-in and opt-out"], ["profile", "Business profile"], ["plan", "Plan and usage"], ["acquire", "Links and QR"], ["bluetick", "Blue tick"], ["stores", "Stores"],
  ["developers", "Developers"], ["capi", "Meta conversions"], ["audit", "Audit log"], ["sso", "Single sign-on"], ["partner", "Branding and resellers"]];
PAGES.settings = {
  title: "Settings",
  render(root, args) {
    const cur = SETTINGS.some(s => s[0] === args.section) ? args.section : "connection";
    const body = h("div", null, loading());
    root.replaceChildren(h("div", { class: "split" }, h("div", { class: "menu" }, SETTINGS.map(([k, l]) => h("button", { type: "button", class: k === cur ? "cur" : "", onclick: () => go("settings", { section: k }) }, l))), body));
    Promise.resolve(SECTION[cur](body)).catch(e => body.replaceChildren(note(e.message, "bad")));
  },
};
const card = (title, ...kids) => h("div", { class: "card" }, h("h3", null, title), ...kids);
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
      card("Supervise", btn("See who is answering what, now", async () => { const m = await act("inbox/monitor", {}); if (m) info("Right now", pre(m)); })));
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
        table([["Name", x => h("b", null, x.name)], ["Can", x => (x.scopes || []).join(", ")], ["Made", x => when(x.created_at)], ["Last used", x => when(x.last_used_at) || "Never"],
               ["", x => btn("Revoke", async () => { if (await confirmIt("Revoke " + x.name + "?", "Software using it stops working at once.", "Revoke", "danger") && await act("api_keys/revoke", { key_id: x.id }, "Revoked.")) SECTION.developers(b); }, "small danger")]], k.keys || []),
        h("div", { class: "row", style: "margin-top:10px" }, btn("New API key", async () => {
          const v = await form("New API key", [{ key: "name", label: "Name", required: true }, ...(k.scopes || []).map(s => ({ key: "s:" + s, label: s, type: "check", value: s.endsWith(":read") })), { key: "rate", label: "Most calls a minute", type: "number", value: 60 }], "Make key");
          if (!v) return;
          const r = await act("api_keys/create", { name: v.name, scopes: (k.scopes || []).filter(s => v["s:" + s]), rate_limit_per_minute: v.rate });
          if (r) { await info("Your new key", note("Copy it now. It is shown only once.", "bad"), h("code", { style: "word-break:break-all" }, r.key || r.secret || ""), btn("Copy", () => navigator.clipboard.writeText(r.key || r.secret || "").then(() => toast("Copied.")), "small")); SECTION.developers(b); }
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
