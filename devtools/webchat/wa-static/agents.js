// The AI agent editor as the desktop's agents_page.py and agent_*.py: seven sections (Business and voice, Skills, Knowledge,
// Actions, Settings, Try it, Results), a draft that saves itself, and Publish / Pause. "Fill from my website" drafts the profile
// (ai/agents/draft_profile); an action can be tried before it is saved (ai/actions/test).
"use strict";

const AG_KEYS = ["instructions", "handoff_words", "max_replies", "business_hours_only", "profile", "voice", "skills", "actions", "settings"];
const AG_EMPTY = { instructions: "", handoff_words: [], max_replies: 12, business_hours_only: false, profile: {}, voice: {}, skills: [], actions: [], settings: {} };
const AG_SECTIONS = [["business", "Business and voice"], ["skills", "Skills"], ["knowledge", "Knowledge"], ["actions", "Actions"], ["settings", "Settings"], ["train", "Try it"], ["results", "Results"]];
const AG_TONES = [["friendly", "Friendly"], ["professional", "Professional"], ["casual", "Casual"], ["formal", "Formal"], ["enthusiastic", "Enthusiastic"], ["empathetic", "Empathetic"]];
const AG_LENGTHS = [["short", "Short — one or two sentences"], ["medium", "Medium — three or four sentences"], ["detailed", "Detailed — a full answer"]];
const AG_LANGS = [["match", "Whatever the customer writes in"], ["english", "English"], ["hindi", "Hindi"], ["gujarati", "Gujarati"], ["marathi", "Marathi"], ["tamil", "Tamil"],
  ["telugu", "Telugu"], ["bengali", "Bengali"], ["kannada", "Kannada"], ["malayalam", "Malayalam"], ["punjabi", "Punjabi"], ["urdu", "Urdu"]];
const SKILL_KINDS = [["faq", "Answer questions", "Answer from what it knows."], ["support", "Help with a problem", "Take the details of a problem, then pass it on."],
  ["handoff", "Hand over to a person", "Know when a human should take over."], ["lead", "Qualify a lead", "Find out what they need and where."],
  ["booking", "Book an appointment", "Take a day and a time."], ["enquiry", "Take a bulk enquiry", "Product, quantity and city."],
  ["feedback", "Ask for feedback", "A rating and a comment."], ["custom", "Something else", "Describe your own."]];
const skillKindName = k => (SKILL_KINDS.find(x => x[0] === k) || [, k || ""])[1];
const detail = (name, label, required = true, description = "") => ({ name, label, description, required, attribute: "" });
function newSkill(kind) {
  const b = { kind, name: skillKindName(kind), enabled: true, when: "", instructions: "", variables: [], on_complete: { tag: "", handoff: false, reason: "" } };
  const set = o => Object.assign(b, o);
  if (kind === "faq") set({ when: "the customer asks about the business, its prices, timings or how things work", instructions: "Answer from what you know. If it is not there, say you will ask a colleague." });
  if (kind === "support") set({ when: "the customer has a problem with an order or a service", instructions: "Be sorry for the trouble, then find out exactly what went wrong.",
    variables: [detail("issue", "The problem", true, "what went wrong, in their words"), detail("order", "Order or bill number", false)], on_complete: { tag: "needs-support", handoff: true, reason: "a support request is ready for a person" } });
  if (kind === "handoff") set({ when: "the customer is upset, asks for a person, or raises a complaint or a refund", instructions: "Say a colleague will reply shortly, and hand the chat over." });
  if (kind === "lead") set({ when: "the customer wants a quote or wants to buy", instructions: "Ask one or two things at a time and keep it friendly.",
    variables: [detail("name", "Name"), detail("city", "City"), detail("requirement", "What they need", true, "the kind of work or product"), detail("budget", "Budget", false)], on_complete: { tag: "qualified-lead", handoff: true, reason: "a qualified lead is ready" } });
  if (kind === "booking") set({ when: "the customer wants a visit, a demo or an appointment", instructions: "Offer to note a day and time; a person will confirm it.",
    variables: [detail("name", "Name"), detail("day", "Preferred day"), detail("time", "Preferred time")], on_complete: { tag: "booking-request", handoff: true, reason: "a booking request needs confirming" } });
  if (kind === "enquiry") set({ when: "the customer asks for a large or repeat order", variables: [detail("product", "Product"), detail("quantity", "Quantity"), detail("city", "Delivery city")],
    on_complete: { tag: "bulk-enquiry", handoff: true, reason: "a bulk enquiry is ready" } });
  if (kind === "feedback") set({ when: "the customer is giving feedback, or it is time to ask for it", instructions: "Ask for a rating from 1 to 5, then an optional comment.",
    variables: [detail("rating", "Rating (1 to 5)"), detail("comment", "Comment", false)], on_complete: { tag: "gave-feedback", handoff: false, reason: "" } });
  return b;
}
const slugOf = t => String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 30);
const linesToHeaders = t => Object.fromEntries(String(t || "").split("\n").filter(l => l.includes(":")).map(l => [l.split(":")[0].trim(), l.slice(l.indexOf(":") + 1).trim()]));
const headersToLines = o => Object.entries(o || {}).map(([k, v]) => k + ": " + v).join("\n");
function liveWords(a) {
  const s = a.status || "draft", v = a.published_version || 0;
  if (s === "published") return a.unpublished_changes ? [`Live · v${v} · unpublished changes`, "warn"] : [`Live · v${v}`, "good"];
  return s === "paused" ? ["Paused", "warn"] : ["Draft — not live yet", ""];
}
const AGS = { section: "business" };

