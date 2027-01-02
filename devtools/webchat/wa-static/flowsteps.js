// The flow step cards as the desktop's flow_steps.py, flow_steps_more.py, flow_rules.py and flow_model.py: every one of the
// 23 step kinds with its own fields, a "Then" chooser for each way out, renaming, moving and "Try this call" (flows/test_request).
// Also the flow's link and QR code (flow_link_dialog.py), drawn by the desktop's QR maker through local/qr.
"use strict";

const FLOW_NEXT_KEYS = ["next", "else", "timeout_next", "fallback_next", "invalid_next", "ok_next", "error_next"];
const FLOW_ID_RE = /^[A-Za-z0-9_]{1,40}$/;
const STEP_INFO = [["send_text", "Say something", "Send a message."], ["buttons", "Ask with buttons", "Up to three buttons the customer taps."],
  ["list", "Ask with a list", "A menu of up to ten choices."], ["ask", "Ask a question", "Wait for an answer, check it and keep it."],
  ["condition", "Choose a path", "Go one way or another depending on what you know."], ["set_attribute", "Save a detail", "Write something on the contact."],
  ["add_tag", "Add a tag", "Tag the contact."], ["remove_tag", "Remove a tag", "Take a tag off the contact."], ["delay", "Wait", "Pause before the next step."],
  ["template", "Send a template", "An approved template message."], ["api_request", "Call another system", "Ask your own server and use its answer."],
  ["handoff", "Hand over to a person", "Stop the bot and ask your team."], ["agent", "Hand over to the AI agent", "Let an AI agent carry on."],
  ["jump_flow", "Go to another flow", "Continue in a different flow."], ["end", "End", "Finish the flow."],
  ["media", "Send a file", "A picture, video, voice note or document from your Media Library."], ["send_location", "Send a location", "A map pin with a name and address."],
  ["location_request", "Ask for their location", "Ask the customer to share a map pin, and keep it."],
  ["webhook", "Tell another system", "Send the details to your server and carry on without waiting."],
  ["capi_event", "Tell Meta about a result", "Report a lead or a sale from an ad to Meta, so your ads learn."],
  ["send_products", "Show products", "A product card, a list of products, or your whole catalogue."],
  ["send_form", "Send a form", "A form that opens inside the chat, like a booking or an enquiry."],
  ["request_payment", "Ask for payment", "Ask the customer to pay the cart they just sent."]];
const STEP_GROUPS = [["Say something", ["send_text", "media", "send_location", "template"]], ["Ask the customer", ["buttons", "list", "ask", "location_request"]],
  ["Decide", ["condition", "delay"]], ["Remember", ["set_attribute", "add_tag", "remove_tag"]], ["Sell", ["send_products", "send_form", "request_payment"]],
  ["Connect", ["api_request", "webhook", "capi_event", "jump_flow"]], ["Hand over", ["handoff", "agent", "end"]]];
const stepTypeName = k => (STEP_INFO.find(x => x[0] === k) || [, k])[1];
const CAPI_EVENTS = ["Lead", "Purchase", "ViewContent", "CompleteRegistration", "Contact", "Schedule", "SubmitApplication", "AddToCart", "InitiateCheckout", "Subscribe", "StartTrial"];
const VALIDATORS = [["text", "Anything"], ["number", "A number"], ["email", "An email address"], ["phone", "A phone number"], ["date", "A date"], ["options", "One of my options"], ["regex", "A pattern I write"]];
const MEDIA_NAMES = { image: "Picture", video: "Video", audio: "Voice note", document: "Document" };
const VAR_SOURCES = [["first_name", "Their first name", false], ["name", "Their full name", false], ["mobile", "Their mobile number", false],
  ["attribute", "A saved detail about them", true], ["static", "The same text for everyone", true], ["tracked_link", "A link whose clicks are counted", true]];
