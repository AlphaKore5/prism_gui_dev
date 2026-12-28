// The Contacts tab, as the desktop's contacts.py, contact_dialogs.py and import_dialog.py: a working table with search,
// the shared filter builder, saved segments, columns, sorting, selection (also "everyone that matches"), bulk actions,
// add, import with a preview, import history with the failed rows, and the profile on the right.
"use strict";

const PAGE_SIZE = 50;
const BUILT_IN = [["name", "Name", "name"], ["phone", "Mobile", "phone"], ["tags", "Tags", "tags"], ["source", "Source", "source"], ["window", "Window", null],
  ["state", "State", null], ["last_seen", "Last wrote", "last_seen"], ["created_at", "Added", "created"], ["first_msg_tag", "First message", null],
  ["email", "Email", null], ["company", "Company", null]];
const DEFAULT_COLUMNS = ["name", "phone", "tags", "source", "state", "last_seen"];
const STATE_WORDS = { active: "With the bot", requesting: "Needs a person", intervened: "With an agent", human_takeover: "With an agent", closed: "Resolved" };
function cellText(r, key) {
  if (key === "tags") return (r.tags || []).join(", ");
  if (key === "source") return capital(r.source);
  if (key === "window") return r.window_open ? "Open" : "Closed";
  if (key === "state") return STATE_WORDS[r.state || ""] || "";
  if (key === "last_seen" || key === "created_at") return r[key] ? shortTime(r[key]) : "";
  if (key.startsWith("attr:")) { const v = (r.attrs || {})[key.slice(5)]; return v == null ? "" : String(v); }
  if (key === "phone") { const p = r.phone || ""; return !p || p.startsWith("*") ? p : "+" + p.replace(/^\+/, ""); }
  return r[key] == null ? "" : String(r[key]);
}
const CT = { chip: "all", filter: {}, segName: "", search: "", sort: "created", dir: "desc", offset: 0, rows: [], total: 0, attrKeys: [], defs: {}, tags: [],
             columns: JSON.parse(localStorage.getItem("wa-contact-cols") || "null") || DEFAULT_COLUMNS.slice(), sel: new Set(), all: false, cur: null, sticky: "" };

