// Inbox · Contacts · Templates · Campaigns — the same screens and the same service calls as the desktop add-on.
"use strict";

// ═════════════════════════════ Inbox ═════════════════════════════
const INBOX_STATES = [["", "All"], ["requesting", "Needs a person"], ["mine", "Mine"], ["unassigned", "Unassigned"], ["bot", "With the bot"],
                      ["intervened", "Taken over"], ["closed", "Resolved"]];
const inboxState = { view: "live", state: "", search: "", cid: null, agents: [], me: null, canned: [] };

PAGES.inbox = {
  title: "Inbox",
  async render(root, args) {
    if (args.conversation_id) inboxState.cid = args.conversation_id;
    const list = h("div", { class: "list" }, loading()), thread = h("div"), side = h("div");
    const search = h("input", { type: "search", placeholder: "Search name, number or words", value: inboxState.search });
    let t = 0;
    search.oninput = () => { clearTimeout(t); t = setTimeout(() => { inboxState.search = search.value.trim(); loadList(); }, 300); };
    const stateBox = h("div");
    const drawChips = () => stateBox.replaceChildren(
      chips([["live", "Live"], ["history", "History"]], inboxState.view, v => { inboxState.view = v; drawChips(); loadList(); }),
      h("select", { onchange: e => { inboxState.state = e.target.value; loadList(); } },
        INBOX_STATES.map(([v, l]) => h("option", { value: v, selected: v === inboxState.state }, l))));
    drawChips();
    root.replaceChildren(h("div", { class: "inbox" },
      h("div", null, h("div", { class: "pane-head", style: "flex-direction:column;align-items:stretch" }, stateBox, search), list),
      thread, side));

    try { const a = await api("inbox/agents/list"); inboxState.agents = a.agents || []; inboxState.me = a.me; } catch (e) { /* only transfer needs it */ }
    try { inboxState.canned = (await api("inbox/canned/list")).canned || []; } catch (e) { /* quick replies are optional */ }

    async function loadList(silent) {
      if (!silent) list.replaceChildren(loading());
      const data = { window: inboxState.view, limit: 100 };
      if (inboxState.state) data.state = inboxState.state;
      if (inboxState.search) data.search = inboxState.search;
      try {
        const rows = (await api("inbox/threads", data)).conversations || [];
        list.replaceChildren(...(rows.length ? rows.map(c => h("div", { class: "conv" + (c.id === inboxState.cid ? " cur" : ""), onclick: () => openThread(c.id) },
          h("div", { class: "row" }, h("b", { class: "grow" }, c.contact_name || phone(c.contact_phone)), h("span", { class: "small faint" }, when(c.last_active_at))),
          h("div", { class: "last" }, (c.last_direction === "out" ? "You: " : "") + (c.last_text || "[" + (c.last_type || "message") + "]")),
          h("div", { class: "row", style: "margin-top:3px" }, status(c.status), c.assignee_name ? pill(c.assignee_name) : null,
            c.window_open ? null : pill("24h window closed", "warn"), ...(c.tags || []).slice(0, 2).map(x => pill(x))))) :
          [empty(inboxState.view === "live" ? "No chat in the last 24 hours." : "No chats match.")]));
        if (!inboxState.cid && rows.length) openThread(rows[0].id);
      } catch (e) { list.replaceChildren(note(e.message, "bad")); }
    }

    async function openThread(cid, silent) {
      inboxState.cid = cid;
      list.querySelectorAll(".conv").forEach(n => n.classList.remove("cur"));
      if (!silent) thread.replaceChildren(loading());
      let r, notes = [];
      try { r = await api("inbox/thread", { conversation_id: cid, limit: 300 }); } catch (e) { return thread.replaceChildren(note(e.message, "bad")); }
      try { notes = (await api("inbox/notes/list", { conversation_id: cid })).notes || []; } catch (e) { /* notes are optional */ }
      const c = r.conversation || {}, msgs = r.messages || [];
      const box = h("div", { class: "msgs" }, msgs.map(m => h("div", { class: "bubble " + (m.direction === "out" ? "out" : "in") },
        m.media ? h("div", { class: "mute small" }, "📎 " + (m.media.filename || m.msg_type)) : null,
        m.text || (m.media ? "" : "[" + (m.msg_type || "message") + "]"),
        h("small", null, (m.direction === "out" && m.sender ? m.sender + " · " : "") + when(m.created_at) + (m.status ? " · " + m.status : "") + (m.error ? " · failed" : "")))),
        notes.map(n => h("div", { class: "bubble note" }, "Note · " + (n.author || "") + ": " + (n.text || ""))));

      const text = h("textarea", { placeholder: c.window_open ? "Type a reply. Start with / for a quick reply." : "The 24-hour window is closed: send a template instead.",
                                   disabled: !c.window_open, rows: 2 });
      text.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
      text.addEventListener("input", () => {
        const m = text.value.match(/^\/(\w*)$/);
        hint.replaceChildren(...(m ? inboxState.canned.filter(q => q.shortcut.startsWith(m[1])).map(q =>
          btn("/" + q.shortcut, async () => { const x = await act("inbox/canned/expand", { shortcut: q.shortcut, contact_id: c.contact_id }); text.value = (x && x.text) || q.body; hint.replaceChildren(); text.focus(); }, "small")) : []));
      });
      const hint = h("div", { class: "row", style: "padding:0 10px" });
      async function send() {
        const words = text.value.trim();
        if (!words) return;
        text.disabled = true;
        const ok = await act("messages/send_text", { conversation_id: cid, text: words, client_ref: "web-" + Date.now() });
        text.disabled = false;
        if (ok) { text.value = ""; openThread(cid, true); loadList(true); }
      }
      const attach = h("input", { type: "file", hidden: true, onchange: async () => {
        const f = attach.files[0]; if (!f) return;
        if (f.size > 16e6) return toast("A file can be 16 MB at most.", true);
        const up = await act("media/upload", { filename: f.name, mime: f.type, data: await fileB64(f), _timeout: 120 });
        const asset = up && (up.asset || up);
        if (asset && asset.id && await act("messages/send_media", { conversation_id: cid, asset_id: asset.id, caption: text.value.trim() }, "Sent.")) {
          text.value = ""; openThread(cid, true);
        }
      } });

      const head = h("div", { class: "pane-head" }, h("b", { class: "grow" }, c.contact_name || phone(c.contact_phone)), status(c.status));
      const action = (label, route, data = {}, done) => btn(label, async () => { if (await act(route, { conversation_id: cid, ...data }, done)) { openThread(cid); loadList(true); } }, "small");
      if (["intervened", "human_takeover"].includes(c.status)) head.append(action("Hand back to the bot", "inbox/hand_back", {}, "The bot has this chat again."));
      else if (c.status !== "closed") head.append(action("Take over", "inbox/intervene", {}, "You have this chat."));
      if (c.status !== "closed") {
        head.append(btn("Transfer…", async () => {
          const v = await form("Transfer this chat", [{ key: "to", label: "To", type: "select", options: inboxState.agents.filter(a => a.active).map(a => [a.id, a.name + (a.available ? "" : " (away)")]) }], "Transfer");
          if (v && await act("inbox/transfer", { conversation_id: cid, to_agent_id: v.to }, "Transferred.")) { openThread(cid); loadList(true); }
        }, "small"), action("Resolve", "inbox/resolve", {}, "Resolved."));
      }
      thread.replaceChildren(head, box, hint, h("div", { class: "compose" },
        btn("📎", () => attach.click(), "small"), attach, text,
        btn("Template", () => sendTemplate({ id: c.contact_id, name: c.contact_name }, () => openThread(cid, true)), "small"),
        btn("Note", async () => {
          const v = await form("Private note", [{ key: "text", label: "Only your team sees this", type: "textarea", required: true }], "Add note");
          if (v && await act("inbox/notes/add", { conversation_id: cid, text: v.text }, "Note added.")) openThread(cid, true);
        }, "small"),
        btn("Send", send, "primary")));
      box.scrollTop = box.scrollHeight;
      contactSide(side, c.contact_id, () => openThread(cid, true));
    }

    await loadList();
    if (inboxState.cid) openThread(inboxState.cid);
    window.pollTimer = setInterval(() => { if (!document.hidden && current === "inbox") { loadList(true); if (inboxState.cid) openThread(inboxState.cid, true); } }, 15000);
  },
};