agentEditor = async function (body, id) {
  let agent;
  try { agent = (await api("ai/agents/get", { agent_id: id })).agent; } catch (e) { return body.replaceChildren(emptyState("!", "Couldn't open this agent", e.message, btn("← All agents", () => go("automations", { sub: "agents" })))); }
  const draft = Object.fromEntries(AG_KEYS.map(k => [k, JSON.parse(JSON.stringify(agent[k] ?? AG_EMPTY[k]))]));
  for (const k of ["profile", "voice", "settings"]) if (!draft[k] || typeof draft[k] !== "object") draft[k] = {};
  for (const k of ["skills", "actions", "handoff_words"]) if (!Array.isArray(draft[k])) draft[k] = [];
  let dirty = false, saving = null, timer = 0;
  const name = h("input", { value: agent.name || "", "aria-label": "Agent name", class: "agname" });
  const savedNote = h("span", { class: "mute small" });
  const statusPill = h("span"), noteBox = h("div");
  const say = (text, bad) => noteBox.replaceChildren(text ? note(text, bad ? "bad" : "good") : "");
  const onSwitch = h("input", { type: "checkbox", role: "switch", "aria-label": "On", checked: !!agent.enabled });
  const pauseBtn = btn("Pause", async () => {
    if (!await confirmIt("Pause this agent?", "Customers get no AI answers from this agent until you publish again.", "Pause")) return;
    try { await api("ai/agents/unpublish", { agent_id: id }); agent.status = "paused"; agent.unpublished_changes = true; say("Paused. Customers get no AI answers from this agent until you publish again."); drawHead(); }
    catch (e) { say(e.message, true); }
  }, "ghost");
  const publishBtn = btn("Publish", async () => {
    await saveNow();
    try { const r = await api("ai/agents/publish", { agent_id: id }); Object.assign(agent, r.agent || {}, { status: "published", unpublished_changes: false });
      if (r.version) agent.published_version = r.version; say(`Published as version ${agent.published_version || ""}. Customers meet it from now on.`); drawHead(); }
    catch (e) { say(e.message, true); }
  }, "primary");
  function drawHead() {
    const [w, tone] = liveWords(agent);
    statusPill.replaceChildren(pill(w, tone));
    pauseBtn.hidden = agent.status !== "published";
    publishBtn.textContent = agent.status === "published" ? "Publish changes" : "Publish";
  }
  onSwitch.onchange = async () => {
    await saveNow();
    try { await api("ai/agents/set_enabled", { agent_id: id, enabled: onSwitch.checked }); agent.enabled = onSwitch.checked; }
    catch (e) { onSwitch.checked = !onSwitch.checked; say(e.message, true); }
  };
  const changes = () => ({ ...JSON.parse(JSON.stringify(draft)), name: name.value.trim() || agent.name });
  async function saveNow() {
    clearTimeout(timer);
    if (saving) await saving;
    if (!dirty) return true;
    dirty = false; savedNote.textContent = "Saving…";
    saving = api("ai/agents/update", { agent_id: id, changes: changes() }).then(() => { savedNote.textContent = "Saved."; return true; })
      .catch(e => { dirty = true; savedNote.textContent = ""; say("Couldn't save — " + e.message, true); return false; });
    const ok = await saving; saving = null; return ok;
  }
  const edited = () => { dirty = true; agent.unpublished_changes = true; savedNote.textContent = "Unsaved changes…"; drawHead(); clearTimeout(timer); timer = setTimeout(saveNow, 1500); };
  name.oninput = edited;
  const nav = h("nav", { class: "agnav" }), pane = h("div", { class: "agpane" });
  const drawNav = () => nav.replaceChildren(...AG_SECTIONS.map(([k, l]) => h("button", { type: "button", class: k === AGS.section ? "cur" : "", onclick: async () => { await saveNow(); AGS.section = k; drawNav(); drawPane(); } }, l)));
  const card = (title, sub, ...kids) => h("div", { class: "card" }, h("h3", null, title), sub ? h("p", { class: "mute small" }, sub) : null, ...kids);
  const fieldOf = (label, input, hint) => h("label", { class: "f" }, h("span", null, label), input, hint ? h("small", null, hint) : null);
  const bind = (el, get, set) => { el.value = get() ?? ""; el.oninput = el.onchange = () => { set(el.value); edited(); }; return el; };
  const sel = (opts, cur) => { const s = h("select", null, opts.map(([v, l]) => h("option", { value: v }, l))); s.value = cur; return s; };

  // ── Business and voice ──
  function business() {
    const p = draft.profile, v = draft.voice;
    const biz = bind(h("input"), () => p.business_name, x => p.business_name = x.trim());
    const site = bind(h("input", { placeholder: "https://" }), () => p.website, x => p.website = x.trim());
    const desc = bind(h("textarea", { rows: 4, placeholder: "What you do, for whom, where, and how a customer starts." }), () => p.description, x => p.description = x.trim());
    const greet = bind(h("input", { placeholder: "Namaste! Welcome to Patel Constructions. How can we help?" }), () => p.greeting, x => p.greeting = x.trim());
    const rules = bind(h("textarea", { rows: 4, placeholder: "One rule per line, e.g. Never promise a date or a discount." }), () => (p.ground_rules || []).join("\n"),
      x => p.ground_rules = x.split("\n").map(s => s.trim()).filter(Boolean).slice(0, 10));
    const instr = bind(h("textarea", { rows: 4, maxlength: 4000, placeholder: "Anything else it should know about how to behave. E.g. We do not do plumbing." }), () => draft.instructions, x => draft.instructions = x);
    const profNote = h("div");
    const fill = btn("✦ Fill from my website", async () => {
      const url = site.value.trim();
      if (!/^https?:\/\//.test(url)) return profNote.replaceChildren(note("Write your website address first, starting with https://", "bad"));
      fill.disabled = true; profNote.replaceChildren(note("Reading your website…"));
      try {
        const r = await api("ai/agents/draft_profile", { url, _timeout: 120 }), d = r.profile || {};
        if (d.business_name) biz.value = p.business_name = d.business_name;
        if (d.description) desc.value = p.description = d.description;
        if (d.greeting) greet.value = p.greeting = d.greeting;
        if ((d.ground_rules || []).length) { p.ground_rules = d.ground_rules.slice(0, 10); rules.value = p.ground_rules.join("\n"); }
        edited(); profNote.replaceChildren(note("Drafted from your website. Read it, change what is not right, and it saves itself.", "good"));
      } catch (e) { profNote.replaceChildren(note(e.message, "bad")); }
      fill.disabled = false;
    }, "small");
    const tone = bind(sel(AG_TONES, v.tone || "friendly"), () => v.tone || "friendly", x => v.tone = x);
    const len = bind(sel(AG_LENGTHS, v.length || "short"), () => v.length || "short", x => v.length = x);
    const lang = bind(sel(AG_LANGS, v.language || "match"), () => v.language || "match", x => v.language = x);
    const isDefault = h("input", { type: "checkbox", checked: !!agent.is_default, onchange: async e => {
      try { await api("ai/agents/set_default", { agent_id: id, default: e.target.checked }); agent.is_default = e.target.checked; } catch (x) { e.target.checked = !e.target.checked; say(x.message, true); } } });
    const words = bind(h("input"), () => (draft.handoff_words || []).join(", "), x => draft.handoff_words = x.split(",").map(s => s.trim()).filter(Boolean));
    const max = bind(h("input", { type: "number", min: 1, max: 50, style: "width:90px" }), () => draft.max_replies || 12, x => draft.max_replies = Number(x) || 12);
    const closed = h("input", { type: "checkbox", checked: !!draft.business_hours_only, onchange: e => { draft.business_hours_only = e.target.checked; edited(); } });
    return [card("The business", "What the agent says about you. Keep it true: it will repeat this to your customers.",
        fieldOf("Business name", biz), fieldOf("Website", h("div", { class: "row", style: "flex-wrap:nowrap" }, site, fill), "Prism reads the page and drafts the rest of this card for you. You read it and change it before it is saved."), profNote,
        fieldOf("About the business", desc), fieldOf("Its first hello", greet, "Used when a new customer just says hello."),
        fieldOf("Ground rules", rules, "Things it must never do or say. Up to 10, one per line."),
        fieldOf("Other instructions", instr, "Up to 4000 characters. It always answers only from this and what you teach it.")),
      card("Voice", "How it sounds. The same words come out warmer or crisper.", h("div", { class: "row" }, fieldOf("Tone", tone), fieldOf("Answer length", len)), fieldOf("Language it answers in", lang)),
      card("Behaviour", "", h("label", { class: "check" }, isDefault, "Answer chats that no flow takes"),
        fieldOf("Hand over when the customer says", words, "Words that mean they want a person, separated by commas."),
        fieldOf("Replies in one chat before asking your team", max), h("label", { class: "check" }, closed, "Only answer when we are closed"))];
  }

  // ── Skills ──
  async function skillDialog(s, isNew) {
    const rows = h("div"), entries = [];
    const addRow = v => {
      const label = h("input", { value: v.label || "", placeholder: "What to ask, e.g. City" }), attr = h("input", { value: v.attribute || "", placeholder: "Saved on the contact as…" });
      const req = h("input", { type: "checkbox", checked: v.required !== false });
      const e = { label, attr, req, name: v.name || "", description: v.description || "" };
      const row = h("div", { class: "row detrow" }, label, attr, h("label", { class: "check", style: "margin:0" }, req, "Needed"), btn("✕", () => { row.remove(); entries.splice(entries.indexOf(e), 1); }, "ghost small"));
      entries.push(e); rows.append(row);
    };
    (s.variables || []).forEach(addRow);
    const oc = s.on_complete || {};
    const f = { name: h("input", { value: s.name || "" }), when: h("input", { value: s.when || "", placeholder: "the customer wants a quote" }),
      instr: h("textarea", { rows: 3, placeholder: "What it should do or say, in a sentence or two." }, s.instructions || ""),
      tag: h("input", { value: oc.tag || "", placeholder: "e.g. qualified-lead" }), handoff: h("input", { type: "checkbox", checked: !!oc.handoff }), reason: h("input", { value: oc.reason || "", placeholder: "Note for your team" }) };
    const err = h("div");
    return modal(isNew ? "New skill" : "Change this skill", h("div", null, h("p", { class: "mute" }, "Say when the agent uses it and what it should do. It may also collect details."),
      fieldOf("Name", f.name), fieldOf("Use it when", f.when, "Finish the sentence: the agent uses this skill when…"), fieldOf("What to do", f.instr),
      h("div", { class: "sect" }, "Details to collect"), h("p", { class: "mute small" }, "The agent asks for these in the chat, one or two at a time, and keeps each one on the contact under the name you choose."),
      rows, btn("+ Add a detail", () => addRow({}), "ghost small"),
      h("div", { class: "sect" }, "When every needed detail is in"), fieldOf("Tag the contact", f.tag), h("label", { class: "check" }, f.handoff, "Then hand the chat to a person"), fieldOf("Note for your team", f.reason), err),
      [["Cancel", null], ["Save skill", () => {
        if (!f.name.value.trim()) { err.replaceChildren(note("Give the skill a name.", "bad")); return undefined; }
        const names = new Set(), vars = [];
        for (const e of entries) {
          const label = e.label.value.trim(); if (!label) continue;
          let nm = e.name || slugOf(label) || "detail", base = nm, n = 2; while (names.has(nm)) nm = base.slice(0, 26) + "_" + n++; names.add(nm);
          vars.push({ name: nm, label, description: e.description, required: e.req.checked, attribute: e.attr.value.trim().replace(/[^A-Za-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) });
        }
        return { ...s, name: f.name.value.trim(), when: f.when.value.trim(), instructions: f.instr.value.trim(), variables: vars, on_complete: { tag: f.tag.value.trim(), handoff: f.handoff.checked, reason: f.reason.value.trim() } };
      }, "primary"]]);
  }
  function skills() {
    const list = h("div");
    const draw = () => list.replaceChildren(...(draft.skills.length ? draft.skills.map(s => {
      const oc = s.on_complete || {}, after = [oc.tag ? `tags “${oc.tag}”` : "", oc.handoff ? "hands the chat to a person" : ""].filter(Boolean);
      return h("div", { class: "card skillrow" }, h("div", { class: "row" }, h("b", { class: "grow" }, s.name), pill(skillKindName(s.kind)),
          h("input", { type: "checkbox", role: "switch", title: "On or off", checked: s.enabled !== false, onchange: e => { s.enabled = e.target.checked; edited(); } }),
          btn("Change", async () => { const v = await skillDialog(s, false); if (v) { Object.assign(s, v); edited(); draw(); } }, "ghost small"),
          btn("Delete", async () => { if (await confirmIt("Delete skill", `Delete “${s.name}”?`, "Delete", "danger")) { draft.skills.splice(draft.skills.indexOf(s), 1); edited(); draw(); } }, "ghost small danger")),
        s.when ? h("div", { class: "small" }, "Used when " + s.when) : null,
        (s.variables || []).length ? h("div", { class: "small mute" }, "Collects: " + s.variables.map(v => v.label || v.name).join(", ")) : null,
        after.length && (s.variables || []).length ? h("div", { class: "small mute" }, "When complete it " + after.join(" and ")) : null);
    }) : [h("p", { class: "mute" }, "No skills yet. Without any, it just answers questions from what it knows.")]));
    draw();
    const add = btn("+ Add a skill", e => popMenu(e.currentTarget, SKILL_KINDS.map(([k, l, d]) => [l + " — " + d, async () => {
      const v = await skillDialog(newSkill(k), true); if (v) { draft.skills.push(v); edited(); draw(); } }])), "primary");
    return [card("Skills", "The jobs the agent knows how to do. A skill can ask the customer for details and keep them on the contact.", list, add)];
  }

  // ── Knowledge ──
  function knowledge() {
    const list = h("div", null, loading()); let poll = 0;
    const stateWords = d => ({ ready: ["Ready", "good"], processing: ["Reading…", "info"], failed: ["Couldn't read", "bad"] })[d.status || "ready"] || [d.status, ""];
    const kindW = k => ({ text: "Text", faq: "Q & A", url: "Web page", file: "File" })[k] || k || "";
    async function load() {
      let docs; try { docs = (await api("ai/knowledge/list", { agent_id: id })).knowledge || []; } catch (e) { return list.replaceChildren(note(e.message, "bad")); }
      if (!list.isConnected && poll) return;
      list.replaceChildren(...(docs.length ? docs.map(d => { const [w, t] = stateWords(d);
        return h("div", { class: "row kbrow" }, h("div", { class: "grow" }, h("b", null, d.title || ""), d.source && d.kind === "url" ? h("div", { class: "mute small" }, d.source) : null),
          pill(kindW(d.kind)), h("span", { title: d.error || "" }, pill(w, t)),
          d.chunks && d.embedded === d.chunks ? h("span", { title: "A customer who words a question differently from this note can still be answered from it." }, pill("Found by meaning")) : null,
          h("span", { class: "mute small" }, Number(d.characters || 0).toLocaleString() + " characters"),
          d.kind === "url" && d.status !== "processing" ? btn("Read again", async () => { if (await act("ai/knowledge/refresh", { knowledge_id: d.id }, "Reading it again.")) load(); }, "ghost small") : null,
          btn("Forget", async () => { if (await confirmIt("Forget this", `Make the agent forget “${d.title}”?`, "Forget", "danger") && await act("ai/knowledge/delete", { knowledge_id: d.id })) load(); }, "ghost small danger"));
      }) : [h("p", { class: "mute" }, "It has not been taught anything yet.")]));
      clearTimeout(poll);
      if (docs.some(d => d.status === "processing")) poll = setTimeout(() => list.isConnected && load(), 4000);
    }
    const teach = async mode => {
      const titles = { text: "Write what it should know", faq: "A question and its answer", url: "Read a web page", site: "Read a whole website", file: "Teach it from a file" };
      const fields = { text: [{ key: "title", label: "Title", placeholder: "A short title, e.g. Delivery" }, { key: "body", label: "What it should know", type: "textarea", rows: 8, required: true, placeholder: "Paste or write it here — prices, timings, how you work, what you do not do…" }],
        faq: [{ key: "question", label: "Question", required: true, placeholder: "The question a customer asks" }, { key: "answer", label: "Answer", type: "textarea", required: true, placeholder: "The answer you want given" }],
        url: [{ key: "url", label: "Web address", required: true, hint: "Only the one page is read, not the whole site. It must start with https://" }, { key: "title", label: "Title (optional)" }],
        site: [{ key: "url", label: "Website", required: true, hint: "Start with its front page. Prism reads that page and the pages it links to on the same site." }, { key: "max_pages", label: "Read at most this many pages", type: "number", value: 20, min: 1, max: 50 }],
        file: [{ key: "file", label: "File", type: "file", accept: ".txt,.md,.csv,.docx,.pdf", required: true, hint: "Text, Markdown, CSV, Word and PDF files up to 6 MB." }, { key: "title", label: "Title" }] }[mode];
      const v = await form(titles[mode], fields, "Teach it", async x => {
        if (mode === "faq") return api("ai/knowledge/add_faq", { agent_id: id, question: x.question, answer: x.answer });
        if (mode === "url") return api("ai/knowledge/add_url", { agent_id: id, url: x.url, title: x.title });
        if (mode === "site") return api("ai/knowledge/add_site", { agent_id: id, url: x.url, max_pages: x.max_pages || 20 });
        if (mode === "file") {
          if (x.file.size > 6 * 1048576) return "That file is larger than 6 MB. Split it, or paste the part that matters.";
          const r = await api("local/read_document", { name: x.file.name, data: await fileB64(x.file) });
          return api("ai/knowledge/add_text", { agent_id: id, title: x.title || x.file.name, body: r.text, kind: "file", source: x.file.name });
        }
        return api("ai/knowledge/add_text", { agent_id: id, title: x.title, body: x.body, kind: "text", source: "" });
      }, "The agent answers from this. Keep it true and current.");
      if (v) { toast(mode === "site" ? "Reading the website. Its pages appear below as they are read." : "Learned."); load(); }
    };
    load();
    return [card("What it knows", "Everything it says comes from here, so add what customers ask about.", list,
      h("div", { class: "row" }, ...[["text", "Write text"], ["faq", "Question and answer"], ["url", "Web page"], ["site", "Whole website"], ["file", "File"]].map(([m, l]) => btn(l, () => teach(m), "small"))))];
  }

  // ── Actions ──
  async function actionDialog(a, isNew) {
    const f = { name: h("input", { value: a.name || "", placeholder: "Order status" }), description: h("input", { value: a.description || "", placeholder: "Look up where an order is, from its number" }),
      method: sel([["GET", "GET"], ["POST", "POST"]], a.method || "GET"), url: h("input", { value: a.url || "https://", placeholder: "https://…/orders/{{order}}" }),
      headers: h("textarea", { rows: 2, placeholder: "Authorization: Bearer …" }, headersToLines(a.headers)), body: h("textarea", { rows: 3, placeholder: '{"order": "{{order}}", "who": "{{name}}"}' }, a.body || ""),
      path: h("input", { value: a.response_path || "", placeholder: "order.status" }) };
    const params = h("div"), pe = [], tryBox = h("div"), tryVals = {}, result = h("div", { class: "small" }), err = h("div");
    const drawTry = () => { const ps = value().parameters; tryBox.replaceChildren(...ps.map(p => { tryVals[p.name] = tryVals[p.name] || h("input", { placeholder: "A value for " + p.name }); return fieldOf(p.name, tryVals[p.name]); })); };
    const addP = p => {
      const n = h("input", { value: p.name || "", placeholder: "order", oninput: drawTry }), about = h("input", { value: p.description || "", placeholder: "the order number the customer gave" });
      const need = h("input", { type: "checkbox", checked: p.required !== false }), e = { n, about, need };
      const row = h("div", { class: "row detrow" }, n, about, h("label", { class: "check", style: "margin:0" }, need, "Needed"), btn("✕", () => { row.remove(); pe.splice(pe.indexOf(e), 1); drawTry(); }, "ghost small"));
      pe.push(e); params.append(row); drawTry();
    };
    function value() {
      return { ...a, name: f.name.value.trim(), description: f.description.value.trim(), method: f.method.value, url: f.url.value.trim(), headers: linesToHeaders(f.headers.value), body: f.body.value.trim(),
        response_path: f.path.value.trim(), parameters: pe.filter(e => e.n.value.trim()).map(e => ({ name: e.n.value.trim(), description: e.about.value.trim(), required: e.need.checked })), enabled: a.enabled !== false };
    }
    (a.parameters || []).forEach(addP); drawTry();
    const find = btn("Find them in the address", () => {
      const have = new Set(pe.map(e => e.n.value.trim()));
      for (const m of `${f.url.value} ${f.body.value}`.matchAll(/\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g)) if (!["name", "mobile"].includes(m[1]) && !have.has(m[1])) { have.add(m[1]); addP({ name: m[1], required: true }); }
    }, "ghost small");
    const tryBtn = btn("Make this call now", async () => {
      tryBtn.disabled = true; result.textContent = "Calling…";
      try {
        const r = await api("ai/actions/test", { action: value(), args: Object.fromEntries(Object.entries(tryVals).map(([k, w]) => [k, w.value])), agent_id: id });
        result.textContent = r.error ? "It did not work: " + r.error : `It answered ${r.status}.` + (r.text || r.body ? " " + String(r.text || r.body).slice(0, 300) : "");
      } catch (e) { result.textContent = e.message; }
      tryBtn.disabled = false;
    }, "small");
    return modal(isNew ? "New action" : "Change this action", h("div", null, h("p", { class: "mute" }, "An address of yours the agent may call."),
      fieldOf("Name", f.name), fieldOf("What it is for", f.description, "The agent reads this to decide when to use it."),
      fieldOf("Call this address", h("div", { class: "row", style: "flex-wrap:nowrap" }, f.method, f.url), "Write the details it needs in double braces, like {{order}}. {{name}} and {{mobile}} are the customer's own."),
      fieldOf("Headers", f.headers, "One per line. Stored safely and shown hidden once saved."), fieldOf("What to send (POST)", f.body),
      fieldOf("Use only this part of the answer", f.path, "Optional. If the answer is JSON, name the part the agent should read, like order.status."),
      h("div", { class: "sect" }, "Details the agent must have first"), params, h("div", { class: "row" }, btn("+ Add a detail", () => addP({}), "ghost small"), find),
      h("div", { class: "sect" }, "Try it"), tryBox, tryBtn, result, err),
      [["Cancel", null], ["Save action", () => {
        const v = value();
        if (!v.name || !v.description) { err.replaceChildren(note("Give the action a name and say what it is for.", "bad")); return undefined; }
        if (!/^https:\/\//.test(v.url)) { err.replaceChildren(note("The address must start with https://", "bad")); return undefined; }
        return v;
      }, "primary"]]);
  }
  function actions() {
    const list = h("div");
    const draw = () => list.replaceChildren(...(draft.actions.length ? draft.actions.map(a => h("div", { class: "card skillrow" },
      h("div", { class: "row" }, h("b", { class: "grow" }, a.name), pill(a.method || "GET"),
        h("input", { type: "checkbox", role: "switch", title: "On or off", checked: a.enabled !== false, onchange: e => { a.enabled = e.target.checked; edited(); } }),
        btn("Change", async () => { const v = await actionDialog(a, false); if (v) { Object.assign(a, v); edited(); draw(); } }, "ghost small"),
        btn("Delete", async () => { if (await confirmIt("Delete action", `Delete “${a.name}”?`, "Delete", "danger")) { draft.actions.splice(draft.actions.indexOf(a), 1); edited(); draw(); } }, "ghost small danger")),
      h("div", { class: "small" }, a.description || ""), h("div", { class: "small mute" }, a.url || ""),
      (a.method || "GET") !== "GET" ? h("div", { class: "small", style: "color:var(--warn-ink, #a16207)" }, "This one changes something, so it is not run when you try the agent out.") : null)) :
      [h("p", { class: "mute" }, "No actions yet.")]));
    draw();
    return [card("Actions", "Addresses of yours the agent may call — to look an order up, check a slot, make a booking. It never calls anything you did not add here.", list,
      btn("+ Add an action", async () => { const v = await actionDialog({ name: "", description: "", method: "GET", url: "https://", headers: {}, body: "", parameters: [], response_path: "", enabled: true }, true);
        if (v) { draft.actions.push(v); edited(); draw(); } }, "primary"))];
  }

  // ── Settings ──
  function settings() {
    const s = draft.settings, hook = s.handoff_webhook || {};
    const fb = bind(h("textarea", { rows: 2, placeholder: "Sorry, I can't help with that here. A person from our team will reply shortly." }), () => s.fallback_text, x => s.fallback_text = x.trim());
    const hm = bind(h("textarea", { rows: 2, placeholder: "Let me bring in a colleague who can help with this. They will reply here shortly." }), () => s.handoff_message, x => s.handoff_message = x.trim());
    const hu = h("input", { value: hook.url || "", placeholder: "https://" }), hh = h("textarea", { rows: 2, placeholder: "X-Key: …" }, headersToLines(hook.headers));
    const hookSet = () => { const u = hu.value.trim(); s.handoff_webhook = u ? { url: u, headers: linesToHeaders(hh.value) } : null; edited(); };
    hu.oninput = hookSet; hh.oninput = hookSet;
    const testsNote = h("div"), tests = [0, 1, 2].map(i => h("input", { value: (s.test_numbers || [])[i] || "", placeholder: "A phone number with its country code, e.g. 919876543210" }));
    const testsSet = () => {
      const nums = tests.map(t => t.value.replace(/\D/g, "")).filter(Boolean);
      if (tests.some(t => t.value.trim() && !/^\d{10,15}$/.test(t.value.replace(/\D/g, "")))) testsNote.replaceChildren(note("A test number is a full phone number with its country code.", "bad"));
      else testsNote.replaceChildren();
      s.test_numbers = nums.slice(0, 3); edited();
    };
    tests.forEach(t => t.oninput = testsSet);
    const numsBox = h("div", null, loading());
    api("numbers/list").then(r => { const ns = r.numbers || [], on = new Set(s.numbers || []);
      numsBox.replaceChildren(...(ns.length ? ns.map(n => h("label", { class: "check" }, h("input", { type: "checkbox", checked: on.has(n.id), onchange: e => {
        const set = new Set(s.numbers || []); e.target.checked ? set.add(n.id) : set.delete(n.id); s.numbers = [...set]; edited(); } }), n.display || n.id)) : [h("p", { class: "mute" }, "No number is connected yet.")])); })
      .catch(e => numsBox.replaceChildren(note(e.message, "bad")));
    return [card("When it cannot help", "In your own words, so a customer never sees a stock sentence.",
        fieldOf("Fallback message", fb, "Said when it cannot answer, cannot read a picture or a voice note, or the AI service is down. Then the chat goes to your team."),
        fieldOf("Hand-over message", hm, "Said when a customer asks for a person, or the agent decides one is needed.")),
      card("Tell your system about hand-overs", "Each time the agent passes a chat to a person, Prism posts the details to this address. Part of the Premium plan's webhooks.",
        fieldOf("Address", hu, "Leave empty to turn it off. It must start with https://"), fieldOf("Headers", hh, "One per line, e.g. a key your system checks. Stored safely and shown hidden once saved.")),
      card("Test numbers", "Phones that talk to the draft you are editing, on real WhatsApp. Everyone else meets the published version.", ...tests, testsNote),
      card("Which numbers it answers on", "If you tick none, it answers on every WhatsApp number you have.", numsBox)];
  }

  // ── Try it ──
  const said = [];
  function train() {
    const tests = (draft.settings.test_numbers || []).length;
    const head = agent.status === "published" ? `You are talking to your draft. Customers meet version ${agent.published_version || 1} until you publish.`
      : agent.status === "paused" ? "You are talking to your draft. The agent is paused, so customers get no AI answers." : "You are talking to your draft. Customers meet nothing yet — publish when you are happy.";
    const tail = tests ? `${tests} test numbers can chat with the draft on WhatsApp.` : "Add test numbers in Settings to chat with the draft on a real phone.";
    const chat = h("div", { class: "msgs", style: "min-height:320px;border-radius:10px" });
    const bubble = (who, text, meta) => { chat.append(h("div", { class: "bubble " + (who === "customer" ? "in" : "out") }, text, meta ? h("div", { class: "small mute", style: "margin-top:4px" }, meta) : null)); chat.scrollTop = chat.scrollHeight; };
    said.forEach(m => bubble(m.from, m.text));
    const ask = h("input", { placeholder: "Ask it something a customer would", onkeydown: e => e.key === "Enter" && send() });
    const sendBtn = btn("Ask", () => send(), "primary");
    async function send() {
      const q = ask.value.trim(); if (!q) return;
      ask.value = ""; said.push({ from: "customer", text: q }); bubble("customer", q); sendBtn.disabled = true;
      if (!await saveNow()) { sendBtn.disabled = false; return; }
      try {
        const a = (await api("ai/test", { agent_id: id, messages: said, _timeout: 120 })).answer || {}, meta = [];
        if ((a.sources || []).length) meta.push("Used: " + a.sources.join(", "));
        if (a.collected && Object.keys(a.collected).length) meta.push("It would keep: " + Object.entries(a.collected).map(([k, v]) => k + " = " + v).join(", "));
        if (a.ran_action) meta.push(a.ran_action.ran ? `It called “${a.ran_action.name}”.` : `It would call “${a.ran_action.name}” (not run here).`);
        if (a.handoff) meta.push("It would hand this chat to your team — " + (a.reason || "it asked for a person"));
        said.push({ from: "bot", text: a.reply || "" }); bubble("bot", a.reply || "…", meta.join("  ·  "));
      } catch (e) { bubble("bot", "[" + e.message + "]"); }
      sendBtn.disabled = false;
    }
    return [card("Try it", head + " " + tail, chat, h("div", { class: "row", style: "margin-top:8px;flex-wrap:nowrap" }, ask, sendBtn, btn("Start again", () => { said.length = 0; drawPane(); }, "ghost")))];
  }
  function drawPane() {
    if (AGS.section === "results") { pane.replaceChildren(loading()); return agentResults(id, pane); }
    pane.replaceChildren(...({ business, skills, knowledge, actions, settings, train }[AGS.section] || business)());
  }
  drawHead(); drawNav(); drawPane();
  body.replaceChildren(h("div", { class: "bar" }, btn("← All agents", async () => { await saveNow(); go("automations", { sub: "agents" }); }, "small"), name, statusPill, h("span", { class: "grow" }),
      savedNote, h("label", { class: "check", style: "margin:0" }, onSwitch, "On"), pauseBtn, publishBtn,
      btn("Delete", async () => { if (await confirmIt("Delete agent", `Delete “${agent.name}” and everything it was taught? This can't be undone.`, "Delete", "danger") && await act("ai/agents/delete", { agent_id: id }, "Deleted.")) go("automations", { sub: "agents" }); }, "ghost danger")),
    noteBox, h("div", { class: "agent2" }, nav, pane));
};