function variableSpec(source, text) {
  text = (text || "").trim();
  if (["first_name", "name", "mobile"].includes(source)) return { source: "field", field: source };
  if (source === "attribute") return { source: "attribute", key: text };
  if (source === "tracked_link") return { source: "tracked_link", target: text };
  return { source: "static", value: text };
}
function newStepNode(kind) {
  return JSON.parse(JSON.stringify({
    send_text: { type: "send_text", text: "" }, buttons: { type: "buttons", text: "", options: [{ id: "yes", title: "Yes", next: null }, { id: "no", title: "No", next: null }] },
    list: { type: "list", text: "", button_label: "Choose one", rows: [{ id: "one", title: "First choice", next: null }] }, ask: { type: "ask", text: "", validator: "text", max_tries: 2 },
    condition: { type: "condition", rules: [{ field: "message", op: "contains", value: "", next: null }] }, set_attribute: { type: "set_attribute", key: "", value: "" },
    add_tag: { type: "add_tag", tag: "" }, remove_tag: { type: "remove_tag", tag: "" }, delay: { type: "delay", minutes: 30 },
    template: { type: "template", name: "", language: "en_US", variables: {} }, api_request: { type: "api_request", method: "GET", url: "https://", headers: {}, save: {} },
    handoff: { type: "handoff", text: "", reason: "" }, agent: { type: "agent" }, jump_flow: { type: "jump_flow", flow_id: "" }, end: { type: "end" },
    media: { type: "media", kind: "image", asset_id: "", caption: "" }, location_request: { type: "location_request", text: "" },
    send_location: { type: "send_location", latitude: null, longitude: null, name: "", address: "" }, webhook: { type: "webhook", method: "POST", url: "https://", headers: {}, body: "" },
    capi_event: { type: "capi_event", event: "Lead" }, send_products: { type: "send_products", mode: "catalog", text: "" },
    send_form: { type: "send_form", form_id: "", text: "", button: "Open form" }, request_payment: { type: "request_payment", empty_text: "" } }[kind]));
}
function flowChoiceItems(node) {
  const items = [];
  for (const k of ["options", "rows", "rules"]) items.push(...(node[k] || []).filter(i => i && typeof i === "object"));
  for (const s of node.sections || []) items.push(...((s && s.rows) || []).filter(i => i && typeof i === "object"));
  return items;
}
const flowListRows = node => node.sections ? node.sections.flatMap(s => s.rows || []) : (node.rows || []);
function flowRetarget(node, fn) {
  for (const k of FLOW_NEXT_KEYS) if (typeof node[k] === "string" && node[k]) node[k] = fn(node[k]);
  for (const it of flowChoiceItems(node)) if (it.next) it.next = fn(it.next);
}
function flowRename(graph, old, nw) {
  if (old === nw) return;
  if (!FLOW_ID_RE.test(nw) || graph.nodes[nw]) throw new Error("A step's name uses letters, numbers and underscores, and no other step has it.");
  graph.nodes[nw] = graph.nodes[old]; delete graph.nodes[old];
  if (graph.layout && graph.layout[old]) { graph.layout[nw] = graph.layout[old]; delete graph.layout[old]; }
  for (const n of Object.values(graph.nodes)) flowRetarget(n, t => t === old ? nw : t);
  if (graph.entry === old) graph.entry = nw;
  graph.order = (graph.order || []).map(i => i === old ? nw : i);
}
function flowRemove(graph, nid) {
  delete graph.nodes[nid];
  if (graph.layout) delete graph.layout[nid];
  for (const n of Object.values(graph.nodes)) {
    flowRetarget(n, t => t === nid ? null : t);
    for (const k of FLOW_NEXT_KEYS) if (k in n && !n[k]) delete n[k];
    for (const it of flowChoiceItems(n)) if (!it.next) it.next = null;
  }
  graph.order = (graph.order || []).filter(i => i !== nid);
  if (graph.entry === nid) graph.entry = graph.order[0] || Object.keys(graph.nodes)[0] || "";
}
function flowSlug(title, taken) {
  const base = String(title || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 30) || "choice";
  let s = base, n = 2; while (taken.has(s)) s = base + "_" + n++; return s;
}
function describeStep(n) {
  const text = String(n.text || "").trim().replace(/\n/g, " "), cut = t => t.length > 60 ? t.slice(0, 59) + "…" : t;
  const k = n.type;
  if (["send_text", "ask", "buttons", "list", "handoff", "location_request"].includes(k) && text) return cut(text);
  if (k === "delay") return n.minutes ? n.minutes + " minutes" : (n.seconds || 0) + " seconds";
  if (k === "add_tag" || k === "remove_tag") return n.tag || "";
  if (k === "set_attribute") return `${n.key} = ${n.value}`;
  if (k === "template") return n.name || "";
  if (k === "media") return (MEDIA_NAMES[n.kind] || n.kind) + (n.caption ? " — " + String(n.caption).slice(0, 40) : "");
  if (k === "send_location") return n.name || stepTypeName(k);
  if (k === "webhook") return String(n.url || "").replace("https://", "").slice(0, 50);
  if (k === "capi_event") return n.event || "";
  if (k === "send_products") return { product: n.retailer_id || "", products: (n.retailer_ids || []).length + " products", catalog: "The whole catalogue" }[n.mode] || "";
  if (k === "send_form") return cut(text);
  return stepTypeName(k);
}

// the "Choose a path" rule editor (flow_rules.py)
const RULE_FIELDS = [["message", "What they just wrote"], ["attr", "A detail on the contact"], ["tag", "A tag on the contact"], ["var", "Something the flow saved"],
  ["hours", "Whether you are open"], ["weekday", "The day of the week"], ["date", "The date"], ["time", "The time of day"], ["holiday", "Whether today is a holiday"]];