PAGES.contacts = {
  title: "Contacts",
  async render(root, args) {
    const gen = (CT.gen = (CT.gen || 0) + 1), alive = () => CT.gen === gen && current === "contacts";
    if (args.contact_id) CT.cur = args.contact_id;
    const search = h("input", { type: "search", class: "search grow", placeholder: "Search name, number, company or email", value: CT.search });
    let st = 0;
    search.oninput = () => { clearTimeout(st); st = setTimeout(() => { CT.search = search.value.trim(); CT.offset = 0; CT.sticky = ""; load(); }, 300); };
    const filterBtn = btn("⚲ Filters", async () => {
      const f = await filterDialog(CT.filter, { defs: CT.defs, tags: CT.tags, segments: false });
      if (f) { CT.filter = f; CT.segName = ""; CT.offset = 0; CT.sel.clear(); CT.all = false; load(); }
    }, "small");
    const colsBtn = btn("Columns", e => columnsMenu(e.currentTarget), "small");
    const chipBox = h("div");
    // a saved view is the chips, filter, search, sorting and columns under one name, kept in this browser
    const VIEW = ["chip", "filter", "segName", "search", "sort", "dir", "columns"], looks = v => JSON.stringify(VIEW.map(k => v[k])), PLAIN = { chip: "all", filter: {}, segName: "", search: "", sort: "created", dir: "desc" };
    const views = kept("contact-views") || [], viewBox = h("div", { class: "row", hidden: true });
    const drawChips = () => chipBox.replaceChildren(chips([["all", "All"], ["in", "Opted in"], ["out", "Opted out"], ["blocked", "Blocked"]], CT.chip,
      k => { CT.chip = k; CT.offset = 0; CT.sel.clear(); CT.all = false; drawChips(); load(); }));
    const showView = v => { Object.assign(CT, JSON.parse(JSON.stringify(v)), { offset: 0, all: false, sticky: "" }); CT.sel.clear(); search.value = CT.search; drawChips(); load(); };
    const drawViews = () => {
      const on = views.find(v => looks(v) === looks(CT)), plain = looks({ ...PLAIN, columns: CT.columns }) === looks(CT);
      viewBox.hidden = !views.length && plain;
      viewBox.replaceChildren(views.length ? h("span", { class: "small mute" }, "Saved views") : null, views.length ? h("div", { class: "chips" }, views.map(v => h("button", { type: "button", class: v === on ? "cur" : "", "aria-pressed": String(v === on), onclick: () => showView(v === on ? { ...PLAIN, columns: CT.columns } : v) }, v.name))) : null,
        on ? btn("Remove this view", () => { views.splice(views.indexOf(on), 1); keep("contact-views", views); drawViews(); toast("View removed.", false, () => { views.push(on); keep("contact-views", views); drawViews(); toast("Kept."); }); }, "ghost small")
          : plain ? null : btn("Save this view", async () => { const v = await form("Save this view", [{ key: "name", label: "Name", required: true, value: CT.segName, placeholder: "Hot leads this week" }], "Save", x => views.some(y => y.name.toLowerCase() === x.name.toLowerCase()) ? { wrong: ["name", "You already have a view with this name."] } : x, "Keeps the filter, search, sorting and columns you see now. It is saved in this browser, for you only.");
            if (v) { views.push(JSON.parse(JSON.stringify({ name: v.name, ...Object.fromEntries(VIEW.map(k => [k, CT[k]])) }))); keep("contact-views", views); drawViews(); } }, "ghost small"));
    };
    drawChips();
    const summary = h("div", { class: "row csum", hidden: true });
    const bulk = h("div", { class: "row cbulk", hidden: true });
    const tableBox = h("div", { class: "ctable" });
    // on a phone the column names are gone, so sorting and "select all" get their own line
    const phoneSort = sel(BUILT_IN.filter(b => b[2]).flatMap(b => (/seen|created/.test(b[2]) ? [["desc", "newest first"], ["asc", "oldest first"]] : [["asc", "A to Z"], ["desc", "Z to A"]]).map(([d, w]) => [b[2] + " " + d, b[1] + ": " + w])), CT.sort + " " + CT.dir, v => { [CT.sort, CT.dir] = v.split(" "); CT.offset = 0; load(); }); phoneSort.setAttribute("aria-label", "Sort by");
    const phoneAll = h("input", { type: "checkbox", onchange: e => { for (const r of CT.rows) e.target.checked ? CT.sel.add(r.id) : CT.sel.delete(r.id); if (!e.target.checked) CT.all = false; draw(); } });
    const phoneHead = h("div", { class: "row phonehead" }, h("label", { class: "check" }, phoneAll, "Select all"), phoneSort);
    const status = h("span", { class: "mute small grow" });
    const prev = btn("Previous", () => { CT.offset = Math.max(0, CT.offset - PAGE_SIZE); load(); }, "ghost small");
    const next = btn("Next", () => { CT.offset += PAGE_SIZE; load(); }, "ghost small");
    const left = h("div", { class: "icard ccard" },
      h("div", { class: "row", style: "flex-wrap:nowrap" }, search, filterBtn, btn("Segments", openSegments, "small"), colsBtn),
      h("div", { class: "row" }, chipBox, btn("+ Add contact", addContact, "small"), btn("⇪ Import", () => importContacts(() => load()), "small"), btn("＋ From Leads", () => leadsIn(() => load()), "small"), btn("More", e => moreMenu(e.currentTarget), "small")),
      viewBox, summary, bulk, phoneHead, tableBox, h("div", { class: "row" }, status, prev, next));
    const right = h("div", { class: "railin" });
    const railCard = h("div", { class: "icard railcard" }, h("button", { type: "button", class: "ghost small pclose", onclick: () => page.classList.remove("drawer") }, iconed("✕ Close")), right);
    const page = h("div", { class: "contacts2 nochat" }, left, railCard);
    root.replaceChildren(page);
    right.replaceChildren(h("div", { class: "pempty" }, "Select someone to see their details."));

    api("tags/list").then(r => CT.tags = (r.tags || []).map(t => t.name)).catch(() => {});
    const effective = () => {
      const parts = [];
      if (CT.chip === "in") parts.push({ field: "opted_in", op: "is", value: true });
      else if (CT.chip === "out") parts.push({ field: "opted_out", op: "is", value: true });
      else if (CT.chip === "blocked") parts.push({ field: "blocked", op: "is", value: true });
      if (!filterEmpty(CT.filter)) parts.push(CT.filter);
      return !parts.length ? { all: [] } : parts.length === 1 ? parts[0] : { all: parts };
    };
    const target = () => CT.all ? { filter: effective() } : { contact_ids: [...CT.sel].sort() };
    const selCount = () => CT.all ? CT.total : CT.sel.size;
    let req = 0;
    async function load() {
      const id = ++req;
      if (!CT.sticky) status.textContent = "Loading…";
      if (!CT.rows.length) tableBox.replaceChildren(h("div", { class: "skel" }), h("div", { class: "skel" }), h("div", { class: "skel" }));
      let r;
      try { r = await api("contacts/list", { filter: effective(), search: CT.search, sort: CT.sort, direction: CT.dir, limit: PAGE_SIZE, offset: CT.offset }); }
      catch (e) { if (id !== req) return; status.textContent = "Couldn't load contacts — " + e.message; if (!CT.rows.length) tableBox.replaceChildren(emptyState("👤", "Couldn't load contacts", e.message)); return; }
      if (id !== req || !alive()) return;
      CT.rows = r.contacts || []; CT.total = Number(r.total || 0); CT.attrKeys = r.attribute_keys || [];
      draw();
      api("attributes/list").then(a => { CT.defs = {}; for (const x of a.attributes || []) CT.defs[x.key] = { type: x.type || "string", options: x.options }; }).catch(() => {});
    }
    const visibleCols = () => [...BUILT_IN.map(b => b[0]), ...CT.attrKeys.map(a => "attr:" + a)].filter(k => CT.columns.includes(k));
    function draw() {
      const cols = visibleCols(), sortable = Object.fromEntries(BUILT_IN.map(b => [b[0], b[2]]));
      if (!CT.rows.length) {
        const filtered = CT.search || CT.chip !== "all" || !filterEmpty(CT.filter);
        tableBox.replaceChildren(filtered ? emptyState("👤", "No one matches", "Try a different search or filter.")
          : emptyState("👤", "No contacts yet", "People are added automatically the first time they message your number. You can also add one or import a file."));
      } else {
        const pageAll = CT.rows.every(r => CT.sel.has(r.id)) || CT.all;
        const head = h("tr", null, h("th", { class: "cbox" }, h("input", { type: "checkbox", "aria-label": "Select this page", checked: pageAll, onchange: e => {
          for (const r of CT.rows) e.target.checked ? CT.sel.add(r.id) : CT.sel.delete(r.id); if (!e.target.checked) CT.all = false; draw(); } })),
          cols.map(k => { const s = sortable[k], label = k.startsWith("attr:") ? k.slice(5) : (BUILT_IN.find(b => b[0] === k) || [, k])[1];
            return h("th", { class: s ? "sortable" : "", "aria-sort": s && CT.sort === s ? (CT.dir === "asc" ? "ascending" : "descending") : null, ...(s ? rowKeys : {}), onclick: s ? () => { CT.dir = CT.sort === s ? (CT.dir === "desc" ? "asc" : "desc") : "asc"; CT.sort = s; CT.offset = 0; load(); } : null },
              label, s && CT.sort === s ? h("span", { class: "caret" }, CT.dir === "asc" ? " ▲" : " ▼") : null); }));
        phoneAll.checked = pageAll;
        const body = CT.rows.map(r => h("tr", { ...rowKeys, class: "click" + (r.id === CT.cur ? " sel" : "") + (r.opted_out || r.blocked ? " dim" : ""), onclick: e => { if (!e.target.closest(".cbox")) pick(r); } },
          h("td", { class: "cbox" }, h("label", null, h("input", { type: "checkbox", "aria-label": "Select " + (r.name || phone(r.phone)), checked: CT.all || CT.sel.has(r.id), onchange: e => { e.target.checked ? CT.sel.add(r.id) : (CT.sel.delete(r.id), CT.all = false); chrome(); } }))),
          cols.map(k => h("td", { class: k === "name" ? "bold" : "", "data-label": k === "name" ? null : k.startsWith("attr:") ? k.slice(5) : (BUILT_IN.find(b => b[0] === k) || [, k])[1] }, cellText(r, k), k === "name" && (r.blocked || r.opted_out) ? [" ", pill(r.blocked ? "Blocked" : "Opted out", r.blocked ? "bad" : "")] : null))));
        tableBox.replaceChildren(h("table", { class: "cards" }, h("thead", null, head), h("tbody", null, body)));
      }
      const a = CT.rows.length ? CT.offset + 1 : 0, b = CT.offset + CT.rows.length;
      status.textContent = CT.sticky || (CT.rows.length ? `${a}–${b} of ${CT.total}` : "");
      prev.disabled = CT.offset <= 0; next.disabled = CT.offset + PAGE_SIZE >= CT.total;
      prev.hidden = next.hidden = CT.total <= PAGE_SIZE;
      chrome();
      if (CT.cur && CT.rows.some(r => r.id === CT.cur) && right.dataset.cid !== CT.cur) pick(CT.rows.find(r => r.id === CT.cur), true);
    }
    function chrome() {
      drawViews(); phoneHead.hidden = !CT.rows.length; phoneSort.value = CT.sort + " " + CT.dir;
      let desc = filterEmpty(CT.filter) ? "" : describeFilter(CT.filter, CT.defs);
      if (CT.segName && desc) desc = CT.segName + ": " + desc;
      summary.hidden = !desc;
      summary.replaceChildren(h("span", { class: "grow" }, desc), btn("Clear filter", () => { CT.filter = {}; CT.segName = ""; CT.offset = 0; load(); }, "ghost small"));
      filterBtn.replaceChildren(iconed("⚲ Filters" + (desc ? " •" : "")));
      const n = selCount();
      bulk.hidden = !n;
      if (n) {
        const pageAll = CT.rows.length && CT.rows.every(r => CT.sel.has(r.id));
        bulk.replaceChildren(h("b", null, n === 1 ? "1 selected" : n + " selected"),
          pageAll && CT.total > CT.rows.length && !CT.all ? btn(`Select all ${CT.total} that match`, () => { CT.all = true; draw(); }, "ghost small") : null,
          btn("Broadcast", () => newCampaign({ audience: target(), audienceText: n + " people from Contacts" }), "small"),
          btn("Manage tags", manageTags, "small"), btn("Export", () => exportContacts(target()), "small"),
          btn("Block", async () => { if (await confirmIt("Block these people?", "Blocked people are never messaged, by anyone, until you unblock them.", "Block", "danger")) bulkCall("contacts/block", { ...target(), blocked: true }); }, "small"),
          btn("Delete", async () => { if (await confirmIt("Delete contacts", `Delete ${n === 1 ? "1 person" : n + " people"}? Their chats, details and consent history are removed for good.`, "Delete", "danger")) { await bulkCall("contacts/delete", target()); right.replaceChildren(h("div", { class: "pempty" }, "Select someone to see their details.")); } }, "ghost small danger"),
          btn("Clear", () => { CT.sel.clear(); CT.all = false; draw(); }, "small"));
      }
    }
    async function bulkCall(route, data) {
      try { if (!holdDelete(route, data)) await api(route, data); CT.sel.clear(); CT.all = false; CT.sticky = ""; } catch (e) { CT.sticky = "Couldn't save that change — " + e.message; }
      load();
    }
    function pick(r, quiet) {          // quiet: remembered from before, so a phone keeps showing the list
      CT.cur = r.id;
      tableBox.querySelectorAll("tbody tr").forEach((tr, i) => tr.classList.toggle("sel", CT.rows[i] && CT.rows[i].id === r.id));
      if (!quiet) page.classList.add("drawer"); page.classList.remove("nochat");
      profilePanel(right, r.id, { hint: r, changed: () => load(), deleted: () => load() });
    }
    function columnsMenu(anchor) {
      document.querySelectorAll(".popmenu").forEach(n => n.remove());
      const r = anchor.getBoundingClientRect();
      const box = h("div", { class: "popmenu", style: `left:${Math.min(r.left, innerWidth - 240)}px;top:${r.bottom + 4}px` },
        h("label", { class: "check menucheck" }, h("input", { type: "checkbox", checked: !!kept("dense"), onchange: e => compactRows(e.target.checked) }), "Compact rows, on every table"), h("hr"),
        [...BUILT_IN.filter(b => b[0] !== "name").map(b => [b[0], b[1]]), ...CT.attrKeys.map(a => ["attr:" + a, a])].map(([k, l]) =>
          h("label", { class: "check menucheck" }, h("input", { type: "checkbox", checked: CT.columns.includes(k), onchange: e => {
            if (e.target.checked && !CT.columns.includes(k)) CT.columns.push(k); if (!e.target.checked) CT.columns = CT.columns.filter(x => x !== k);
            localStorage.setItem("wa-contact-cols", JSON.stringify(CT.columns)); draw(); } }), l)));
      document.body.append(box);
      setTimeout(() => document.addEventListener("click", function off(e) { if (!box.contains(e.target)) { box.remove(); document.removeEventListener("click", off); } }), 0);
    }
    function moreMenu(anchor) {
      popMenu(anchor, [["Export everyone", () => exportContacts({})], ["Import history", importHistory],
        ["Tags and attributes…", () => go("settings", { section: "tags" })], ["Opt-in and opt-out words…", () => go("settings", { section: "compliance" })]]);
    }
    async function openSegments() {
      let segs = [];
      try { segs = (await api("segments/list")).segments || []; } catch (e) { return toast(e.message, true); }
      const listBox = h("div");
      let chosen = null;
      const drawSegs = () => listBox.replaceChildren(...(segs.length ? segs.map(s => h("div", { class: "row seg" },
        h("span", { class: "grow" }, h("b", null, s.name), h("br"), h("small", { class: "mute" }, (s.size != null ? s.size + " people · " : "") + describeFilter(s.filter, CT.defs))),
        btn("Use", () => { chosen = s; document.querySelector("dialog .foot button:last-child").click(); }, "small"),
        btn("Delete", async () => { if (await confirmIt("Delete segment?", `Delete “${s.name}”? Contacts and their tags are not affected.`, "Delete", "danger") && await act("segments/delete", { segment_id: s.id })) { segs = segs.filter(x => x !== s); drawSegs(); } }, "ghost small"))) :
        [h("p", { class: "mute" }, "No segments yet. Build a filter and choose Save as segment.")]));
      drawSegs();
      await modal("Saved segments", h("div", null, h("p", { class: "mute" }, "Groups of people you have saved. A segment follows your contacts: whoever matches its filter today is in it."), listBox), [["Close", null]]);
      if (chosen) { CT.filter = chosen.filter || {}; CT.segName = chosen.name || ""; CT.offset = 0; load(); }
    }
    async function addContact() {
      const attrs = CT.attrKeys.map(k => ({ key: k, ...(CT.defs[k] || {}) }));
      const fields = [{ key: "name", label: "Name", placeholder: "Their name" }, { key: "phone", label: "Mobile number", placeholder: "With country code, e.g. 919812345678", required: true },
        { key: "email", label: "Email", placeholder: "Optional" }, { key: "tags", label: "Tags", type: "tags", placeholder: "Optional — separate several with commas" },
        ...attrs.map(a => ({ key: "attr:" + a.key, label: a.key, placeholder: "Optional", type: a.type === "number" ? "number" : a.type === "date" ? "date" : "text" })),
        { key: "attest_consent", label: "This person agreed to get WhatsApp messages from my business", type: "check" },
        { key: "evidence", label: "Where did they agree?", placeholder: "e.g. shop counter, enquiry form" }];
      await form("Add a contact", fields, "Add contact", async v => {
        if (v.attest_consent && !v.evidence) return { wrong: ["evidence", "Say where they agreed — it is kept as your record if anyone asks."] };
        const attributes = {}; for (const [k, x] of Object.entries(v)) if (k.startsWith("attr:") && x !== "" && x != null) attributes[k.slice(5)] = x;
        const r = await api("contacts/create", { name: v.name, phone: v.phone, email: v.email, tags: v.tags, attributes, attest_consent: v.attest_consent, evidence: v.attest_consent ? v.evidence : "" });
        CT.cur = (r || {}).contact_id || CT.cur; load(); toast("Added."); return true;
      }, "One person, without a spreadsheet.");
    }
    async function manageTags() {
      const n = selCount();
      await form("Manage tags", [{ key: "add", label: "Add", type: "tags", placeholder: "Tags to add — separate several with commas" },
        { key: "remove", label: "Remove", type: "tags", placeholder: "Tags to take off — separate several with commas" }], "Apply", async v => {
        if (!v.add.length && !v.remove.length) return { wrong: ["add", "Type at least one tag to add or remove."] };
        await api("contacts/tags/set", { ...target(), add: v.add, remove: v.remove });
        api("tags/list").then(r => CT.tags = (r.tags || []).map(t => t.name)).catch(() => {});
        load(); if (CT.cur) profilePanel(right, CT.cur, { changed: () => load() }); return true;
      }, n === 1 ? "For 1 person." : `For ${n} people.`);
    }
    await load();
  },
};