// the person on the right of a chat, and in Contacts
async function contactSide(root, contactId, changed) {
  if (!contactId) return root.replaceChildren(h("div", { class: "side" }, empty("No contact.")));
  root.replaceChildren(h("div", { class: "side" }, loading()));
  let k, journey = [];
  try { k = (await api("contacts/get", { contact_id: contactId })).contact; } catch (e) { return root.replaceChildren(h("div", { class: "side" }, note(e.message, "bad"))); }
  try { journey = (await api("contacts/journey", { contact_id: contactId })).journey || []; } catch (e) { /* history is optional */ }
  const redo = () => { contactSide(root, contactId, changed); if (changed) changed(); };
  root.replaceChildren(h("div", { class: "side" },
    h("h3", { style: "margin:0" }, k.name || phone(k.phone)), h("div", { class: "mute" }, phone(k.phone)), k.email ? h("div", { class: "mute small" }, k.email) : null,
    h("div", { class: "row", style: "margin-top:8px" }, k.opted_out ? pill("Opted out", "bad") : k.opted_in ? pill("Opted in", "good") : pill("No opt-in yet"),
      k.blocked ? pill("Blocked", "bad") : null, k.window_open ? pill("Window open", "good") : null),
    h("h4", null, "Tags"), h("div", { class: "row" }, (k.tags || []).map(t => pill(t)), btn("Edit", async () => {
      const v = await form("Tags", [{ key: "tags", label: "Tags, separated by commas", type: "tags", value: k.tags || [] }]);
      if (!v) return;
      const add = v.tags.filter(t => !(k.tags || []).includes(t)), remove = (k.tags || []).filter(t => !v.tags.includes(t));
      if (await act("contacts/tags/set", { contact_ids: [k.id], add, remove }, "Saved.")) redo();
    }, "small link")),
    h("h4", null, "Details"), Object.keys(k.attrs || {}).length ? h("div", null, Object.entries(k.attrs).map(([a, v]) => h("div", { class: "small" }, h("span", { class: "mute" }, a + ": "), String(v)))) : h("div", { class: "faint small" }, "None saved."),
    h("div", { class: "row", style: "margin-top:12px" },
      btn("Edit", () => editContact(k, redo), "small"),
      btn(k.opted_out ? "Mark opted in" : "Mark opted out", async () => { if (await act("contacts/consent", { contact_id: k.id, action: k.opted_out ? "opt_in" : "opt_out" }, "Saved.")) redo(); }, "small"),
      btn(k.blocked ? "Unblock" : "Block", async () => {
        if (!k.blocked && !await confirmIt("Block " + (k.name || "this person") + "?", "Blocked people are never messaged, by anyone, until you unblock them.", "Block", "danger")) return;
        if (await act("contacts/block", { contact_ids: [k.id], blocked: !k.blocked }, "Saved.")) redo();
      }, "small")),
    h("h4", null, "History"), journey.length ? journey.slice(0, 15).map(j => h("div", { class: "small" }, h("span", { class: "faint" }, when(j.at) + " · "),
      String(j.kind).replace(/_/g, " ") + (j.detail && (j.detail.campaign || j.detail.source) ? ": " + (j.detail.campaign || j.detail.source) : ""))) : h("div", { class: "faint small" }, "Nothing yet.")));
}