const DAY_SHORT = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
function ruleOps(fam) {
  return { tag: [["eq", "is on the contact"], ["ne", "is not on the contact"], ["exists", "the contact has a tag"], ["not_exists", "the contact has no tags"]],
    hours: [["open", "open now"], ["closed", "closed now"]], weekday: [["in", "is one of"], ["ne", "is none of"]],
    date: [["eq", "is"], ["gt", "is after"], ["lt", "is before"], ["between", "is between"]], time: [["gt", "is after"], ["lt", "is before"], ["between", "is between"]],
    holiday: [["yes", "is a holiday"], ["no", "is not a holiday"]] }[fam] ||
    [["eq", "is"], ["ne", "is not"], ["contains", "contains"], ["starts_with", "starts with"], ["exists", "is filled in"], ["not_exists", "is empty"], ["gt", "is more than"], ["lt", "is less than"], ["regex", "matches the pattern"]];
}
const ruleFamily = f => { const b = String(f || "message").split(":")[0]; return ["tag", "hours", "weekday", "date", "time", "holiday"].includes(b) ? b : "text"; };
const ruleNoValue = (fam, op) => ["hours", "holiday"].includes(fam) || ["exists", "not_exists"].includes(op);
function ruleEditor(rule, onEdit) {
  const box = h("div", { class: "rule" });
  const draw = () => {
    const base = String(rule.field || "message").split(":")[0], fam = ruleFamily(rule.field), op = rule.op;
    const field = h("select", { "aria-label": "What to look at" }, RULE_FIELDS.map(([v, l]) => h("option", { value: v }, l))); field.value = base;
    const nm = h("input", { placeholder: "Name", value: String(rule.field || "").includes(":") ? rule.field.split(":")[1] : "", hidden: !["attr", "var"].includes(base) });
    const ops = h("select", { "aria-label": "How to compare" }, ruleOps(fam).map(([v, l]) => h("option", { value: v }, l)));
    ops.value = ruleOps(fam).some(o => o[0] === op) ? op : ruleOps(fam)[0][0]; rule.op = ops.value;
    const parts = [field, nm, ops];
    const val = String(rule.value ?? "");
    if (fam === "weekday") { const on = new Set(val.split(",").map(s => s.trim()).filter(Boolean));
      parts.push(h("div", { class: "days" }, DAY_SHORT.map(([k, l]) => h("button", { type: "button", class: on.has(k) ? "cur" : "", onclick: () => { on.has(k) ? on.delete(k) : on.add(k); rule.value = DAY_SHORT.map(d => d[0]).filter(d => on.has(d)).join(","); onEdit(); draw(); } }, l)))); }
    else if (fam === "date" || fam === "time") {
      const [a, b] = val.split("..");
      const mk = v => {
        if (fam === "time") return h("input", { type: "time", value: v || "09:00" });
        const today = v === "today", d = h("input", { type: "date", value: today ? "" : (v || new Date().toISOString().slice(0, 10)), disabled: today });
        const t = h("input", { type: "checkbox", checked: today, onchange: () => { d.disabled = t.checked; write(); } });
        const w = h("span", { class: "row", style: "flex-wrap:nowrap;gap:4px" }, d, h("label", { class: "check", style: "margin:0" }, t, "Today")); w.value = () => t.checked ? "today" : d.value; d.onchange = write; return w;
      };
      const A = mk(a), B = ops.value === "between" ? mk(b) : null;
      const valOf = x => typeof x.value === "function" ? x.value() : x.value;
      function write() { rule.value = B ? valOf(A) + ".." + valOf(B) : valOf(A); onEdit(); }
      if (fam === "time") { A.onchange = write; if (B) B.onchange = write; }
      parts.push(A, B ? h("span", { class: "mute small" }, "and") : null, B); setTimeout(() => { if (!rule.value) write(); }, 0);
    } else if (!ruleNoValue(fam, ops.value)) parts.push(h("input", { placeholder: fam === "tag" ? "The tag" : "Value", value: val, oninput: e => { rule.value = e.target.value; onEdit(); } }));
    else rule.value = "";
    field.onchange = () => { const b = field.value; rule.field = ["attr", "var"].includes(b) ? b + ":" + nm.value.trim() : b; rule.op = ruleOps(ruleFamily(b))[0][0]; rule.value = ""; onEdit(); draw(); };
    nm.oninput = () => { rule.field = field.value + ":" + nm.value.trim(); onEdit(); };
    ops.onchange = () => { rule.op = ops.value; if (ruleNoValue(fam, ops.value)) rule.value = ""; onEdit(); draw(); };
    box.replaceChildren(...parts.filter(Boolean));
  };
  draw();
  return box;
}