async function exportContacts(target = {}) {
  try { const r = await api("contacts/export", { ...target, _timeout: 120 }); download("contacts.csv", "\ufeff" + (r.csv || "")); toast("Contacts saved."); }
  catch (e) { toast("Couldn't export: " + e.message, true); }
}
async function importHistory() {
  const listBox = h("div", null, loading()), err = h("div");
  api("contacts/imports").then(r => {
    const items = r.imports || [];
    listBox.replaceChildren(...(items.length ? items.map(it => h("div", { class: "card row" },
      h("div", { class: "grow" }, h("b", null, it.file_name || "A pasted list"), h("div", { class: "mute small" },
        `${it.created || 0} added · ${it.updated || 0} updated · ${it.invalid || 0} did not import  ·  ` + String(it.at || "").slice(0, 16).replace("T", " "))),
      Number(it.invalid || 0) ? btn("Download the rows that failed", async () => {
        try { const g = await api("contacts/imports/get", { import_id: it.id }); download(String(it.file_name || "import").replace(/\.[^.]*$/, "") + "-failed.csv", "\ufeff" + (g.failures_csv || "")); }
        catch (e) { err.replaceChildren(note(e.message, "bad")); } }, "small") : null)) : [h("p", { class: "mute" }, "No imports yet.")]));
  }).catch(e => { listBox.replaceChildren(); err.replaceChildren(note(e.message, "bad")); });
  await modal("Import history", h("div", null, h("p", { class: "mute" }, "Every file you have imported, and the rows that did not make it."), listBox, err), [["Close", null, "primary"]]);
}