async function editContact(k, done) {
  let attrs = [];
  try { attrs = (await api("attributes/list")).attributes || []; } catch (e) { /* details are optional */ }
  const fields = [{ key: "name", label: "Name", value: k ? k.name : "" }, { key: "phone", label: "Mobile number", value: k ? k.phone : "", required: !k, hint: "With country code, e.g. 9198xxxxxxxx" },
    { key: "email", label: "Email", value: k ? k.email : "" }, ...(k ? [] : [{ key: "tags", label: "Tags", type: "tags" }]),
    ...attrs.filter(a => !a.global).map(a => ({ key: "attr:" + a.key, label: a.key, value: k && k.attrs ? k.attrs[a.key] ?? "" : "", type: a.type === "number" ? "number" : a.type === "date" ? "date" : "text" })),
    ...(k ? [] : [{ key: "attest_consent", label: "They agreed to get WhatsApp messages from us", type: "check" }, { key: "evidence", label: "Where they agreed", hint: "Kept as your record if anyone asks. Needed if you tick the box." }])];
  await form(k ? "Edit contact" : "Add a contact", fields, "Save", async v => {
    const attributes = {};
    for (const [key, val] of Object.entries(v)) if (key.startsWith("attr:") && val !== "" && val != null) attributes[key.slice(5)] = val;
    if (k) {
      const changes = { name: v.name, email: v.email, attributes };
      if (v.phone && v.phone !== k.phone) changes.phone = v.phone;
      await api("contacts/update", { contact_id: k.id, changes });
    } else {
      if (v.attest_consent && !v.evidence) return "Say where they agreed — it is kept as your record if anyone asks.";
      await api("contacts/create", { name: v.name, phone: v.phone, email: v.email, tags: v.tags, attributes, attest_consent: v.attest_consent, evidence: v.attest_consent ? v.evidence : "" });
    }
    toast("Saved."); if (done) done(); return true;
  });
}