// one step card. ctx: { graph, templates, agents, flows, products, forms, edited(), shape(), issues: {nid: [...]} }
function stepCard(nid, ctx) {
  const graph = ctx.graph, node = graph.nodes[nid];
  const card = h("div", { class: "flow-node step2", "data-nid": nid });
  const fieldOf = (label, input, hint) => h("label", { class: "f" }, h("span", null, label), input, hint ? h("small", null, hint) : null);
  const changed = () => ctx.edited();
  const shape = () => { ctx.edited(); ctx.shape(); };
  const setter = key => v => { node[key] = v; changed(); };
  const text = (key, ph, rows = 3) => h("textarea", { rows, placeholder: ph || "", oninput: e => setter(key)(e.target.value) }, node[key] || "");
  const line = (key, ph) => h("input", { value: node[key] ?? "", placeholder: ph || "", oninput: e => setter(key)(e.target.value) });
  const targetSel = (current, onPick) => {
    const s = h("select", { "aria-label": "Next step" }, h("option", { value: "" }, "End the flow"),
      Object.keys(graph.nodes).filter(k => k !== nid).map(k => h("option", { value: k }, k + "  ·  " + describeStep(graph.nodes[k]))));
    if (current && !graph.nodes[current]) s.append(h("option", { value: current }, "(missing) " + current));
    s.value = current || ""; s.onchange = () => onPick(s.value || null); return s;
  };
  const next = (key = "next", label = "Then") => fieldOf(label, targetSel(node[key], v => { if (v) node[key] = v; else delete node[key]; shape(); }));
  const timeout = () => {
    const m = h("input", { type: "number", min: 0, max: 10080, value: node.timeout_minutes || 0, style: "width:100px", oninput: e => { const v = Number(e.target.value); if (v) node.timeout_minutes = v; else delete node.timeout_minutes; changed(); } });
    return [fieldOf("If they don't answer in", h("div", { class: "row" }, m, h("span", { class: "mute small" }, "minutes (0 = wait for ever)"))), next("timeout_next", "…then")];
  };
  const rowsEditor = (holder, key, max, addText, withDesc, kind) => {
    const box = h("div");
    const draw = () => {
      const items = holder[key] || (holder[key] = []);
      const room = typeof max === "function" ? max() : max;
      box.replaceChildren(...items.map((it, i) => {
        const tgt = targetSel(it.next, v => { it.next = v; shape(); });
        const del = btn("✕", () => { if (items.length > 1) { items.splice(i, 1); draw(); shape(); } }, "ghost small");
        if (kind === "rule") return h("div", { class: "rulerow" }, ruleEditor(it, changed), h("div", { class: "row", style: "flex-wrap:nowrap" }, h("span", { class: "mute small" }, "then"), tgt, del));
        return h("div", { class: "row choice", style: "flex-wrap:nowrap" },
          h("input", { value: it.title || "", maxlength: key === "options" ? 20 : 24, placeholder: "What the customer sees", "aria-label": "Choice " + (i + 1), oninput: e => { it.title = e.target.value; changed(); } }),
          withDesc ? h("input", { value: it.description || "", maxlength: 72, placeholder: "Small text under it (optional)", oninput: e => { it.description = e.target.value; changed(); } }) : null, tgt, del);
      }), items.length < room ? btn("+ " + addText, () => {
        if (kind === "rule") items.push({ field: "message", op: "contains", value: "", next: null });
        else items.push({ id: flowSlug("choice", new Set(flowChoiceItems(node).map(x => x.id))), title: "", next: null, ...(withDesc ? { description: "" } : {}) });
        draw(); shape();
      }, "ghost small") : null);
    };
    draw(); return box;
  };
  const head = h("div", { class: "row stephead" }, pill(stepTypeName(node.type)),
    h("input", { class: "stepid", value: nid, title: "The step's name — used to point other steps at it", onchange: e => {
      try { flowRename(graph, nid, e.target.value.trim()); shape(); } catch (x) { e.target.value = nid; toast(x.message, true); } } }),
    graph.entry === nid ? pill("Starts here", "good") : btn("Start here", () => { graph.entry = nid; shape(); }, "ghost small"),
    h("span", { class: "grow" }),
    btn("↑", () => ctx.move(nid, -1), "ghost small"), btn("↓", () => ctx.move(nid, 1), "ghost small"),
    btn("Delete", async () => { if (await confirmIt("Delete step", `Delete “${nid}”? Steps that led to it end the flow instead.`, "Delete", "danger")) { flowRemove(graph, nid); shape(); } }, "ghost small danger"));
  const body = [];
  const k = node.type;
  if (k === "send_text") body.push(fieldOf("What to say", text("text", "Hello {{first_name}}! …", 4), "{{first_name}}, {{name}}, {{attr.City}} and {{var.x}} are filled in for each customer."), next());
  else if (k === "buttons") body.push(fieldOf("The question", text("text")), fieldOf("Choices", rowsEditor(node, "options", 3, "Add a button", false)), next("fallback_next", "If they write something else"), ...timeout());
  else if (k === "list") {
    const holder = h("div");
    const total = () => flowListRows(node).length;
    const drawList = () => {
      if (!node.sections) return holder.replaceChildren(fieldOf("Choices", rowsEditor(node, "rows", 10, "Add a choice", true)));
      holder.replaceChildren(...node.sections.map((sec, i) => h("div", { class: "section" },
        h("div", { class: "row", style: "flex-wrap:nowrap" }, h("input", { value: sec.title || "", maxlength: 24, placeholder: "Heading, e.g. Services", "aria-label": "Heading " + (i + 1), oninput: e => { sec.title = e.target.value; changed(); } }),
          node.sections.length > 1 ? btn("✕", () => { node.sections.splice(i, 1); drawList(); shape(); }, "ghost small") : null),
        rowsEditor(sec, "rows", () => 10 - (total() - (sec.rows || []).length), "Add a choice", true))),
        node.sections.length < 10 && total() < 10 ? btn("+ Add a heading", () => { node.sections.push({ title: "", rows: [{ id: flowSlug("choice", new Set(flowListRows(node).map(r => r.id))), title: "", next: null, description: "" }] }); drawList(); shape(); }, "ghost small") : null);
    };
    const grouped = h("input", { type: "checkbox", checked: !!node.sections, onchange: e => {
      if (e.target.checked && !node.sections) { node.sections = [{ title: "Choices", rows: node.rows || [] }]; delete node.rows; }
      else if (!e.target.checked && node.sections) { node.rows = flowListRows(node).slice(0, 10); delete node.sections; }
      drawList(); shape(); } });
    drawList();
    body.push(fieldOf("The question", text("text")), fieldOf("Button that opens the list", line("button_label", "e.g. Choose one")), h("label", { class: "check" }, grouped, "Group the choices under headings"), holder,
      next("fallback_next", "If they write something else"), ...timeout());
  } else if (k === "ask") {
    const v = h("select", null, VALIDATORS.map(([a, b]) => h("option", { value: a }, b))); v.value = node.validator || "text";
    const pattern = line("pattern", "A pattern, e.g. ^[0-9]{6}$");
    const opts = h("textarea", { rows: 3, placeholder: "One allowed answer per line", oninput: e => { node.options = e.target.value.split("\n").map(s => s.trim()).filter(Boolean); changed(); } }, (node.options || []).join("\n"));
    const show = () => { pattern.hidden = v.value !== "regex"; opts.hidden = v.value !== "options"; };
    v.onchange = () => { node.validator = v.value; show(); changed(); }; show();
    const [where, key] = String(node.save_as || "").split(":");
    const sw = h("select", null, [["", "Don't keep it"], ["attr", "A detail on the contact"], ["var", "A note for this flow only"]].map(([a, b]) => h("option", { value: a }, b))); sw.value = where || "";
    const sk = h("input", { value: key || "", placeholder: "Name, e.g. City", hidden: !where });
    const keep = () => { sk.hidden = !sw.value; if (!sw.value) delete node.save_as; else if (/^[A-Za-z][A-Za-z0-9_]{0,39}$/.test(sk.value.trim())) node.save_as = sw.value + ":" + sk.value.trim(); changed(); };
    sw.onchange = keep; sk.oninput = keep;
    const tries = h("input", { type: "number", min: 1, max: 5, value: node.max_tries || 2, style: "width:80px", oninput: e => { node.max_tries = Number(e.target.value) || 2; changed(); } });
    body.push(fieldOf("The question", text("text")), fieldOf("An answer is", v), pattern, opts, fieldOf("Keep the answer as", h("div", { class: "row", style: "flex-wrap:nowrap" }, sw, sk)),
      fieldOf("If the answer is not right, say", line("retry_text", "Sorry, I didn't get that. …")), fieldOf("Tries", tries),
      next("invalid_next", "If they keep getting it wrong"), next(), ...timeout());
  } else if (k === "condition") body.push(fieldOf("The first one that fits is followed", rowsEditor(node, "rules", 10, "Add a condition", false, "rule")), next("else", "If none fits"));
  else if (k === "set_attribute") body.push(fieldOf("Detail name", line("key", "e.g. Segment")), fieldOf("Value", line("value", "A value, or {{var.x}}")), next());
  else if (k === "add_tag" || k === "remove_tag") body.push(fieldOf("Tag", line("tag", "e.g. hot-lead")), next());
  else if (k === "delay") {
    const minutes = Number(node.minutes || Math.max(1, Math.floor((node.seconds || 60) / 60)));
    const [unit, amount] = minutes % 1440 === 0 ? ["d", minutes / 1440] : minutes % 60 === 0 ? ["h", minutes / 60] : ["m", minutes];
    const n = h("input", { type: "number", min: 1, max: 10000, value: amount, style: "width:90px" }), u = h("select", null, [["m", "minutes"], ["h", "hours"], ["d", "days"]].map(([a, b]) => h("option", { value: a }, b))); u.value = unit;
    const sync = () => { node.minutes = Math.min(Math.max(1, Number(n.value) || 1) * { m: 1, h: 60, d: 1440 }[u.value], 7 * 1440); delete node.seconds; changed(); };
    n.oninput = sync; u.onchange = sync;
    body.push(fieldOf("Wait for", h("div", { class: "row" }, n, u), "Up to 7 days. A plain message can only follow within 24 hours of the customer's last message — after that use a template."), next());
  } else if (k === "template") {
    const tpls = ctx.templates, s = h("select", null, h("option", { value: "" }, "Choose a template"), tpls.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
    const i0 = tpls.findIndex(t => t.name === node.name); s.value = i0 >= 0 ? i0 : "";
    const vars = h("div");
    const rebuild = () => {
      const t = tpls[s.value]; if (t) { node.name = t.name; node.language = t.language || "en_US"; }
      const map = node.variables || (node.variables = {});
      const ns = t ? [...new Set((bodyText(t).match(/\{\{\s*(\d+)\s*\}\}/g) || []).map(x => Number(x.replace(/\D/g, ""))))].sort((a, b) => a - b) : [];
      vars.replaceChildren(...ns.map(n => {
        const spec = map[n] || {}, cur = spec.source === "field" ? spec.field : (spec.source || "first_name");
        const src = h("select", null, VAR_SOURCES.map(([a, b]) => h("option", { value: a }, b))); src.value = VAR_SOURCES.some(x => x[0] === cur) ? cur : "first_name";
        const ed = h("input", { placeholder: "The text", value: spec.key || spec.value || spec.target || "" });
        const sync = () => { ed.hidden = !(VAR_SOURCES.find(x => x[0] === src.value) || [])[2]; map[n] = variableSpec(src.value, ed.value); changed(); };
        src.onchange = sync; ed.oninput = sync; ed.hidden = !(VAR_SOURCES.find(x => x[0] === src.value) || [])[2]; if (!map[n]) map[n] = variableSpec(src.value, ed.value);
        return h("div", { class: "row", style: "flex-wrap:nowrap" }, h("b", { style: "min-width:48px" }, "{{" + n + "}}"), src, ed);
      }));
    };
    s.onchange = () => { rebuild(); changed(); }; rebuild();
    body.push(fieldOf("Template", s), vars, next());
  } else if (k === "api_request" || k === "webhook") {
    const isApi = k === "api_request";
    const m = h("select", null, (isApi ? ["GET", "POST"] : ["POST", "GET"]).map(x => h("option", { value: x }, x))); m.value = node.method || (isApi ? "GET" : "POST"); m.onchange = () => setter("method")(m.value);
    const hdr = h("textarea", { rows: 2, placeholder: "Authorization: Bearer …", oninput: e => { node.headers = Object.fromEntries(e.target.value.split("\n").filter(l => l.includes(":")).map(l => [l.split(":")[0].trim(), l.slice(l.indexOf(":") + 1).trim()])); changed(); } },
      Object.entries(node.headers || {}).map(([a, b]) => a + ": " + b).join("\n"));
    const bodyBox = h("textarea", { rows: 3, placeholder: isApi ? '{"order": "{{message}}"}' : '{"name": "{{name}}", "phone": "{{mobile}}", "answer": "{{var.city}}"}', oninput: e => { if (e.target.value) node.body = e.target.value; else delete node.body; changed(); } }, node.body || "");
    body.push(fieldOf(isApi ? "Ask this address" : "Send to", h("div", { class: "row", style: "flex-wrap:nowrap" }, m, line("url", "https://…")),
        isApi ? "Only secure (https) public addresses. {{message}}, {{attr.City}} and {{var.x}} can be used in it." : "Your server gets the details and the flow carries on at once — it never waits for the answer, and a failure does not stop it."),
      fieldOf("Headers", hdr), fieldOf(isApi ? "Body (for POST)" : "What to send", bodyBox, isApi ? "" : "{{name}}, {{mobile}}, {{attr.City}} and {{var.x}} are filled in for each customer."));
    if (isApi) {
      const save = h("textarea", { rows: 2, placeholder: "name = path.in.answer", oninput: e => { node.save = Object.fromEntries(e.target.value.split("\n").filter(l => l.includes("=")).map(l => [l.split("=")[0].trim(), l.slice(l.indexOf("=") + 1).trim()])); changed(); } },
        Object.entries(node.save || {}).map(([a, b]) => a + " = " + b).join("\n"));
      const result = h("div", { class: "small apiresult", hidden: true });
      const tryBtn = btn("Try this call", async () => {
        tryBtn.disabled = true; result.hidden = false; result.textContent = "Calling…";
        try {
          const r = await api("flows/test_request", { node: Object.fromEntries(Object.entries(node).filter(([a]) => ["method", "url", "headers", "body", "save"].includes(a))) });
          if (r.error) result.textContent = r.error;
          else {
            const lines = [r.ok ? `It answered ${r.status}.` : `It answered ${r.status} — the flow would take the “If it fails” path.`];
            if (!r.json) lines.push("The answer is not JSON, so nothing can be kept from it.");
            for (const [nm, found] of Object.entries(r.kept || {})) lines.push(found != null ? `${nm} = ${found}` : `${nm}: not found in the answer`);
            const b = String(r.body || "").trim().replace(/\n/g, " "); if (b) lines.push(b.slice(0, 300) + (b.length > 300 ? "…" : ""));
            result.textContent = lines.join("\n");
          }
        } catch (e) { result.textContent = e.message; }
        tryBtn.disabled = false;
      }, "small");
      body.push(fieldOf("Keep from the answer", save, "One per line. city = customer.city keeps it for this flow as {{var.city}}; attr:City = customer.city puts it on the contact."), tryBtn, result,
        next("ok_next", "If it works"), next("error_next", "If it fails"));
    } else body.push(next());
  } else if (k === "handoff") body.push(fieldOf("Tell the customer", text("text", "A colleague will reply shortly.")), fieldOf("Note for your team", line("reason", "Why this chat needs a person")));
  else if (k === "agent") {
    const s = h("select", null, h("option", { value: "" }, "The default AI agent"), ctx.agents.map(a => h("option", { value: a.id }, a.name))); s.value = node.agent_id || "";
    s.onchange = () => { if (s.value) node.agent_id = s.value; else delete node.agent_id; changed(); };
    body.push(fieldOf("Which agent", s));
  } else if (k === "jump_flow") {
    const s = h("select", null, h("option", { value: "" }, "Choose a flow"), ctx.flows.filter(f => f.id !== ctx.flowId).map(f => h("option", { value: f.id }, f.name))); s.value = node.flow_id || "";
    s.onchange = () => setter("flow_id")(s.value); body.push(fieldOf("Continue in", s));
  } else if (k === "end") body.push(h("p", { class: "mute small" }, "The flow finishes here."));
  else if (k === "media") {
    const kind = h("select", null, Object.entries(MEDIA_NAMES).map(([a, b]) => h("option", { value: a }, b))); kind.value = node.kind || "image";
    const fileLabel = h("span", { class: "grow small" }, node.asset_id ? "File " + node.asset_id : "Choose a file from your Media Library");
    if (node.asset_id) api("media/list").then(r => { const a = (r.assets || []).find(x => x.id === node.asset_id); if (a) fileLabel.textContent = a.name || a.file_name || a.id; }).catch(() => {});
    const cap = fieldOf("Words under it", text("caption", "Words under the file (optional)", 2), "{{first_name}} and the other blanks are filled in. A voice note cannot have words.");
    cap.hidden = node.kind === "audio";
    kind.onchange = () => { node.kind = kind.value; if (node.kind === "audio") delete node.caption; cap.hidden = node.kind === "audio"; changed(); };
    body.push(fieldOf("What kind of file", kind), fieldOf("The file", h("div", { class: "row" }, fileLabel, btn("Choose…", async () => {
      const a = await pickMedia(); if (!a) return;
      node.asset_id = a.id; fileLabel.textContent = a.name || a.file_name || a.id;
      if (MEDIA_NAMES[a.kind] && a.kind !== node.kind) { node.kind = a.kind; kind.value = a.kind; cap.hidden = a.kind === "audio"; }
      changed();
    }, "small")), "Pictures up to 5 MB; videos, voice notes and documents up to 16 MB."), cap, next());
  } else if (k === "location_request") body.push(fieldOf("What to ask", text("text", "Please share your location so we can find the nearest branch."),
      "WhatsApp shows a Send location button under it. The pin is kept for the next steps as {{var.location_lat}} and {{var.location_lng}}."),
    next("next", "When they share it"), next("fallback_next", "If they write something else"), ...timeout());
  else if (k === "send_location") {
    const num = v => { const x = String(v).trim(); return /^-?\d{1,3}(\.\d+)?$/.test(x) ? Number(x) : null; };
    const lat = h("input", { value: node.latitude ?? "", placeholder: "Latitude, e.g. 22.3072" }), lng = h("input", { value: node.longitude ?? "", placeholder: "Longitude, e.g. 73.1812" });
    lat.oninput = () => { const m = lat.value.match(/(-?\d{1,3}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)/); if (m) { lat.value = m[1]; lng.value = m[2]; } node.latitude = num(lat.value); node.longitude = num(lng.value); changed(); };
    lng.oninput = () => { node.longitude = num(lng.value); changed(); };
    body.push(fieldOf("Where", h("div", { class: "row", style: "flex-wrap:nowrap" }, lat, lng), "In Google Maps, right-click a place and click the numbers to copy them. Paste both here and they are split for you."),
      fieldOf("Name of the place", line("name", "Our showroom")), fieldOf("Address", line("address", "12 Alkapuri Road, Vadodara")), next());
  } else if (k === "capi_event") {
    const ev = h("select", null, CAPI_EVENTS.map(e => h("option", { value: e }, e))); ev.value = node.event || "Lead"; ev.onchange = () => setter("event")(ev.value);
    const val = h("input", { value: node.value ?? "", placeholder: "Worth (optional), e.g. 25000 or {{var.amount}}", oninput: e => { if (e.target.value.trim()) node.value = e.target.value.trim(); else delete node.value; changed(); } });
    const cur = h("input", { value: node.currency || "INR", maxlength: 3, style: "width:80px", oninput: e => { if (e.target.value.trim()) node.currency = e.target.value.trim().toUpperCase(); else delete node.currency; changed(); } });
    body.push(fieldOf("What happened", ev, "Meta only credits it to an ad when the customer came from that ad's click. Anyone else is left alone."),
      fieldOf("Worth", h("div", { class: "row", style: "flex-wrap:nowrap" }, val, cur), "A number or a {{var.name}} the flow saved, and a three-letter currency like INR."), next());
  } else if (k === "send_products") {
    const mode = h("select", null, [["product", "One product"], ["products", "A list of products"], ["catalog", "The whole catalogue"]].map(([a, b]) => h("option", { value: a }, b))); mode.value = node.mode || "catalog";
    const one = h("select", null, h("option", { value: "" }, "Choose a product"), ctx.products.map(p => h("option", { value: p.retailer_id }, p.name)));
    if (node.retailer_id && !ctx.products.some(p => p.retailer_id === node.retailer_id)) one.append(h("option", { value: node.retailer_id }, node.retailer_id));
    one.value = node.retailer_id || ""; one.onchange = () => setter("retailer_id")(one.value);
    const many = h("textarea", { rows: 3, placeholder: "wall-6\ngate-1", oninput: e => { node.retailer_ids = e.target.value.split("\n").map(s => s.trim()).filter(Boolean); changed(); } }, (node.retailer_ids || []).join("\n"));
    const f1 = fieldOf("Which product", one), f2 = fieldOf("Which products", many, "One product code per line (up to 30). Codes are shown on each product in the Shop tab.");
    const shown = () => { f1.hidden = mode.value !== "product"; f2.hidden = mode.value !== "products"; };
    mode.onchange = () => { node.mode = mode.value; shown(); changed(); }; shown();
    body.push(fieldOf("What to show", mode), f1, f2, fieldOf("Words with it", text("text", "Have a look at these.", 2), "{{first_name}} and the other blanks are filled in."), next());
  } else if (k === "send_form") {
    const s = h("select", null, h("option", { value: "" }, "Choose a form"), ctx.forms.map(f => h("option", { value: f.id }, f.name)));
    if (node.form_id && !ctx.forms.some(f => f.id === node.form_id)) s.append(h("option", { value: node.form_id }, "A form that is not published"));
    s.value = node.form_id || ""; s.onchange = () => setter("form_id")(s.value);
    body.push(fieldOf("Which form", s, "Only published forms are listed. Make and publish forms in the Forms tab."), fieldOf("Words above the button", text("text", "Please fill in this short form.", 2)),
      fieldOf("Button words", line("button", "Open form")), next());
  } else if (k === "request_payment") body.push(h("p", { class: "mute small" }, "Asks the customer to pay the cart they just sent from your catalogue, with the way of paying you chose in the Shop tab."),
    fieldOf("If there is no cart", text("empty_text", "Send me your cart first and I will ask for payment.", 2), "What to say when the customer has not sent a cart. The flow carries on after it."), next());
  else body.push(h("p", { class: "mute small" }, "This step has no settings here."), next());
  const issues = (ctx.issues || {})[nid] || [];
  card.classList.toggle("bad", issues.some(i => i.severity === "error"));
  card.append(head, ...body, ...issues.map(i => h("div", { class: "small", style: `color:${i.severity === "error" ? "var(--err-ink, #b91c1c)" : "var(--warn-ink, #a16207)"}` }, "•  " + i.message)));
  return card;
}

// the menu of step kinds, grouped as the desktop's Add step menu
function addStepMenu(anchor, onPick) {
  document.querySelectorAll(".popmenu").forEach(n => n.remove());
  const r = anchor.getBoundingClientRect();
  const m = h("div", { class: "popmenu stepmenu", style: `left:${Math.min(r.left, innerWidth - 340)}px;top:${r.bottom + 4}px` },
    STEP_GROUPS.map(([g, kinds]) => h("div", null, h("div", { class: "sect" }, g), kinds.map(k => { const [, l, d] = STEP_INFO.find(x => x[0] === k);
      return h("button", { type: "button", onclick: () => { m.remove(); onPick(k); } }, h("b", null, l), h("small", { class: "mute" }, " — " + d)); }))));
  document.body.append(m);
  if (r.bottom + m.offsetHeight > innerHeight) m.style.top = Math.max(8, innerHeight - m.offsetHeight - 8) + "px";
  setTimeout(() => document.addEventListener("click", function off(e) { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off); } }), 0);
}