// import a CSV: the file's first rows, what each column is, tags for everyone, the consent question, then the report
const MOBILE_HEADERS = ["mobile", "mobile number", "phone", "phone number", "whatsapp", "whatsapp number", "number", "contact number", "mobileno", "mobile no"];
const HEAD_ROLES = [["name", ["name", "full name", "customer name", "contact name", "fullname"]], ["mobile", MOBILE_HEADERS], ["email", ["email", "email address", "e-mail"]],
  ["tags", ["tags", "tag"]], ["opt_in", ["opt in", "opt_in", "optin", "consent"]], ["source", ["source", "lead source", "origin"]]];
const COLUMN_ROLES = [["name", "Name"], ["mobile", "Mobile number"], ["email", "Email"], ["tags", "Tags"], ["source", "Source"], ["opt_in", "Agreed to messages"],
  ["attr", "A detail (keep it as an attribute)"], ["ignore", "Skip this column"]];
const guessColumn = hd => { const x = hd.trim().toLowerCase(); for (const [r, names] of HEAD_ROLES) if (names.includes(x)) return r; return x ? "attr" : "ignore"; };
const attrKey = hd => { const k = hd.trim().replace(/[^A-Za-z0-9_]+/g, "_").replace(/^_+|_+$/g, ""); return /^[A-Za-z][A-Za-z0-9_]{0,39}$/.test(k) ? k : ""; };
function parseCsv(text) {                 // enough CSV for a preview: quotes, commas and new lines inside quotes
  const rows = []; let row = [], cell = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') q = false; else cell += c; }
    else if (c === '"') q = true; else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") { if (c === "\r" && text[i + 1] === "\n") i++; row.push(cell); rows.push(row); row = []; cell = ""; }
    else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows.filter(r => r.some(c => c.trim()));
}
async function decodeFile(f) {
  const raw = new Uint8Array(await f.arrayBuffer());
  if ((raw[0] === 0xff && raw[1] === 0xfe) || (raw[0] === 0xfe && raw[1] === 0xff)) return new TextDecoder("utf-16" + (raw[0] === 0xfe ? "be" : "le")).decode(raw);
  try { return new TextDecoder("utf-8", { fatal: true }).decode(raw).replace(/^\ufeff/, ""); } catch (e) { return new TextDecoder("windows-1252").decode(raw); }
}
async function leadsIn(done) {
  const pick = h("select", { "aria-label": "Which leads" }, h("option", { value: "search" }, "My last search"), h("option", { value: "all" }, "All my leads"));
  const who = await modal("Bring people from Leads", h("div", null, h("p", { class: "mute" }, "Only people with a mobile number come. Next you see them, choose tags and say if they agreed to get messages."), pick),
    [["Cancel", null], ["Next", async () => pick.value, "primary"]]);
  if (!who) return;
  try { const r = await api("local/leads_csv", { who }); await importContacts(done, "leads", new File([r.csv], "leads.csv")); }
  catch (e) { toast(e.message, true); }
}
importContacts = async function (done, presetTags, ready) {
  let text = "", fileName = "";
  const SAMPLE = "Name,Mobile,Email,Tags,City\nAsha Patel,9812345678,asha@example.com,vip|builder,Vadodara\nRavi Shah,9898989898,,architect,Surat\n";
  const fileIn = h("input", { type: "file", accept: ".csv,.txt,text/csv", hidden: true });
  const fileLabel = h("b", null, "Drop a CSV file here"), glance = h("div", { class: "mute small" }, "or choose one from your computer.");
  const drop = h("div", { class: "drop" }, fileLabel, glance, h("div", { class: "row" }, btn("Choose file…", () => fileIn.click(), "small"),
    btn("Download a sample file", () => download("sample-contacts.csv", "\ufeff" + SAMPLE), "ghost small")), fileIn);
  const preview = h("div", { class: "ipreview" }), problem = h("div"), colsBox = h("div", { hidden: true }), colsForm = h("div");
  colsBox.append(h("div", { class: "sect" }, "What is in each column?"), h("p", { class: "mute small" }, "We guessed from the headings. Change any that are wrong — nothing is saved until you choose Import."), colsForm);
  const tagsIn = h("input", { placeholder: "e.g. diwali-list, builders", "aria-label": "Tags to add to everyone", value: presetTags || "" });
  const attest = h("input", { type: "checkbox" }), evidence = h("input", { placeholder: "Where did they agree? e.g. enquiry form, shop counter, site visit register", disabled: true, "aria-label": "Where they agreed" });
  attest.onchange = () => { evidence.disabled = !attest.checked; if (attest.checked) evidence.focus(); };
  const result = h("div"), err = h("div");
  const formBox = h("div", null, drop, preview, problem, colsBox, h("div", { class: "sect" }, "Tags to add to everyone (optional)"), tagsIn,
    h("label", { class: "check" }, attest, "These people agreed to get WhatsApp messages from my business"),
    h("p", { class: "mute small" }, "Tick this only if it is true — Meta restricts accounts people report. If you leave it empty, they are saved but no campaign will reach them until they message you or agree."), evidence);
  const selects = {};
  const roles = () => Object.fromEntries(Object.entries(selects).map(([hd, s]) => [hd, s.value]));
  const checkMobile = () => problem.replaceChildren(text && !Object.values(roles()).includes("mobile") ? note("None of the columns is marked as the mobile number. Choose which one holds the numbers.", "bad") : "");
  async function load(f) {
    err.replaceChildren();
    if (f.size > 8 * 1048576) return err.replaceChildren(note("That file is larger than 8 MB. Split it into smaller files and import them one by one.", "bad"));
    text = await decodeFile(f); fileName = f.name;
    const rows = parseCsv(text);
    fileLabel.textContent = f.name; glance.textContent = Math.max(rows.length - 1, 0) + " rows";
    if (!rows.length) { preview.replaceChildren(); return problem.replaceChildren(note("That file is empty.", "bad")); }
    preview.replaceChildren(h("table", null, h("thead", null, h("tr", null, rows[0].slice(0, 6).map(c => h("th", null, c)))),
      h("tbody", null, rows.slice(1, 6).map(r => h("tr", null, r.slice(0, 6).map(c => h("td", null, c)))))));
    for (const k of Object.keys(selects)) delete selects[k];
    colsForm.replaceChildren(...rows[0].map(x => x.trim()).filter(Boolean).map(hd => {
      const s = h("select", { "aria-label": `What column ${hd} holds`, onchange: checkMobile }, COLUMN_ROLES.map(([v, l]) => h("option", { value: v }, l)));
      s.value = guessColumn(hd); selects[hd] = s;
      return h("div", { class: "row colmap" }, h("b", { class: "grow" }, hd), s);
    }));
    colsBox.hidden = !Object.keys(selects).length;
    checkMobile();
  }
  fileIn.onchange = () => fileIn.files[0] && load(fileIn.files[0]);
  drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", e => { e.preventDefault(); drop.classList.remove("over"); const f = [...e.dataTransfer.files].find(x => /\.(csv|txt)$/i.test(x.name)); if (f) load(f); });
  let finished = false;
  if (ready) load(ready);
  await modal("Import contacts", h("div", null, h("p", { class: "mute" }, "From a spreadsheet saved as CSV. It needs a Mobile column; Name, Email and Tags are used when present, and any other column becomes a detail you can put in a message."), formBox, result, err),
    [["Cancel", null], ["Import", async d => {
      if (finished) return true;
      if (!text) return fieldErr(drop, "Choose a file first.");
      if (!Object.values(roles()).includes("mobile")) { checkMobile(); return undefined; }
      if (attest.checked && !evidence.value.trim()) return fieldErr(evidence, "Say where they agreed — it is kept as your record if anyone asks.");
      const mapping = {}; for (const [hd, r] of Object.entries(roles())) mapping[hd] = r === "attr" ? (attrKey(hd) ? "attr:" + attrKey(hd) : "ignore") : r;
      const data = { csv: text, source: "IMPORT", attest_consent: attest.checked, file_name: fileName, mapping, evidence: attest.checked ? evidence.value.trim() : "", _timeout: 180 };
      const tags = tagsIn.value.split(",").map(s => s.trim()).filter(Boolean); if (tags.length) data.tags = tags;
      const b = d.querySelector(".foot button:last-child"); b.disabled = true; b.textContent = "Importing…";
      try {
        const r = await api("contacts/import", data), rep = r.report || {};
        const added = Number(rep.created || 0);
        formBox.hidden = true; err.replaceChildren();
        result.replaceChildren(h("h3", null, added === 1 ? "Imported 1 contact" : `Imported ${added} contacts`),
          ...[["Added", rep.created], ["Updated", rep.updated], ["Skipped — not valid", rep.invalid], ["Marked as having agreed", rep.consent_recorded], ["Kept opted out", rep.kept_opted_out]]
            .map(([l, n]) => h("div", { class: "kvr" }, h("span", null, l), h("b", null, String(n || 0)))),
          ...(rep.errors || []).slice(0, 10).map(e => h("div", { class: "small", style: "color:var(--err-ink)" }, `Row ${e.row}: ${e.error}`)),
          Number(rep.invalid || 0) ? h("p", { class: "mute small" }, "The rows that did not import are in Import history, ready to download.") : null);
        finished = true; b.disabled = false; b.textContent = "Done"; d.querySelector(".foot button").hidden = true;
        if (done) done();
      } catch (e) { b.disabled = false; b.textContent = "Import"; err.replaceChildren(note(e.message, "bad")); }
      return undefined;
    }, "primary"]]);
};