// send one approved template to one person (the only way to write after the 24-hour window)
async function sendTemplate(contact, done) {
  const all = ((await api("templates/list")).templates || []).filter(t => t.status === "APPROVED");
  if (!all.length) return info("No approved template", "Make a template in the Templates tab and wait for Meta to approve it.");
  const pick = h("select", null, all.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
  const blanks = h("div"), preview = h("div", { class: "preview small" });
  const draw = () => {
    const t = all[pick.value], body = bodyText(t), n = varsOf(body);
    blanks.replaceChildren(...n.map(i => field({ key: "v" + i, label: "{{" + i + "}}", value: i === "1" && contact.name ? contact.name.split(" ")[0] : "" })),
      ...urlButtons(t).map(i => field({ key: "u" + i, label: "Link ending for button " + (Number(i) + 1) })));
    preview.textContent = body;
  };
  pick.onchange = draw; draw();
  await modal("Send a template to " + (contact.name || "this person"), h("div", null, h("label", { class: "f" }, h("span", null, "Template"), pick), blanks, h("label", { class: "f" }, h("span", null, "Preview"), preview)),
    [["Cancel", null], ["Send", async d => {
      const t = all[pick.value], get = k => (d.querySelector(`[name="${k}"]`) || {}).value || "";
      const r = await act("messages/send_template", { contact_id: contact.id, template_name: t.name, language: t.language || "en_US",
        body: varsOf(bodyText(t)).map(i => get("v" + i)), header: [], buttons: Object.fromEntries(urlButtons(t).map(i => [String(i), get("u" + i)])) }, "Sent.");
      if (r) { if (done) done(); return true; }
    }, "primary"]]);
}
const bodyText = t => ((t.components || []).find(c => c.type === "BODY") || {}).text || "";
const varsOf = text => [...new Set([...String(text).matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map(m => m[1]))];
const urlButtons = t => (((t.components || []).find(c => c.type === "BUTTONS") || {}).buttons || []).map((b, i) => b.type === "URL" && /\{\{/.test(b.url || "") ? i : -1).filter(i => i >= 0);

// ═════════════════════════════ Contacts ═════════════════════════════
const contactState = { chip: "all", search: "", sel: new Set(), offset: 0, view: "people" };
PAGES.contacts = {
  title: "Contacts",
  async render(root) {
    const flt = () => ({ in: { field: "opted_in", op: "is", value: true }, out: { field: "opted_out", op: "is", value: true }, blocked: { field: "blocked", op: "is", value: true } })[contactState.chip] || { all: [] };
    const body = h("div"), side = h("div", { class: "card", style: "min-height:200px" }, h("p", { class: "mute" }, "Click a person to see them here."));
    const search = h("input", { type: "search", placeholder: "Search name, number or email", value: contactState.search });
    let t = 0; search.oninput = () => { clearTimeout(t); t = setTimeout(() => { contactState.search = search.value.trim(); contactState.offset = 0; load(); }, 300); };
    const target = () => ({ contact_ids: [...contactState.sel] });
    const needSel = fn => () => contactState.sel.size ? fn() : toast("Tick at least one person first.", true);
    const top = h("div", null,
      chips([["people", "People"], ["segments", "Saved groups"], ["tags", "Tags"], ["imports", "Imports"]], contactState.view, v => { contactState.view = v; PAGES.contacts.render(root); }));
    if (contactState.view === "segments") return root.replaceChildren(top, await segmentsView());
    if (contactState.view === "tags") return root.replaceChildren(top, await tagsView());
    if (contactState.view === "imports") return root.replaceChildren(top, await importsView());
    root.replaceChildren(top,
      chips([["all", "All"], ["in", "Opted in"], ["out", "Opted out"], ["blocked", "Blocked"]], contactState.chip, v => { contactState.chip = v; contactState.offset = 0; PAGES.contacts.render(root); }),
      h("div", { class: "bar" }, search, h("span", { class: "grow" }),
        btn("Add contact", () => editContact(null, load), "primary"), btn("Import CSV", () => importContacts(load)),
        btn("Download CSV", async () => { const r = await act("contacts/export", { filter: flt() }); if (r) download("contacts.csv", r.csv || ""); }),
        btn("Tag…", needSel(async () => {
          const v = await form("Tag " + contactState.sel.size + " people", [{ key: "add", label: "Add these tags", type: "tags" }, { key: "remove", label: "Remove these tags", type: "tags" }]);
          if (v && await act("contacts/tags/set", { ...target(), add: v.add, remove: v.remove }, "Saved.")) load();
        })),
        btn("Block", needSel(async () => { if (await confirmIt("Block these people?", "Blocked people are never messaged, by anyone, until you unblock them.", "Block", "danger") && await act("contacts/block", { ...target(), blocked: true }, "Blocked.")) { contactState.sel.clear(); load(); } })),
        btn("Delete", needSel(async () => { if (await confirmIt("Delete " + contactState.sel.size + " people?", "Their chats and history go too. This cannot be undone.", "Delete", "danger") && await act("contacts/delete", target(), "Deleted.")) { contactState.sel.clear(); load(); } }), "danger")),
      h("div", { style: "display:grid;grid-template-columns:1fr 300px;gap:12px" }, body, side));

    async function load() {
      body.replaceChildren(loading());
      try {
        const r = await api("contacts/list", { filter: flt(), search: contactState.search, sort: "last_seen", direction: "desc", limit: 100, offset: contactState.offset });
        const rows = r.contacts || [];
        const all = h("input", { type: "checkbox", onchange: e => { rows.forEach(k => e.target.checked ? contactState.sel.add(k.id) : contactState.sel.delete(k.id)); load(); } });
        body.replaceChildren(
          table([[all, k => h("input", { type: "checkbox", checked: contactState.sel.has(k.id), onchange: e => { e.target.checked ? contactState.sel.add(k.id) : contactState.sel.delete(k.id); } })],
                 ["Name", k => h("div", null, h("b", null, k.name || "—"), k.company ? h("div", { class: "small mute" }, k.company) : null)],
                 ["Mobile", k => phone(k.phone)], ["Tags", k => h("div", { class: "row" }, (k.tags || []).map(t => pill(t)))],
                 ["Status", k => k.blocked ? pill("Blocked", "bad") : k.opted_out ? pill("Opted out", "bad") : k.opted_in ? pill("Opted in", "good") : pill("—")],
                 ["Last seen", k => when(k.last_seen)]], rows, k => contactSide(side, k.id, load)),
          h("div", { class: "row", style: "margin-top:8px" }, h("span", { class: "mute small grow" }, (r.total != null ? r.total + " people" : rows.length + " shown") + (contactState.sel.size ? " · " + contactState.sel.size + " ticked" : "")),
            contactState.offset ? btn("← Earlier", () => { contactState.offset = Math.max(0, contactState.offset - 100); load(); }, "small") : null,
            rows.length === 100 ? btn("More →", () => { contactState.offset += 100; load(); }, "small") : null));
      } catch (e) { body.replaceChildren(note(e.message, "bad")); }
    }
    load();
  },
};

const ROLE_OPTIONS = [["name", "Name"], ["mobile", "Mobile"], ["email", "Email"], ["tags", "Tags"], ["opt_in", "Opted in?"], ["source", "Source"], ["attr", "A detail (attribute)"], ["ignore", "Leave out"]];
function guessRole(head) {
  const x = head.trim().toLowerCase();
  if (/^(name|full name|contact name|customer name)$/.test(x)) return "name";
  if (/(mobile|phone|whatsapp|number|contact no)/.test(x)) return "mobile";
  if (/e-?mail/.test(x)) return "email";
  if (/^(tags?|labels?|groups?)$/.test(x)) return "tags";
  if (/opt.?in|consent/.test(x)) return "opt_in";
  if (/^source$/.test(x)) return "source";
  return x ? "attr" : "ignore";
}
async function importContacts(done) {
  const file = h("input", { type: "file", accept: ".csv,text/csv" }), cols = h("div");
  let text = "";
  file.onchange = async () => {
    text = await fileText(file.files[0]);
    const heads = (text.split(/\r?\n/)[0] || "").split(",").map(s => s.replace(/^"|"$/g, "").trim()).filter(Boolean);
    cols.replaceChildren(h("p", { class: "small mute" }, "What each column is:"), ...heads.map(hd => h("label", { class: "f" }, h("span", null, hd),
      h("select", { name: "role:" + hd }, ROLE_OPTIONS.map(([v, l]) => h("option", { value: v, selected: v === guessRole(hd) }, l))))));
  };
  const extra = [{ key: "tags", label: "Add these tags to everyone in the file", type: "tags" },
    { key: "attest_consent", label: "These people agreed to get WhatsApp messages from us", type: "check" }, { key: "evidence", label: "Where they agreed" }];
  await modal("Import contacts from a CSV", h("div", null, h("label", { class: "f" }, h("span", null, "CSV file"), file, h("small", null, "A Mobile column is needed. Name, Email, Tags and any other column are kept too.")), cols, extra.map(field), h("div", { class: "err" })),
    [["Cancel", null], ["Import", async d => {
      if (!text) { d.querySelector(".err").replaceChildren(note("Choose a CSV file first.", "bad")); return undefined; }
      const v = readFields(d, extra), mapping = {};
      d.querySelectorAll("[name^='role:']").forEach(s => { const hd = s.name.slice(5); mapping[hd] = s.value === "attr" ? "attr:" + (hd.replace(/[^A-Za-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || "x") : s.value; });
      if (v.attest_consent && !v.evidence) { d.querySelector(".err").replaceChildren(note("Say where they agreed.", "bad")); return undefined; }
      try {
        const r = (await api("contacts/import", { csv: text, source: "IMPORT", attest_consent: v.attest_consent, evidence: v.evidence, file_name: file.files[0].name, mapping, ...(v.tags.length ? { tags: v.tags } : {}) })).report || {};
        await info("Imported", h("p", null, `${r.created || 0} added, ${r.updated || 0} updated, ${r.invalid || 0} rows could not be used.`),
          ...(r.errors || []).slice(0, 10).map(e => h("div", { class: "small mute" }, "Row " + e.row + ": " + e.error)));
        if (done) done(); return true;
      } catch (e) { d.querySelector(".err").replaceChildren(note(e.message, "bad")); return undefined; }
    }, "primary"]]);
}

async function segmentsView() {
  const box = h("div");
  const load = async () => {
    const segs = (await api("segments/list")).segments || [];
    let tags = []; try { tags = ((await api("tags/list")).tags || []).map(t => t.name); } catch (e) { /* tags are optional */ }
    box.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A saved group is a filter: people join and leave it as their tags change."),
      btn("New group", async () => {
        const v = await form("New saved group", [{ key: "name", label: "Name", required: true }, { key: "tags", label: "People with any of these tags", type: "tags", required: true, hint: "Tags you use: " + tags.join(", ") }]);
        if (v && await act("segments/save", { name: v.name, filter: { field: "tags", op: "has_any", value: v.tags } }, "Saved.")) load();
      }, "primary")),
      table([["Name", s => h("b", null, s.name)], ["Who", s => s.filter && s.filter.field === "tags" ? "Tagged " + (s.filter.value || []).join(" or ") : "A filter"], ["People", s => s.size ?? ""],
             ["", s => btn("Delete", async () => { if (await confirmIt("Delete " + s.name + "?", "The people stay; only the group goes.", "Delete", "danger") && await act("segments/delete", { segment_id: s.id }, "Deleted.")) load(); }, "small danger")]], segs));
  };
  await load(); return box;
}

async function tagsView() {
  const box = h("div");
  const load = async () => {
    const tags = (await api("tags/list")).tags || [];
    box.replaceChildren(h("div", { class: "bar" }, h("span", { class: "grow" }), btn("New tag", async () => {
      const v = await form("New tag", [{ key: "name", label: "Tag", required: true, hint: "1 to 60 characters, no comma, | or ;" }]);
      if (v && await act("tags/create", { name: v.name }, "Added.")) load();
    }, "primary")),
    table([["Tag", t => pill(t.name)], ["People", t => t.contacts], ["", t => h("div", { class: "row" },
      btn("Rename", async () => { const v = await form("Rename " + t.name, [{ key: "name", label: "New name", value: t.name, required: true }]); if (v && await act("tags/rename", { old: t.name, new: v.name }, "Renamed.")) load(); }, "small"),
      btn("Delete", async () => { if (await confirmIt("Delete the tag " + t.name + "?", "It comes off everyone who has it.", "Delete", "danger") && await act("tags/delete", { name: t.name }, "Deleted.")) load(); }, "small danger"))]], tags));
  };
  await load(); return box;
}

async function importsView() {
  const rows = (await api("contacts/imports")).imports || [];
  return table([["File", r => r.file_name || "—"], ["When", r => when(r.created_at)], ["Added", r => r.created ?? (r.report || {}).created], ["Updated", r => r.updated ?? (r.report || {}).updated],
                ["Not used", r => r.invalid ?? (r.report || {}).invalid]], rows);
}

// ═════════════════════════════ Templates ═════════════════════════════
const tplState = { chip: "ALL" };
PAGES.templates = {
  title: "Templates",
  async render(root) {
    const list = (await api("templates/list")).templates || [];
    const shown = list.filter(t => tplState.chip === "ALL" || t.status === tplState.chip || (tplState.chip === "OTHER" && !["APPROVED", "PENDING", "REJECTED"].includes(t.status)));
    root.replaceChildren(
      chips([["ALL", "All"], ["APPROVED", "Approved"], ["PENDING", "Waiting for Meta"], ["REJECTED", "Rejected"], ["OTHER", "Paused or other"]], tplState.chip, v => { tplState.chip = v; PAGES.templates.render(root); }),
      h("div", { class: "bar" }, h("span", { class: "mute grow" }, "Templates are the messages you may send first, or after 24 hours of silence. Meta approves each one."),
        btn("Update from Meta", async () => { const r = await act("templates/sync"); if (r) { toast(r.synced + " templates up to date."); PAGES.templates.render(root); } }),
        btn("Ready-made", () => templateLibrary(() => PAGES.templates.render(root))),
        btn("Write with AI", () => templateAI(() => PAGES.templates.render(root))),
        btn("New template", () => templateEditor(null, () => PAGES.templates.render(root)), "primary")),
      shown.length ? h("div", { class: "grid" }, shown.map(t => h("div", { class: "card" },
        h("div", { class: "row" }, h("b", { class: "grow" }, t.name), status(t.status)),
        h("div", { class: "small mute" }, t.category.toLowerCase() + " · " + t.language + (t.quality ? " · quality " + t.quality.toLowerCase() : "")),
        h("div", { class: "preview small", style: "margin:8px 0;white-space:pre-wrap" }, bodyText(t)),
        t.reject_reason ? note("Meta said: " + t.reject_reason.replace(/_/g, " ").toLowerCase(), "bad") : null,
        h("div", { class: "row" }, btn("Edit / resubmit", () => templateEditor(t, () => PAGES.templates.render(root)), "small"),
          btn("Copy", () => templateEditor({ ...t, name: t.name + "_copy", id: null }, () => PAGES.templates.render(root)), "small"),
          btn("Delete", async () => { if (await confirmIt("Delete " + t.name + "?", "It is deleted at Meta too.", "Delete", "danger") && await act("templates/delete", { template_id: t.id }, "Deleted.")) PAGES.templates.render(root); }, "small danger"))))) :
        empty("No template here yet.", btn("Start from a ready-made one", () => templateLibrary(() => PAGES.templates.render(root)), "primary")));
  },
};

function templateEditor(t, done) {
  const comps = (t && t.components) || [], part = type => comps.find(c => c.type === type) || {};
  const buttons = (part("BUTTONS").buttons || []).map(b => b.type === "QUICK_REPLY" ? b.text : b.type + "|" + b.text + "|" + (b.url || b.phone_number || "")).join("\n");
  const body = part("BODY"), samples = ((body.example || {}).body_text || [[]])[0] || [];
  const fields = [
    { key: "name", label: "Name", value: t ? t.name : "", required: true, hint: "Small letters, numbers and _ only, e.g. diwali_offer" },
    { key: "category", label: "Kind", type: "select", value: t ? t.category : "MARKETING", options: [["MARKETING", "Marketing — offers, news, reminders"], ["UTILITY", "Utility — orders, bookings, updates"], ["AUTHENTICATION", "Authentication — one-time codes"]] },
    { key: "language", label: "Language", type: "select", value: t ? t.language : "en_US", options: [["en_US", "English"], ["en", "English (plain)"], ["hi", "Hindi"], ["gu", "Gujarati"], ["mr", "Marathi"], ["ta", "Tamil"], ["te", "Telugu"], ["kn", "Kannada"], ["bn", "Bengali"]] },
    { key: "header", label: "Heading (optional)", value: part("HEADER").format === "TEXT" || !part("HEADER").format ? part("HEADER").text || "" : "" },
    { key: "body", label: "Message", type: "textarea", value: body.text || "", required: true, rows: 6, hint: "Use {{1}}, {{2}} for the parts that change per person, e.g. Hello {{1}}" },
    { key: "samples", label: "Sample for each {{n}}, separated by commas", value: samples.join(", "), hint: "Meta needs an example, e.g. Asha, boundary walls" },
    { key: "footer", label: "Footer (optional)", value: part("FOOTER").text || "" },
    { key: "buttons", label: "Buttons (optional), one per line", type: "textarea", rows: 3, value: buttons, hint: "Plain words make a quick reply. URL|Visit us|https://... makes a link. PHONE_NUMBER|Call us|+9198... makes a call button." },
  ];
  return form(t && t.id ? "Edit template" : "New template", fields, "Send to Meta", async v => {
    const components = [];
    if (v.header) components.push({ type: "HEADER", format: "TEXT", text: v.header });
    const b = { type: "BODY", text: v.body }, n = varsOf(v.body);
    if (n.length) b.example = { body_text: [v.samples.split(",").map(s => s.trim()).filter(Boolean)] };
    components.push(b);
    if (v.footer) components.push({ type: "FOOTER", text: v.footer });
    const btns = v.buttons.split("\n").map(s => s.trim()).filter(Boolean).map(line => {
      const [kind, text, value] = line.split("|").map(s => (s || "").trim());
      if (kind === "URL") return { type: "URL", text, url: value };
      if (kind === "PHONE_NUMBER") return { type: "PHONE_NUMBER", text, phone_number: value };
      return { type: "QUICK_REPLY", text: line };
    });
    if (btns.length) components.push({ type: "BUTTONS", buttons: btns });
    const data = { name: v.name, category: v.category, language: v.language, components };
    const lint = await api("templates/lint", data);
    const bad = (lint.issues || []).filter(i => i.severity === "error");
    if (bad.length) return bad.map(i => i.message).join(" ");
    await api("templates/create", data);
    toast("Sent to Meta. It usually takes a few minutes to approve."); if (done) done(); return true;
  });
}

async function templateLibrary(done) {
  const lib = (await api("templates/library")).library || [];
  await modal("Ready-made templates", h("div", null, lib.map(x => h("div", { class: "card" },
    h("div", { class: "row" }, h("b", { class: "grow" }, x.title), pill(x.category.toLowerCase())),
    h("div", { class: "preview small", style: "margin:6px 0;white-space:pre-wrap" }, bodyText(x)),
    btn("Use this", () => { document.querySelector("dialog").close(); document.querySelector("dialog").remove(); templateEditor({ ...x, name: x.key, id: null }, done); }, "small")))),
    [["Close", null]]);
}

async function templateAI(done) {
  const v = await form("Write templates with AI", [
    { key: "description", label: "What is the message for?", type: "textarea", required: true, placeholder: "e.g. Tell past customers about our Diwali offer on boundary walls, ends Friday" },
    { key: "category", label: "Kind", type: "select", options: [["MARKETING", "Marketing"], ["UTILITY", "Utility"]] },
    { key: "tone", label: "Tone", type: "select", options: [["friendly", "Friendly"], ["formal", "Formal"], ["short", "Short"]] },
    { key: "language", label: "Language", type: "select", options: [["en_US", "English"], ["hi", "Hindi"], ["gu", "Gujarati"]] }], "Write");
  if (!v) return;
  const r = await act("templates/generate", { ...v, goal: "", count: 3 });
  const drafts = (r && r.templates) || [];
  if (!drafts.length) return;
  await modal("Pick one to edit and send", h("div", null, drafts.map(x => h("div", { class: "card" },
    h("div", { class: "preview small", style: "white-space:pre-wrap" }, x.body || bodyText(x) || x.text || ""),
    btn("Use this", () => { const d = document.querySelector("dialog"); d.close(); d.remove();
      templateEditor({ name: x.name || "", category: v.category, language: v.language, components: x.components || [{ type: "BODY", text: x.body || x.text || "" }] }, done); }, "small")))),
    [["Close", null]]);
}

// ═════════════════════════════ Campaigns ═════════════════════════════
PAGES.campaigns = {
  title: "Campaigns", feature: "broadcast",
  async render(root, args) {
    if (args.campaign_id) return campaignReport(root, args.campaign_id);
    const list = (await api("campaigns/list")).campaigns || [];
    root.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A campaign sends one approved template to many people at once."),
      btn("Settings", campaignSettings), btn("New campaign", () => newCampaign(), "primary")),
      table([["Name", c => h("b", null, c.name)], ["Template", c => c.template_name], ["Status", c => status(c.status)],
             ["Sent", c => (c.sent || 0) + " / " + (c.total || 0) + (c.failed ? " · " + c.failed + " failed" : "")],
             ["When", c => c.schedule_at && c.status === "scheduled" ? "Goes " + new Date(c.schedule_at).toLocaleString() : when(c.created_at)],
             ["", c => h("div", { class: "row" },
               c.status === "sending" ? btn("Pause", async () => { if (await act("campaigns/pause", { campaign_id: c.id }, "Paused.")) go("campaigns"); }, "small") : null,
               c.status === "paused" ? btn("Resume", async () => { if (await act("campaigns/resume", { campaign_id: c.id }, "Sending again.")) go("campaigns"); }, "small") : null,
               c.status === "draft" ? btn("Check and send", () => preflightAndLaunch(c.id), "small") : null,
               ["scheduled", "sending", "paused", "draft"].includes(c.status) ? btn("Cancel", async () => { if (await confirmIt("Cancel " + c.name + "?", "Messages not sent yet are not sent.", "Cancel campaign", "danger") && await act("campaigns/cancel", { campaign_id: c.id }, "Cancelled.")) go("campaigns"); }, "small danger") : null)]],
        list, c => go("campaigns", { campaign_id: c.id })));
  },
};

async function campaignSettings() {
  const s = (await api("campaigns/settings/get")).settings || {};
  await form("Campaign settings", [{ key: "auto_pause_on_category_change", label: "Pause a campaign if Meta changes its template to Marketing (it would cost more)", type: "check", value: s.auto_pause_on_category_change }],
    "Save", async v => { await api("campaigns/settings/save", { settings: v }); toast("Saved."); return true; });
}

async function campaignReport(root, id) {
  const r = (await api("campaigns/report", { campaign_id: id })).report || {}, c = r.campaign || {}, n = r.counts || {}, rate = r.rates || {};
  const stat = (v, label) => h("div", { class: "stat" }, h("b", null, v ?? 0), h("span", null, label));
  root.replaceChildren(h("div", { class: "bar" }, btn("← All campaigns", () => go("campaigns"), "small"), h("h2", { style: "margin:0" }, c.name), status(c.status), h("span", { class: "grow" }),
      btn("Download recipients", async () => { const x = await act("campaigns/recipients_csv", { campaign_id: id }); if (x) download((c.name || "campaign") + ".csv", x.csv || ""); })),
    h("p", { class: "mute" }, "Template: " + (c.template || "")),
    h("div", { class: "stats" }, stat(n.recipients, "People"), stat(n.sent, "Sent"), stat(n.delivered, `Delivered (${rate.delivered ?? 0}%)`), stat(n.read, `Read (${rate.read ?? 0}%)`),
      stat(n.replied, `Replied (${rate.replied ?? 0}%)`), stat(n.clicked, `Clicked (${rate.clicked ?? 0}%)`), stat(n.failed, "Failed"),
      stat(r.spend_estimate ? rupees(r.spend_estimate.inr) : "—", "Cost (estimate)")),
    h("div", { class: "card" }, h("h3", null, "Send again to…"), h("div", { class: "row" },
      ...[["read", "People who read it"], ["replied", "People who replied"], ["clicked", "People who clicked"], ["read:not", "People who did not read it"]].map(([k, l]) =>
        btn(l, () => newCampaign({ retarget: { campaign_id: id, action: k.split(":")[0], negate: k.endsWith(":not") }, name: c.name + " · " + l.toLowerCase() }), "small")))),
    h("div", { class: "card" }, h("h3", null, "Who"), h("div", { id: "recips" }, loading())));
  try {
    const rows = (await api("campaigns/recipients", { campaign_id: id, limit: 200 })).recipients || [];
    root.querySelector("#recips").replaceChildren(table([["Name", x => x.name || ""], ["Mobile", x => phone(x.phone)], ["Status", x => status(x.status)], ["Why it did not go", x => x.reason || ""]], rows));
  } catch (e) { root.querySelector("#recips").replaceChildren(note(e.message, "bad")); }
}

// the campaign wizard: template → who → blanks → when → check → send
async function newCampaign(start = {}) {
  let templates = [], segments = [], tags = [], attrs = [];
  try {
    [templates, segments, tags, attrs] = await Promise.all([api("templates/list").then(r => (r.templates || []).filter(t => t.status === "APPROVED")),
      api("segments/list").then(r => r.segments || []), api("tags/list").then(r => (r.tags || []).map(t => t.name)), api("attributes/list").then(r => r.attributes || [])]);
  } catch (e) { return toast(e.message, true); }
  if (!templates.length) return info("No approved template", "A campaign sends an approved template. Make one in the Templates tab first.");
  const name = h("input", { value: start.name || "" }), tpl = h("select", null, templates.map((t, i) => h("option", { value: i }, t.name + " · " + t.language)));
  const who = h("select", null, start.retarget ? h("option", { value: "retarget" }, "From the earlier campaign") : null, h("option", { value: "all" }, "Everyone who can be messaged"),
    segments.map(s => h("option", { value: "seg:" + s.id }, "Saved group: " + s.name)), h("option", { value: "tags" }, "People with tags…"));
  const tagBox = h("input", { placeholder: "Tags, separated by commas. You use: " + tags.join(", "), hidden: true });
  who.onchange = () => tagBox.hidden = who.value !== "tags";
  const blanks = h("div"), preview = h("div", { class: "preview small", style: "white-space:pre-wrap" });
  const SOURCES = [["first_name", "First name"], ["name", "Full name"], ["mobile", "Mobile number"], ["attribute", "A detail…"], ["static", "The same words for everyone"], ["tracked_link", "A link (we count clicks)"]];
  const drawBlanks = () => {
    const t = templates[tpl.value], body = bodyText(t);
    preview.textContent = body;
    blanks.replaceChildren(...varsOf(body).map(n => {
      const src = h("select", { name: "src" + n }, SOURCES.map(([v, l]) => h("option", { value: v, selected: n === "1" && v === "first_name" }, l)));
      const val = h("input", { name: "val" + n, placeholder: "Words, detail name or link", list: "attrList" }), fb = h("input", { name: "fb" + n, placeholder: "If missing, say… (e.g. there)" });
      return h("div", { class: "row", style: "margin:6px 0" }, h("b", { style: "width:46px" }, "{{" + n + "}}"), src, val, fb);
    }), h("datalist", { id: "attrList" }, attrs.map(a => h("option", { value: a.key }))));
  };
  tpl.onchange = drawBlanks; drawBlanks();
  const whenSel = h("select", null, h("option", { value: "now" }, "Send now"), h("option", { value: "later" }, "At a time I choose"));
  const at = h("input", { type: "datetime-local", hidden: true }); whenSel.onchange = () => at.hidden = whenSel.value !== "later";
  const retry = h("input", { type: "checkbox", checked: true });
  const err = h("div");
  const lab = (t, ...kids) => h("label", { class: "f" }, h("span", null, t), ...kids);
  await modal("New campaign", h("div", null, lab("Name", name), lab("Template", tpl), lab("Preview", preview), lab("Who gets it", who, tagBox),
    lab("Fill the blanks", blanks), lab("When", whenSel, at), h("label", { class: "check" }, retry, "Try failed messages again (3 times, an hour apart)"), err),
    [["Cancel", null], ["Check and send", async d => {
      const t = templates[tpl.value], variables = {};
      for (const n of varsOf(bodyText(t))) {
        const src = d.querySelector(`[name=src${n}]`).value, val = d.querySelector(`[name=val${n}]`).value.trim(), fb = d.querySelector(`[name=fb${n}]`).value.trim();
        variables[n] = ["first_name", "name", "mobile"].includes(src) ? { source: "field", field: src, ...(fb && src !== "mobile" ? { default: fb } : {}) }
          : src === "attribute" ? { source: "attribute", key: val, ...(fb ? { default: fb } : {}) } : src === "tracked_link" ? { source: "tracked_link", target: val } : { source: "static", value: val };
      }
      let audience = {};
      if (who.value === "retarget") { const r = start.retarget, leaf = { field: "campaign", op: r.action, campaign: String(r.campaign_id) };
        audience = { filter: r.negate ? { not: leaf } : leaf, segment_name: name.value.trim() || "Earlier campaign" }; }
      else if (who.value.startsWith("seg:")) { const s = segments.find(x => "seg:" + x.id === who.value); audience = { segment_id: s.id, segment_name: s.name }; }
      else if (who.value === "tags") audience = { tags: tagBox.value.split(",").map(s => s.trim()).filter(Boolean) };
      const data = { name: name.value.trim() || t.name + " · " + new Date().toLocaleString(), template_name: t.name, language: t.language || "en_US", audience, variables,
                     retry: retry.checked ? { max: 3, delay_minutes: 60 } : { max: 0 } };
      if (whenSel.value === "later") { if (!at.value) { err.replaceChildren(note("Choose when to send it.", "bad")); return undefined; } data.schedule_at = at.value + ":00"; data.timezone = "Asia/Kolkata"; }
      try { const r = await api("campaigns/create", data); setTimeout(() => preflightAndLaunch(r.campaign_id), 0); return true; }
      catch (e) { err.replaceChildren(note(e.message, "bad")); return undefined; }
    }, "primary"]]);
}

async function preflightAndLaunch(id) {
  let p;
  try { p = (await api("campaigns/preflight", { campaign_id: id })).preflight; } catch (e) { return toast(e.message, true); }
  const cost = p.cost || {};
  const body = h("div", null,
    h("div", { class: "stats" }, h("div", { class: "stat" }, h("b", null, p.recipients), h("span", null, "people get it")),
      h("div", { class: "stat" }, h("b", null, rupees(cost.total)), h("span", null, (cost.is_estimate ? "about, " : "") + "with 18% GST"))),
    ...(p.blocking || []).map(b => note(b.message, "bad")), ...(p.warnings || []).map(w => note(w.message)),
    cost.basis ? h("p", { class: "small mute" }, cost.basis) : null);
  const go_ = await modal(p.ok ? "Ready to send" : "Fix these first", body, p.ok ? [["Not now", false], ["Send to " + p.recipients + " people", true, "primary"]] : [["Close", false]]);
  if (go_) {
    const r = await act("campaigns/launch", { campaign_id: id });
    if (r) { toast(r.status === "scheduled" ? "Scheduled." : "Sending to " + r.queued + " people."); go("campaigns", { campaign_id: id }); }
  } else if (current === "campaigns") go("campaigns");
}