// "Link and QR code for this flow" (flow_link_dialog.py)
async function flowLinkDialog(keywords) {
  const word = h("select", null, (keywords || []).map(k => h("option", { value: k }, k))), number = h("select"), link = h("input", { readonly: true }), qrBox = h("div", { class: "qrbox" }), err = h("div");
  let svg = "";
  const rebuild = async () => {
    const d = number.value.replace(/\D/g, ""), w = word.value;
    if (!d || !w) { link.value = ""; qrBox.replaceChildren(); return; }
    if (d.length < 8 || d.length > 15) return err.replaceChildren(note("That number does not look right. Connect it in Connection first.", "bad"));
    link.value = "https://wa.me/" + d + "?text=" + encodeURIComponent(w);
    try { svg = (await api("local/qr", { text: link.value })).svg; qrBox.innerHTML = svg; err.replaceChildren(); } catch (e) { err.replaceChildren(note(e.message, "bad")); }
  };
  word.onchange = rebuild; number.onchange = rebuild;
  api("numbers/list").then(r => { const ns = r.numbers || [];
    number.replaceChildren(...ns.map(n => h("option", { value: n.display || "" }, n.display || "A WhatsApp number")));
    if (!ns.length) err.replaceChildren(note("No number is connected yet. Connect one in Connection.", "bad")); rebuild(); }).catch(e => err.replaceChildren(note(e.message, "bad")));
  await modal("Link and QR code for this flow", h("div", null, h("p", { class: "mute" }, "Whoever opens the link or scans the code starts a chat with your first message already typed."),
    h("label", { class: "f" }, h("span", null, "The word they send"), word, h("small", null, "The flow starts when this is the customer's first message.")),
    h("label", { class: "f" }, h("span", null, "Number"), number), h("label", { class: "f" }, h("span", null, "Link"), link),
    h("div", { class: "row" }, btn("Copy the link", () => navigator.clipboard.writeText(link.value).then(() => toast("Copied the link.")), "small"),
      btn("Save QR as picture", () => download("flow-" + (word.value || "link") + "-qr.svg", svg, "image/svg+xml"), "small")), qrBox, err), [["Done", null, "primary"]]);
}
