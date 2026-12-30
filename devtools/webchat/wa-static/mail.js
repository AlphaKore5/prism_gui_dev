// Email Outreach on the web. The words and rules come from mail_web.py, which borrows them from the desktop.
"use strict";

async function post(route, body, headers) {
  const r = await fetch("/mail/" + route, { method: "POST", headers: { "X-Prism": TOKEN, ...headers }, body });
  if (r.status === 403) throw new Error("Your session ended. Open Prism again and sign in.");
  const j = await r.json();
  if (!j.ok) { const e = new Error(j.error || j.text || "That did not work."); e.reason = j.reason; e.field = j.field; throw e; }
  return j.reply;
}
api = (route, data = {}) => post(route, JSON.stringify(data), { "Content-Type": "application/json" });
const sendFile = (file, kind, ok) => post("upload", file, { "X-Kind": kind, "X-Filename": encodeURIComponent(file.name), "X-Done": ok ? "1" : "0" });

const VIEWS = { home: ["Overview", drawHome, "⊞ Overview"], write: ["New email", drawWrite, "🗒 New"], reminders: ["Deadline reminders", drawReminders, "🕓 Reminders"],
                accounts: ["Sending accounts", drawAccounts, "👤 Accounts"], sent: ["Sent", drawSent, "✉ Sent"] };
let view = "", turn = 0, S = null, D = null, timer = 0, serverTimer = 0;

// a button that shows it is busy and says what went wrong
async function busy(b, words, fn) {
  const was = [...b.childNodes]; b.disabled = true; b.textContent = words;
  try { return await fn(); } catch (e) { fail(e); } finally { b.disabled = false; if (b.textContent === words) b.replaceChildren(...was); }
}
// what is wrong goes under the box it is about; without such a box on this page it is said at the bottom
function at(name, text) {
  const n = document.querySelector(`main [data-f="${CSS.escape(name || "")}"]`);
  if (!n) return false;
  for (let d = n.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  fieldErr(n, text); return true;
}
const fail = e => { if (!e.field || !at(e.field, e.message)) toast(e.message, true); };
const allRight = name => { const n = document.querySelector(`main [data-f="${name}"]`); if (n && n._why) n._why(); };
// something taken off the page can be put back for six seconds
const undoable = (words, back) => toast(words, false, () => { back(); toast("Put back."); });
const denseBtn = () => btn(kept("dense") ? "Roomy rows" : "Compact rows", e => { compactRows(!kept("dense")); e.currentTarget.textContent = kept("dense") ? "Roomy rows" : "Compact rows"; }, "small");
const work = (label, words, fn, cls = "") => btn(label, e => busy(e.currentTarget, words, fn), cls);
function pickFile(accept, many) {
  return new Promise(ok => { const i = h("input", { type: "file", accept, multiple: !!many }); i.onchange = () => ok([...i.files]); i.oncancel = () => ok([]); i.click(); });
}
const setText = (id, text) => { const n = document.getElementById(id); if (n) { n.textContent = text || ""; n.hidden = !text; } };

function startMail() {
  for (const [key, [label]] of Object.entries(VIEWS)) document.getElementById("tabs").append(h("button", { type: "button", "data-tab": key, onclick: () => show(key) }, label));
  document.getElementById("bottom").replaceChildren(...Object.entries(VIEWS).map(([key, [, , label]]) => h("button", { type: "button", "data-tab": key, onclick: () => show(key) }, iconed(label))));
  document.body.classList.toggle("dense", !!kept("dense"));
  document.getElementById("find").replaceChildren(iconed("🔍 Find")); document.getElementById("find").onclick = findMail;
  document.getElementById("new").onclick = () => show("write");
  document.getElementById("change").onclick = () => show("accounts");
  const back = document.getElementById("back");
  if (EMBEDDED) { back.hidden = false; back.onclick = () => parent.postMessage({ wa: "back" }, location.origin); }
  window.addEventListener("message", e => { if (e.origin === location.origin && e.data && e.data.wa === "go") arrive(e.data.tab, e.data.args); });
  window.addEventListener("popstate", () => {
    const name = location.hash.slice(1).split("/")[0];
    document.querySelectorAll("dialog").forEach(d => d.dispatchEvent(new Event("cancel", { cancelable: true })));
    if (name !== view) show(name, "replaceState");
  });
  window.addEventListener("pagehide", () => { if (GONE && !GONE.going) fetch("/mail/rem_remove", { method: "POST", keepalive: true, headers: { "X-Prism": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ ids: [...GONE.ids] }) }); });
  const files = e => e.dataTransfer && [...e.dataTransfer.types].includes("Files"), off = () => document.body.classList.remove("dropping");
  document.addEventListener("dragover", e => { if (files(e)) { e.preventDefault(); if (DROPS[view] && !document.querySelector("dialog[open]")) document.body.classList.add("dropping"); } });
  document.addEventListener("dragleave", e => { if (!e.relatedTarget) off(); });
  document.addEventListener("drop", e => { if (!files(e)) return; e.preventDefault(); off(); if (DROPS[view] && !document.querySelector("dialog[open]")) DROPS[view]([...e.dataTransfer.files]); });
  document.addEventListener("paste", pasted);
  document.addEventListener("keydown", e => {
    if (document.querySelector("dialog[open]")) return;
    const key = e.key.toLowerCase();
    if (e.ctrlKey || e.metaKey) { const run = key === "k" ? findMail : key === "enter" && view === "write" ? sendIt : null; if (run) { e.preventDefault(); run(); } return; }
    if (e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
    const run = { "?": mailKeys, n: () => show("write"), "/": () => { const s = document.querySelector("main input[type=search]"); s ? s.focus() : findMail(); } }[key];
    if (run) { e.preventDefault(); run(); }
  });
  const [tab, sub] = location.hash.slice(1).split("/");
  arrive(tab || "home", { sub }, "replaceState");
}
const mailKeys = () => keyList([["Ctrl or ⌘ + K", "Find anything"], ["N", "New email"], ["Ctrl or ⌘ + Enter", "Review and send the mail you are writing"], ["/", "Search"], ["Esc", "Close a box"], ["?", "This list"]]);
function findMail() {
  if (document.querySelector("dialog[open]")) return;
  const pages = Object.entries(VIEWS).map(([k, [label]]) => [label, "Page", () => show(k)]);
  findBox("A page, a sent mail or a person", [...pages, ["Send to a list", "Do", async () => { await show("write"); addList(); }], ["Check my domain", "Do", () => act("compose").then(c => c && domainReport(c.senders))],
    [kept("dense") ? "Roomy rows in lists" : "Compact rows in lists", "Do", () => compactRows(!kept("dense"))], ["Download the record of sent mail", "Do", () => record().catch(fail)]], pages.length + 4, {
    names: api("reminders").then(r => r.people.map(p => [`${p.name || "No name"} · ${p.email}`, "Reminder", () => show("reminders")])),
    more: w => api("sent", { q: w, n: 8 }).then(r => r.rows.map(x => [`${x.subject || "(no subject)"} · ${x.to}`, "Sent", () => openSent(x.id)])), keys: mailKeys });
}
// files dropped on a page, or cells copied from a sheet and pasted anywhere but the message itself
const DROPS = { home: async files => { await show("write"); if (view === "write") addFiles(files); }, write: files => addFiles(files) };
function pasted(e) {
  if (view !== "write" || document.querySelector("dialog[open]") || !e.clipboardData) return;
  const text = e.clipboardData.getData("text/plain"), files = [...e.clipboardData.files], box = e.target.closest && e.target.closest("input, textarea");
  if (files.length && !text) { e.preventDefault(); return void addFiles(files); }
  if ((box && box.id !== "to") || !/[\n\t]/.test(text.trim()) || !/\S@\S/.test(text)) return;
  e.preventDefault();
  const cell = c => /[",]/.test(c) ? '"' + c.replace(/"/g, '""') + '"' : c;
  addList([new File([text.includes("\t") ? text.split(/\r?\n/).map(r => r.split("\t").map(cell).join(",")).join("\n") : text], "pasted list.csv")]);
}
// Prism Today can open any tab; "write/chat" brings the list and mail started in the chat
function arrive(tab, args, how) { return tab === "write" && args && args.sub === "chat" ? fromChat() : show(tab, how); }

async function show(name, how = "pushState") {
  if (!VIEWS[name]) name = "home";
  const mine = ++turn;
  if (EDITING && UNSAVED && !await leaveOk()) { if (how === "replaceState") history.pushState(null, "", "#" + view); return; }          // Back already moved the address
  if (mine !== turn) return;
  EDITING = UNSAVED = false; AUTO = null; clearTimeout(autoTimer);
  view = name; clearInterval(timer); clearInterval(serverTimer);
  if (location.hash !== "#" + name) history[how](null, "", "#" + name);
  document.querySelectorAll("#tabs button, #bottom button").forEach(b => { const on = b.dataset.tab === name; b.classList.toggle("cur", on); b.toggleAttribute("aria-current", on); });
  document.getElementById("where").textContent = VIEWS[name][2].slice(VIEWS[name][2].indexOf(" ") + 1);
  const tabs = document.getElementById("tabs"), cur = tabs.querySelector(".cur");
  if (cur) tabs.scrollLeft = cur.offsetLeft - tabs.offsetLeft - 40;
  document.getElementById("new").hidden = name === "write";
  const page = h("div", { class: "page" }, loading());
  document.getElementById("main").replaceChildren(page);
  return VIEWS[name][1](page).catch(e => page.replaceChildren(note(e.message, "bad")));
}

// ── overview ─────────────────────────────────────────────────────────────
async function drawHome(page) {
  S = await api("state");
  const first = S.senders[0];
  document.getElementById("blurb").textContent = (first ? `Send from ${first.address} — to` : "To") + " one person or to a whole list. You read every word before it goes.";
  if (!first) return page.replaceChildren(empty("No sending account yet. Email goes out from your own address, so Prism needs it once.", btn("Set up the sending account", () => show("accounts"), "primary plain")));
  const jobBox = h("div"), serverBox = h("div");
  page.replaceChildren(jobBox,
    S.draft ? h("div", { class: "card row" }, h("span", { class: "grow" }, `Not sent yet: ${S.draft.subject ? "“" + S.draft.subject + "”" : "a mail without a subject"}${S.draft.people ? `, ${S.draft.people} people` : ""}.`), btn("Carry on writing", () => show("write"), "small")) : null,
    S.chat ? h("div", { class: "card row" }, h("span", { class: "grow" }, `Started in Prism Today: ${S.chat.people} people${S.chat.subject ? ", “" + S.chat.subject + "”" : ""}.`), btn("Carry on here", fromChat, "small")) : null,
    h("div", { class: "two" },
      h("div", { class: "card" }, h("h3", null, "Sending account"),
        h("div", { class: "row" }, avatar(first.address), h("div", { class: "grow" }, h("b", null, first.address), h("div", { class: "mute small" }, "through " + first.host)), pill("Ready", "good")),
        S.senders.length > 1 ? h("p", { class: "mute small" }, "Also set up: " + S.senders.slice(1).map(a => a.address).join(", ")) : null,
        h("p", { class: "mute small" }, `${S.sent_today} sent today. Your password is kept encrypted.`),
        h("div", { class: "row" }, btn("Change account", () => show("accounts"), "small"), btn("Check my domain", () => domainReport(S.senders.map(a => a.address)), "small"))),
      h("div", { class: "card" }, h("h3", null, "Deadline reminders"), h("p", null, S.reminders),
        h("p", { class: "mute small" }, "Mails people the day after a deadline passes, by itself."), btn("Open reminders", () => show("reminders"), "small"))),
    h("div", { class: "card" }, h("h3", null, "Send an email"), h("div", { class: "bigpick" },
      h("button", { type: "button", onclick: () => show("write") }, "Write to one person", h("small", null, "Type the address, write it yourself or let Prism draft it.")),
      h("button", { type: "button", onclick: async () => { await show("write"); addList(); } }, "Send to a list", h("small", null, "Add a CSV. Each person gets their own copy, with their name.")))),
    serverBox,
    h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { class: "grow" }, "Sent from Prism"), S.sent_total ? btn("See all " + S.sent_total, () => show("sent"), "small") : null),
      S.sent.length ? S.sent.map(sentLine) : h("p", { class: "mute" }, "Nothing sent yet.")));
  drawJob(jobBox, S.job);
  if (S.uses_server) { drawServer(serverBox); serverTimer = setInterval(() => drawServer(serverBox), 60000); }
}

function drawJob(box, job) {
  if (!job) return box.replaceChildren();
  const done = job.sent + job.failed, words = job.wait ? `Starts in ${job.wait >= 3600 ? Math.floor(job.wait / 3600) + " h " : ""}${Math.floor(job.wait % 3600 / 60)} min ${job.wait % 60} s`
    : job.running ? `${done}/${job.total}${job.last ? " · last: " + job.last : " · signing in…"}` : job.error ? "Nothing was sent" : job.stop ? "Stopped" : "Finished";
  box.replaceChildren(h("div", { class: "card", role: "status" }, h("div", { class: "row" }, h("h3", { class: "grow" }, job.subject || "Your send"), pill(job.running ? (job.stop ? "Stopping" : "Sending") : words, job.running ? "info" : job.failed || job.error || job.stop ? "warn" : "good")),
    h("div", { class: "meter" }, h("i", { style: `width:${job.total ? 100 * done / job.total : 0}%` })),
    h("p", null, (job.running ? words + ". " : "") + `${job.sent} sent` + (job.failed ? `, ${job.failed} failed` : "") + "."),
    job.error ? note(job.error, "bad") : job.note ? h("p", { class: "bad-t small" }, job.note) : null,
    job.bad.length ? h("details", null, h("summary", null, "Which ones failed"), job.bad.map(([a, why]) => h("p", { class: "small" }, h("b", null, a), " — " + why))) : null,
    !job.running && job.left ? h("p", { class: "mute" }, `${job.left} people have not been mailed yet.`) : null,
    h("div", { class: "row" },
      job.running && !job.stop ? btn("Stop sending", async () => { await act("job", { do: "stop" }); poll(); }, "small danger") : null,
      !job.running && job.left && job.id ? btn("Write to the rest", async () => { const r = await act("job", { do: "rest" }); if (r) await startFrom(r.letter); }, "small") : null,
      !job.running && job.error ? btn("Open account setup", () => show("accounts"), "small") : null,
      !job.running ? btn("Close", async () => { await act("job", { do: "hide" }); box.replaceChildren(); }, "small") : null)));
  clearInterval(timer);
  const poll = async () => { try { const r = await api("job"); if (view !== "home") return; if (r.job && r.job.running) drawJob(box, r.job); else show("home"); } catch (e) { /* the next round asks again */ } };
  if (job.running) timer = setInterval(poll, 1500);
}

async function drawServer(box) {
  try {
    const r = await api("server");
    if (r.busy) return;
    if (!r.blasts.length) return box.replaceChildren();
    const tone = { sending: "info", paused: "warn", done: "good" };
    const run = (what, b, text) => async () => {
      if (text && !await confirmIt("Stop this send?", text, "Stop it")) return;
      if (await act("control", { do: what, id: b.id })) drawServer(box);
    };
    box.replaceChildren(h("div", { class: "card" }, h("h3", null, "On Prism's server"), r.blasts.map(b => h("div", { class: "line" },
      h("div", { class: "grow" }, h("b", null, b.subject), h("p", { class: "mute small" }, b.line), b.why ? h("p", { class: "warn-t small" }, "Paused by the server: " + b.why) : null),
      pill(b.words, tone[b.state] || ""),
      b.state === "sending" ? btn("Pause", run("pause", b), "small") : null, b.state === "paused" ? btn("Resume", run("resume", b), "small") : null,
      ["sending", "paused"].includes(b.state) ? btn("Stop", run("stop", b, "The people not mailed yet will not get it. Follow-ups stop too. This cannot be undone."), "small danger") : null))));
  } catch (e) {
    box.replaceChildren(h("div", { class: "card" }, h("h3", null, "On Prism's server"), h("p", { class: "bad-t" }, e.message), btn("Try again", () => drawServer(box), "small")));
  }
}

// ── sent ─────────────────────────────────────────────────────────────────
function dayTime(r) {
  const today = new Date(), d = new Date(r.date + "T12:00"), days = Math.round((new Date(today.toDateString()) - new Date(d.toDateString())) / 864e5);
  return (days === 0 ? "Today" : days === 1 ? "Yesterday" : days > 1 && days < 7 ? d.toLocaleDateString([], { weekday: "short" }) : d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })) + " " + String(r.time).slice(0, 5);
}
const sentLine = r => h("div", { class: "line", style: "cursor:pointer", tabindex: 0, role: "button", onclick: () => openSent(r.id), onkeydown: e => e.key === "Enter" && openSent(r.id) },
  h("div", { class: "grow" }, h("b", null, r.subject || "(no subject)"), h("p", { class: "mute small" }, r.to)), h("span", { class: "mute small" }, dayTime(r)), pill(r.result, r.tone));

async function openSent(id) {
  const e = await act("sent_one", { id });
  if (!e) return;
  const why = Object.fromEntries((e.failed || []).map(([a, w]) => [a.toLowerCase(), w])), gone = new Set((e.sent || []).map(a => a.toLowerCase()));
  info(e.subject || "(no subject)", h("div", { class: "kvs" }, h("span", null, "When"), h("b", null, dayTime(e)), h("span", null, "From"), h("b", null, e.from || "—"), h("span", null, "Result"), h("b", null, e.result),
    e.list_name ? [h("span", null, "List"), h("b", null, e.list_name)] : null, (e.attachments || []).length ? [h("span", null, "Files"), h("b", null, e.attachments.join(", "))] : null),
    h("div", { class: "mailtext" }, e.body || ""),
    h("div", { class: "people" }, table([["Person", r => (r.name ? r.name + " · " : "") + r.email], ["Result", r => { const a = (r.email || "").toLowerCase(); return why[a] ? h("span", { class: "bad-t" }, why[a]) : gone.has(a) ? "Sent" : "Not sent"; }]], e.to || [])));
}

const record = async () => download("sent-mail.csv", "\ufeff" + (await api("sent_export")).csv);
async function drawSent(page) {
  let n = 50, q = "", t = 0;
  const list = h("div", { class: "card" }), search = h("input", { type: "search", placeholder: "Search a name, address or subject…", "aria-label": "Search sent mail" });
  const draw = async () => {
    const r = await api("sent", { q, n });
    list.replaceChildren(...(r.rows.length ? r.rows.map(sentLine) : [h("p", { class: "mute" }, q ? "Nothing matches." : "Nothing sent yet.")]),
      r.total > r.rows.length ? h("div", { class: "row center" }, h("span", { class: "mute small" }, `Showing the last ${r.rows.length} of ${r.total}`), btn("Show more", () => { n += 100; draw(); }, "small")) : null);
  };
  search.oninput = () => { clearTimeout(t); t = setTimeout(() => { q = search.value; draw().catch(e => toast(e.message, true)); }, 300); };
  page.replaceChildren(h("div", { class: "bar" }, search, denseBtn(), work("Download the record", "Making it…", record)), list);
  await draw();
}

// ── sending accounts ─────────────────────────────────────────────────────
async function drawAccounts(page) {
  const list = (await api("accounts")).accounts;
  if (!list.length) list.push({ was: "", address: "", host: "", port: "", active: true, saved: false });
  const box = h("div");
  editing(); for (const e of ["input", "change"]) box.addEventListener(e, edited_);
  const firstOn = () => list.find(a => a.active);
  const draw = () => box.replaceChildren(...list.map((a, i) => {
    const say = h("p", { class: "small", role: "status" });
    const input = (key, label, more = {}) => { const n = h("input", { value: a[key] ?? "", autocomplete: "off", "data-f": i + ":" + key, ...more }); n.oninput = () => { a[key] = n.value; }; return [h("label", { class: "f" }, h("span", null, label), n), n]; };
    const [adr, adrIn] = input("address", "Email address", { type: "email", placeholder: "you@yourcompany.com" });
    const [pass, passIn] = input("password", "App password", { type: "password", placeholder: a.saved ? "Saved — leave blank to keep it" : "", autocomplete: "new-password" });
    const [host, hostIn] = input("host", "Outgoing (SMTP) server"), [port, portIn] = input("port", "Port", { inputmode: "numeric" });
    const hint = h("p", { class: "mute small" });
    const gmail = () => { hint.textContent = /@(gmail|googlemail)\./i.test(a.address) ? "Gmail needs an app password, not your normal one: Google Account → Security → 2-Step Verification → App passwords." : "Use the app password from your mail provider if it has one."; };
    gmail();
    adrIn.onchange = async () => { gmail(); try { const r = await api("smtp", { address: a.address }); if (r.host) { a.host = hostIn.value = r.host; a.port = portIn.value = r.port; } } catch (e) { /* they can type it */ } };
    return h("div", { class: "card" },
      h("div", { class: "row" }, h("h3", { class: "grow" }, a.address || "New address"), a === firstOn() ? pill("Sends by default", "good") : !a.active ? pill("Not in use", "warn") : null,
        a.active && a !== firstOn() ? btn("Send from this one by default", () => { list.splice(i, 1); list.unshift(a); edited_(); draw(); }, "small") : null,
        btn("Remove", () => { list.splice(i, 1); edited_(); draw(); undoable(`${a.address || "The new address"} is removed when you press Save.`, () => { list.splice(i, 0, a); if (view === "accounts") draw(); }); }, "small danger")),
      h("div", { class: "cols" }, adr, pass, host, port), hint,
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: a.active, onchange: e => { a.active = e.target.checked; draw(); } }), "Use this address for sending"),
      h("div", { class: "row" }, btn("Show password", e => { const hide = passIn.type === "text"; passIn.type = hide ? "password" : "text"; e.currentTarget.textContent = hide ? "Show password" : "Hide password"; }, "small"),
        btn("Test connection", async e => { say.className = "small mute"; say.textContent = "Signing in…"; const b = e.currentTarget; b.disabled = true;
          try { const r = await api("account_test", a); say.className = "small " + (r.ok ? "" : "bad-t"); say.textContent = (r.ok ? "✓ " : "") + r.say; } catch (x) { say.textContent = ""; if (!x.field || !at(i + ":" + x.field, x.message)) { say.className = "small bad-t"; say.textContent = x.message; } } b.disabled = false; }, "small"), say));
  }));
  draw();
  page.replaceChildren(h("p", { class: "mute" }, "Mail goes out from your own address. Passwords are kept encrypted. A send from Prism's server also keeps that address's password there, encrypted."), box,
    h("div", { class: "row", style: "margin:12px 0" }, btn("Add another address", () => { list.push({ was: "", address: "", host: "", port: "", active: true, saved: false }); draw(); }),
      btn("Check my domain", () => domainReport(list.map(a => a.address).filter(Boolean))), h("span", { class: "grow" }),
      work("Save", "Saving…", async () => { await api("accounts_save", { accounts: list }); UNSAVED = false; toast("Saved."); S = null; if (D) D.senders = null; show("home"); }, "primary")));
}

async function domainReport(addresses) {
  const box = h("div", null, loading("Looking up your domain's records…"));
  const shown = info("Will your mail reach the inbox?", box);
  try {
    const mark = { good: "✓", warn: "!", bad: "✕", unknown: "?" };
    box.replaceChildren(...(await api("domain", { addresses })).results.map(r => domainCard(r, mark)));
  } catch (e) { box.replaceChildren(note(e.message, "bad")); }
  return shown;
}
function domainCard(r, mark) {
  if (r.free_mail) return h("div", null, h("h4", null, r.domain), h("p", null, `${r.domain} is a free mail address (Gmail, Outlook, Yahoo…). Its provider keeps these records, so there is nothing for you to set. For larger sends, an address on your own domain does better.`));
  return h("div", null, h("h4", null, r.domain), r.provider ? h("p", { class: "mute small" }, `Mail for ${r.domain} is handled by ${r.provider}.`) : null, r.items.map(i => h("div", { class: "line" }, pill(mark[i.state] || "?", i.state === "unknown" ? "" : i.state), h("div", { class: "grow" }, h("b", null, i.name), h("p", null, i.words),
      i.found ? h("p", { class: "mute small" }, "Now: " + i.found) : null,
      i.fix ? [h("p", { class: "small" }, `Add this ${i.fix.type} record, host ${i.fix.host}:`), h("div", { class: "code" }, i.fix.value),
        btn("Copy", async e => { const b = e.currentTarget; try { await navigator.clipboard.writeText(i.fix.value); b.textContent = "Copied"; } catch (x) { toast("Select the line and copy it.", true); } }, "small")] : null))),
    h("p", { class: "mute small" }, "PTR (reverse DNS) is set by whoever owns the sending server: Google, Microsoft and Zoho already set it. You only need it on a server you run yourself, and then your hosting company sets it."));
}

// ── writing ──────────────────────────────────────────────────────────────
const freshDraft = async () => { D = blank(await api("compose")); };
function blank(c) {
  return { ...c, from: c.senders[0] || "", to: "", list: [], list_name: "", subject: "", body: "", goal: "", files: [], start_at: 0, versions: [], mode: "turns", version_note: "",
        caps: Object.fromEntries(c.senders.map((a, i) => [a, { on: i === 0, cap: c.box.daily_cap }])), info: null };
}
// the mail being written is kept on the server a moment after each change, so a closed page loses nothing
const KEEPS = ["from", "to", "list", "list_name", "subject", "body", "goal", "files", "start_at", "versions", "mode", "version_note", "caps", "policy", "copy", "server", "box"];
const started = () => !!D && !!(D.to.trim() || D.subject.trim() || D.body.trim() || D.goal.trim() || D.list.length || D.files.length);
const saveDraft = async () => { const some = started(); await api("draft", { draft: some ? Object.fromEntries(KEEPS.map(k => [k, D[k]])) : null }); return some ? undefined : ""; };
const changed = () => view === "write" ? edited_() : void inLine(saveDraft).catch(() => {});          // a list that arrives after you left the page still counts
async function openDraft() {
  if (D) return;
  const [c, r] = await Promise.all([api("compose"), api("draft")]), d = blank(c), s = r.draft;
  if (s) {
    for (const k of KEEPS) if (s[k] !== undefined && !["from", "caps", "policy", "box"].includes(k)) d[k] = s[k];
    if (d.senders.includes(s.from)) d.from = s.from;
    for (const a of d.senders) if (s.caps && s.caps[a]) d.caps[a] = s.caps[a];
    Object.assign(d.policy, s.policy); Object.assign(d.box, s.box);
    for (const o of [d, d.box]) if (o.start_at && o.start_at < Date.now() / 1000) o.start_at = 0;
    d.server = d.server || d.only_server;
    d.again = s.saved_at;
    if (r.lost.length) toast(`${r.lost.join(", ")} is no longer here. Attach it again.`, true);
  }
  D = d;
}
async function clearDraft() {
  const was = D; clearTimeout(autoTimer); UNSAVED = false; D = null;
  try { await inLine(() => api("draft", { draft: null })); } catch (e) { D = was; return fail(e); }
  await show("write");
  undoable("Cleared.", async () => { D = was; await show("write"); changed(); });
}
async function startFrom(letter) {
  await openDraft();
  if (started() && !await confirmIt("Replace what you were writing?", "The mail on the New email page is replaced by this one.", "Replace it")) return;
  await freshDraft();
  for (const k of ["list", "list_name", "subject", "body", "goal", "files"]) if (letter[k]) D[k] = letter[k];
  if (letter.from && D.senders.includes(letter.from)) D.from = letter.from;
  D.versions = (letter.versions || []).map(v => ({ ...v, on: true }));
  if (D.versions.length) D.server = true;
  await show("write"); changed();
}
async function fromChat() { try { await startFrom(await api("from_chat")); } catch (e) { toast(e.message, true); } }

const payload = () => ({ from: D.from, to: D.to, list: D.list, list_name: D.list_name, subject: D.subject, body: D.body, goal: D.goal, files: D.files.map(f => f.id), policy: D.policy, copy: D.copy,
  start_at: D.start_at, server: D.server, box: D.box, mode: D.mode, versions: D.versions.filter(v => v.on).map(v => ({ subject: v.subject, body: v.body })),
  rotation: Object.fromEntries(Object.entries(D.caps).filter(([, c]) => c.on).map(([a, c]) => [a, c.cap])) });

let lookTimer = 0, lookNo = 0;
function look(now, quiet) { if (!quiet) changed(); clearTimeout(lookTimer); lookTimer = setTimeout(lookNow, now ? 0 : 350); }
async function lookNow() {
  const no = ++lookNo;
  try {
    const r = await api("look", payload());
    if (no !== lookNo || view !== "write") return;                       // an older answer never replaces a newer one
    setText("who", r.who); setText("pace", r.pace); setText("paceSum", r.summary); setText("rotWords", r.rotation); setText("rotWarn", r.rotation_warn);
    setText("verWords", r.versions); setText("srvToday", r.server_today); setText("why", r.ready ? "" : r.why);
    setText("today", D.server ? "" : `${r.sent_today} sent today from this address.`);
    const b = document.getElementById("send"); if (!b.disabled) b.textContent = r.button; b.classList.toggle("idle", !r.ready); b.title = r.why;
    setText("unread", document.activeElement.id === "to" ? "" : r.unread);
  } catch (e) { setText("why", e.message); }
}

async function addList(files) {
  for (const f of files || await pickFile(".csv,text/csv")) try {
    const r = await sendFile(f, "list"), have = new Set(D.list.map(p => p.email)), fresh = r.list.filter(p => !have.has(p.email));
    D.list.push(...fresh); D.list_name = D.list_name && D.list_name !== r.name ? D.list_name + ", " + r.name : r.name;
    toast(`${fresh.length} people added from ${r.name}.`);
    allRight("to");
  } catch (e) { toast(e.message, true); }
  drawPeople(); look(true);
}
async function fromLeads() {
  let sets; try { sets = (await api("from_leads", {})).sets; } catch (e) { return toast(e.message, true); }
  const add = async who => { try {
    const r = await api("from_leads", { who }), have = new Set(D.list.map(p => p.email)), fresh = r.list.filter(p => !have.has(p.email));
    D.list.push(...fresh); D.list_name = D.list_name || r.name; toast(`${fresh.length} people added from Leads.`); allRight("to"); drawPeople(); look(true);
  } catch (e) { toast(e.message, true); } };
  const pick = h("select", { "aria-label": "Which leads" }, sets.map(s => h("option", { value: s.who, disabled: !s.people }, `${s.name} (${s.people} with an e-mail)`)));
  await modal("Add people from Leads", h("div", null, h("p", { class: "mute" }, "Only people with an e-mail address are added. Those you removed or marked do not contact stay out."), pick),
    [["Cancel", null], ["Add them", async () => { await add(pick.value); return true; }, "primary"]]);
}
async function addFiles(files) {
  for (const f of files || await pickFile("", true)) try {
    const r = await sendFile(f, "file");
    if (r.list) { const have = new Set(D.list.map(p => p.email)); D.list.push(...r.list.filter(p => !have.has(p.email))); D.list_name = D.list_name || r.name; toast(`${r.name} is a list, so its people were added.`); }
    else D.files.push(r.file);
  } catch (e) { toast(e.message, true); }
  drawPeople(); drawFiles(); look(true);
}
function drawFiles() {
  const box = document.getElementById("files"); if (!box) return;
  box.replaceChildren(...D.files.map(f => h("span", { class: "chip" }, `${f.name} · ${f.size > 1e6 ? (f.size / 1e6).toFixed(1) + " MB" : Math.ceil(f.size / 1e3) + " KB"}`,
    h("button", { type: "button", "aria-label": "Remove " + f.name, onclick: () => { takeOff("files", D.files.filter(x => x !== f), f.name + " taken off."); drawFiles(); } }, icon("x")))));
}
// take people or files off the mail, with six seconds to change your mind
function takeOff(key, left, words) {
  const mail = D, was = D[key], name = D.list_name;
  D[key] = left; if (!D.list.length) D.list_name = "";
  drawPeople(); look(true);
  undoable(words, () => { if (D !== mail) return; D[key] = was; D.list_name = name; drawPeople(); drawFiles(); look(true); });
}
function drawPeople() {
  const box = document.getElementById("people"), picked = new Set(), SHOWN = 300;
  if (!box) return;
  if (!D.list.length) return box.replaceChildren();
  const rm = btn("Remove selected", () => takeOff("list", D.list.filter(p => !picked.has(p.email)), `${picked.size} taken off this mail.`), "small"); rm.disabled = true;
  box.replaceChildren(h("div", { class: "people" }, table([["", p => h("input", { type: "checkbox", "aria-label": "Select " + p.email, onchange: e => { e.target.checked ? picked.add(p.email) : picked.delete(p.email); rm.disabled = !picked.size; } })],
      ["Name", p => p.name || "—"], ["Email", p => p.email]], D.list.slice(0, SHOWN))),
    h("div", { class: "row" }, D.list.length > SHOWN ? h("span", { class: "mute small" }, `Showing ${SHOWN} of ${D.list.length}`) : null, rm,
      btn("Clear the list", () => takeOff("list", [], `${D.list.length} taken off this mail.`), "small"), denseBtn()));
}

async function checkList() {
  const r = await api("list_check", payload());
  const words = Array.isArray(r.words) ? r.words.join(" ") : r.words;
  await modal("Your list, checked", h("div", null, h("p", { style: "white-space:pre-wrap" }, words), r.bad.length ? h("div", { class: "people" }, table([["Address", b => b.email], ["Why", b => b.why]], r.bad.slice(0, 300))) : null),
    [["Close", null], ...(r.bad.length ? [[`Remove the ${r.bad.length} bad ones`, () => {
      const mail = D, to = D.to, set = v => { D.to = v; const n = document.getElementById("to"); if (n) n.value = v; };
      set(r.kept.to); takeOff("list", r.kept.list, `${r.bad.length} taken off.`);
      const undo = document.querySelector("#toast .undo"); undo.addEventListener("click", () => { if (D === mail) { set(to); look(true); } }); return true; }, "primary"]] : [])]);
}
async function findAddress() {
  const r = await api("find", { who: D.goal });
  let chosen = r.found.map(() => false); chosen[0] = true;
  await modal("Found on the web", h("div", null, h("p", { class: "mute" }, "Check it is the right one before you send."), r.found.map((f, i) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: i === 0, onchange: e => { chosen[i] = e.target.checked; } }), h("span", null, h("b", null, f.email), f.what ? " — " + f.what : "")))),
    [["Cancel", null], ["Use it", () => { const add = r.found.filter((_, i) => chosen[i]).map(f => f.email); D.to = [D.to.trim().replace(/[,;]$/, ""), ...add].filter(Boolean).join(", "); document.getElementById("to").value = D.to; look(true); return true; }, "primary"]]);
}
// the mail exactly as one person gets it, and who to look at it as
function previewBox(mail, all) {
  const box = h("div");
  const draw = async i => { try {
    const r = await api("preview", { ...mail, person: i });
    box.replaceChildren(h("div", { class: "kvs" }, h("span", null, "To"), h("b", null, (r.name ? r.name + " · " : "") + r.to), h("span", null, "From"), h("b", null, r.from), h("span", null, "Files"), h("b", null, r.files.join(", ") || "none")),
      ...r.mails.map(m => h("div", null, h("h4", null, m.title), h("div", { class: "mailtext" }, h("b", null, m.subject || "(no subject)"), "\n\n" + m.body))));
  } catch (e) { box.replaceChildren(note(e.message, "bad")); } };
  draw(0);
  return [all.length > 1 ? h("label", { class: "f" }, h("span", null, "Preview as"), h("select", { onchange: e => draw(+e.target.value) }, all.slice(0, 200).map((p, i) => h("option", { value: i }, p.name || p.email)))) : null, box];
}
const previewAs = () => info("Preview", previewBox(payload(), [...D.list]));

const localTime = s => s ? new Date(s * 1000 - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16) : "";
// a number or tick bound to one value of the draft
function num(obj, key, label, more = {}, unit = 1) {
  const n = h("input", { type: "number", value: obj[key] / unit, ...more, ...(key === "max_per_day" ? { "data-f": "per_day" } : {}) }); n.oninput = () => { obj[key] = (Number(n.value) || 0) * unit; look(); };
  return h("label", { class: "f" }, h("span", null, label), n);
}
const tick = (obj, key, label, after) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!obj[key], onchange: e => { obj[key] = e.target.checked; after ? after() : look(true); } }), label);
const startBox = obj => { const n = h("input", { type: "datetime-local", value: localTime(obj.start_at), onchange: () => { obj.start_at = n.value ? new Date(n.value).getTime() / 1000 : 0; look(true); } }); return h("label", { class: "f" }, h("span", null, "Start at (leave empty to start now)"), n); };

async function drawWrite(page) {
  await openDraft();
  editing(saveDraft); const again = D.again; D.again = 0;
  if (!D.senders || !D.senders.length) {
    const c = await api("compose");
    D.senders = c.senders; D.caps = Object.fromEntries(c.senders.map((a, i) => [a, D.caps[a] || { on: i === 0, cap: D.box.daily_cap }]));
    if (!c.senders.includes(D.from)) D.from = c.senders[0] || "";
  }
  if (!D.senders.length) return page.replaceChildren(empty("Set up the sending account first.", btn("Set up the sending account", () => show("accounts"), "primary plain")));
  const bind = (key, n, after) => { n.value = D[key]; n.oninput = () => { D[key] = n.value; if (after) after(); look(); }; return n; };
  const dropVersions = () => { if (D.versions.length) { D.versions = []; D.version_note = "Cleared, because the message changed."; drawVersions(); } };
  const subject = bind("subject", h("input", { id: "subject", "data-f": "subject" }), dropVersions), body = bind("body", h("textarea", { id: "body", "data-f": "body", rows: 11 }), dropVersions);
  const goal = bind("goal", h("textarea", { "data-f": "goal", rows: 2, placeholder: "For example: tell our customers about the new catalogue, invite them to the stall on Friday" }));
  const to = bind("to", h("input", { id: "to", "data-f": "to", placeholder: "asha@example.com, ravi@example.com", autocomplete: "off", onblur: () => look(true, true) }));
  const writeIt = async () => {
    if (!D.goal.trim()) return void at("goal", "Say what the email should say here first.");
    if ((D.subject || D.body) && !await confirmIt("Replace the message?", "What you have written is replaced by the new draft.", "Replace it")) return;
    const r = await api("write", { goal: D.goal, files: D.files.map(f => f.id) });
    D.subject = subject.value = r.subject; D.body = body.value = r.body; dropVersions(); allRight("subject"); allRight("body"); look(true); toast("Draft ready. Read it before you send.");
  };
  page.replaceChildren(
    again ? h("div", { class: "note row" }, h("span", { class: "grow" }, "Carrying on from what you wrote, " + dateTime(again * 1000) + "."), btn("Start again", clearDraft, "small")) : null,
    h("div", { class: "card" }, h("h3", null, "Who gets it"),
      D.senders.length > 1 ? h("label", { class: "f" }, h("span", null, "From"), h("select", { onchange: e => { D.from = e.target.value; look(true); } }, D.senders.map(a => h("option", { value: a, selected: a === D.from }, a)))) : null,
      h("label", { class: "f" }, h("span", null, "To"), to, h("small", { id: "unread", class: "why soft", role: "status", hidden: true })),
      h("div", { class: "row" }, btn("⇪ Add a list (CSV)", () => addList(), "small"), btn("＋ From Leads", fromLeads, "small"), work("Check list", "Checking…", checkList, "small"), work("🔍 Don't know the address? Search the web", "Searching…", findAddress, "small")),
      h("p", { class: "mute small" }, "Or drop a list or a file anywhere on this page, or paste names and addresses copied from a sheet."), h("p", { id: "who", class: "mute" }), h("div", { id: "people" })),
    h("div", { class: "card" }, h("h3", null, "What it says"),
      h("label", { class: "f" }, h("span", null, "What should it say? (also used to search for an address)"), goal),
      work("✧ Write it for me", "Writing…", writeIt, "small"), D.can_write ? null : h("span", { class: "mute small" }, " Needs your Prism key."),
      h("label", { class: "f" }, h("span", null, "Subject"), subject), h("label", { class: "f" }, h("span", null, "Message"), body, h("small", null, "{name} becomes each person's name.")),
      h("div", { class: "row" }, btn("📎 Attach files", () => addFiles(), "small"), btn("Preview", previewAs, "small"), work("Send me a test", "Sending…", async () => toast((await api("test", payload())).say), "small"), btn("Check my domain", () => domainReport([D.from]), "small")),
      h("div", { id: "files", style: "margin-top:8px" })),
    h("div", { id: "paceCard" }),
    h("div", { class: "sendbar" }, h("div", { class: "grow" }, h("span", { id: "why", class: "warn-t" }), h("span", { id: "paceSum", class: "mute small", style: "display:block" }), savedNote()),
      btn("Clear all", clearDraft, "small"), h("button", { id: "send", type: "button", class: "primary plain idle", onclick: sendIt }, "Send")));
  drawPeople(); drawFiles(); drawPace(); look(true, true);
}

function drawPace() {
  const box = document.getElementById("paceCard"), b = D.box;
  if (!box) return;
  const again = () => { drawPace(); look(true); };
  const inner = D.server ? serverSettings(b, again) : [
    h("div", { class: "cols" }, num(D.policy, "gap_seconds", "Wait between mails (seconds)", { min: 0.5, step: 0.5 }), num(D.policy, "jitter_seconds", "Plus a random extra, up to (seconds)", { min: 0 }),
      num(D.policy, "max_per_run", "Each press sends (0 = everyone)", { min: 0 }), num(D.policy, "max_per_day", "Per day (0 = no limit)", { min: 0 })),
    startBox(D), tick(D, "copy", "Keep a copy in the Sent folder"), h("p", { id: "today", class: "mute small" })];
  const open = box.querySelector("details") ? box.querySelector("details").open : D.server || D.pace_open;
  box.replaceChildren(h("details", { class: "card", open }, h("summary", null, "Pace and limits", h("small", null, D.server ? "from Prism's server" : "from this web page's server")),
    D.only_server ? null : h("div", { class: "toggle" }, h("span", null, h("b", null, "Send from Prism's server"), h("small", null, "Office hours, daily limit, follow-ups, several addresses and versions.")),
      h("input", { type: "checkbox", role: "switch", "aria-label": "Send from Prism's server", checked: D.server, onchange: e => { D.server = e.target.checked; again(); } })),
    inner, h("p", { id: "pace", class: "mute" })));
  if (D.server) { drawVersions(); if (!D.info) loadServerInfo(); }
}
async function loadServerInfo() {
  D.info = {};
  try { D.info = await api("server_info"); } catch (e) { D.info = { error: e.message }; }
  const plan = D.info.plan; setText("planWords", D.info.error ? "Prism's server: " + D.info.error : plan && plan.plan_name ? `Your outreach plan: ${plan.plan_name}.` : "");
  look(true, true);
}

function serverSettings(b, again) {
  const same = p => p && b.start_hour === p[1] && b.end_hour === p[2] && String(b.days) === String(p[0]);
  const at = b.custom ? D.presets.length - 1 : Math.max(0, D.presets.findIndex(([, p]) => same(p))), preset = same(D.presets[at][1]) || b.custom ? at : D.presets.length - 1;
  const hour = (key, label, from, to) => h("label", { class: "f" }, h("span", null, label), h("select", { "data-f": key === "end_hour" ? "hours" : null, onchange: e => { b[key] = +e.target.value; b.custom = true; again(); } },
    Array.from({ length: to - from + 1 }, (_, i) => h("option", { value: i + from, selected: b[key] === i + from }, String(i + from).padStart(2, "0") + ":00"))));
  const follow = (f, i) => {
    const s = h("input", { value: f.subject || "", placeholder: "Subject — leave empty to reply in the same thread (Re: …)", "aria-label": "Follow-up subject" }), t = h("textarea", { rows: 3, placeholder: "Hi {name}, just following up on my last e-mail…", "aria-label": "Follow-up text", "data-f": "follow" + i }, f.body || "");
    s.oninput = () => { f.subject = s.value; look(); }; t.oninput = () => { f.body = t.value; look(); };
    return h("div", { class: "flow-node" }, h("div", { class: "row" }, h("b", { class: "grow" }, `Follow-up ${i + 1}`), btn("Remove", () => { b.followups.splice(i, 1); again(); undoable(`Follow-up ${i + 1} removed.`, () => { b.followups.splice(i, 0, f); again(); }); }, "small")),
      num(f, "after_days", "Days later, if they have not replied", { min: 1, max: 60 }), s, h("div", { style: "height:6px" }), t);
  };
  return [h("p", { id: "planWords", class: "mute small", hidden: true }),
    h("h4", null, "When"), h("div", { class: "cols" }, startBox(b),
      h("label", { class: "f" }, h("span", null, "Time zone"), h("select", { onchange: e => { b.timezone = e.target.value; look(true); } }, D.zones.map(([l, z]) => h("option", { value: z, selected: z === b.timezone }, l)))),
      h("label", { class: "f" }, h("span", null, "Send during"), h("select", { onchange: e => { const p = D.presets[e.target.value][1]; b.custom = !p; if (p) [b.days, b.start_hour, b.end_hour] = [[...p[0]], p[1], p[2]]; again(); } }, D.presets.map(([l], i) => h("option", { value: i, selected: i === preset }, l)))),
      preset === D.presets.length - 1 ? [hour("start_hour", "From", 0, 23), hour("end_hour", "Until", 1, 24)] : null),
    preset === D.presets.length - 1 ? h("div", { class: "dayticks", "data-f": "days" }, D.days.map((d, i) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: b.days.includes(i), onchange: e => { b.days = e.target.checked ? [...b.days, i].sort() : b.days.filter(x => x !== i); look(true); } }), d))) : null,
    h("h4", null, "Speed"), h("div", { class: "cols" }, num(b, "daily_cap", "Up to, a day (0 = no limit)", { min: 0, onchange: again }), num(b, "gap_min_seconds", "Wait from (minutes)", { min: 0.5, step: 0.5 }, 60), num(b, "gap_max_seconds", "to (minutes)", { min: 0.5, step: 0.5 }, 60)),
    b.daily_cap > D.safe_a_day || !b.daily_cap ? h("p", { class: "warn-t small" }, `Above ${D.safe_a_day} a day, mail from a normal address starts landing in spam.`) : null, h("p", { id: "srvToday", class: "mute small", hidden: true }),
    D.senders.length > 1 ? [h("h4", null, "Send from several addresses"), h("div", { "data-f": "rotation" }, D.senders.map(a => { const c = D.caps[a]; return h("div", { class: "row" }, h("label", { class: "check grow" }, h("input", { type: "checkbox", checked: c.on, onchange: e => { c.on = e.target.checked; look(true); } }), a),
        h("input", { type: "number", min: 0, value: c.cap, style: "width:90px", "aria-label": "E-mails a day from " + a, oninput: e => { c.cap = +e.target.value || 0; look(); } }), h("span", { class: "mute small" }, "a day")); })),
      h("div", { class: "seg2" }, [["turns", "Take turns"], ["random", "At random"]].map(([k, l]) => h("button", { type: "button", class: D.mode === k ? "cur" : "", onclick: () => { D.mode = k; again(); } }, l))),
      h("p", { id: "rotWords", class: "mute small" }), h("p", { id: "rotWarn", class: "warn-t small" })] : null,
    h("h4", null, "Safety"), num(b, "bounce_pause_percent", "Pause when more than this % bounce (0 = never)", { min: 0, max: 50 }), tick(b, "one_click_unsubscribe", "One-click unsubscribe"), tick(b, "copy_to_sent", "Keep a copy in the Sent folder"),
    h("h4", null, "Versions"), h("p", { class: "mute small" }, "The same message in other words, so a big list does not all get the same text."), h("div", { id: "versions", "data-f": "versions" }), h("p", { id: "verWords", class: "mute small" }),
    h("h4", null, "Follow-ups"), h("div", { "data-f": "followups" }, b.followups.map(follow)), b.followups.length < D.max_followups ? btn("+ Add a follow-up", () => { b.followups.push({ after_days: 3, subject: "", body: "" }); again(); }, "small") : null,
    b.followups.length ? tick(b, "stop_on_auto_reply", "Also stop on an out-of-office reply") : null];
}
function drawVersions() {
  const box = document.getElementById("versions");
  if (!box) return;
  box.replaceChildren(work(D.versions.length ? "Make them again" : "Make 5 versions", "Writing…", async () => {
      const text = D.subject + "\n" + D.body, r = await api("versions", { subject: D.subject, body: D.body });
      if (text !== D.subject + "\n" + D.body) return toast("The message changed meanwhile, so these were not used.", true);
      D.versions = r.found.map(v => ({ ...v, on: v.ok })); D.version_note = r.say; drawVersions(); look(true);
    }, "small"), D.version_note ? h("span", { class: "mute small" }, " " + D.version_note) : null,
    ...D.versions.map((v, i) => h("details", { class: "flow-node" }, h("summary", null, h("input", { type: "checkbox", checked: v.on, "aria-label": "Use version " + (i + 2), onclick: e => e.stopPropagation(), onchange: e => { v.on = e.target.checked; look(true); } }), " " + v.subject,
      v.ok ? null : h("span", { class: "warn-t small" }, ` Changed a fact (${[...(v.missing || []), ...(v.added || [])].join(", ")})`)), h("div", { style: "white-space:pre-wrap;margin-top:8px" }, v.body))));
}

// Send is the last look: who, how, what looks wrong, and the mail itself. Nothing goes before "Yes, send".
function sendIt() {
  const b = document.getElementById("send");
  if (!b || b.disabled) return;
  return busy(b, "Checking…", async () => {
    const mail = payload(), all = [...D.list], state = await api("look", mail);
    if (!state.ready) { let shown = false; for (const [box, words] of [...state.wrong].reverse()) shown = at(box, words) || shown; if (!shown) toast(state.why, true); return; }          // the first one last, so it has the cursor
    const q = await api("ask", mail), checked = h("p", { class: "mute small", role: "status" }, "Checking the addresses…"), said = h("p", { class: "small", role: "status" });
    api("list_check", mail).then(r => checked.replaceChildren(...(r.bad.length
      ? [h("span", { class: "warn-t" }, `${r.bad.length} ${r.bad.length === 1 ? "address looks" : "addresses look"} wrong: ${r.bad.slice(0, 3).map(x => x.email).join(", ")}${r.bad.length > 3 ? " …" : ""} `), btn("Look at them", e => { e.currentTarget.closest("dialog").querySelector(".foot button").click(); checkList().catch(fail); }, "small")]
      : ["✓ The addresses look right."]))).catch(() => { checked.textContent = "The addresses could not be checked just now."; });
    const yes = await modal("Review: " + q.title, h("div", null, h("div", { class: "kvs" }, q.lines.map(([k, v]) => [h("span", null, k), h("b", null, v)])),
      q.warn.map(w => note(w, "warn")), checked, h("h4", null, "What they will get"), previewBox(mail, all), h("p", { class: "mute" }, q.note), said),
      [["Not yet", false], ["Send me a test", async d => { const t = d.querySelectorAll(".foot button")[1]; t.disabled = true; said.className = "small mute"; said.textContent = "Sending a test…";
        try { said.textContent = "✓ " + (await api("test", mail)).say; } catch (e) { said.className = "small bad-t"; said.textContent = e.message; } t.disabled = false; said.scrollIntoView({ block: "nearest" }); }], ["Yes, send", true, "primary"]]);
    if (!yes) return;
    b.textContent = "Sending…"; await autoSave();          // nothing may be kept again after the send has cleared it
    clearTimeout(autoTimer); await LINE.catch(() => {});
    const r = await api("send", { id: q.id });
    if (r.started) { UNSAVED = false; D = null; }
    if (r.say) await info(r.warn ? "Handed over, with a note" : r.started ? "Handed over" : "Not handed over", h("p", null, r.say));
    if (r.started) show("home");
  }).finally(() => { if (D && view === "write") look(true, true); });
}

// ── deadline reminders ───────────────────────────────────────────────────
// people taken off the list wait six seconds before it is done, so Undo keeps everything known about them
let GONE = null;
async function removeNow() {
  const one = GONE;
  if (!one) return;
  clearTimeout(one.timer);
  try { await (one.going = one.going || api("rem_remove", { ids: [...one.ids] })); } catch (e) { toast("They could not be removed: " + e.message, true); }
  if (GONE === one) GONE = null;
}
async function drawReminders(page, given) {
  const r = given || await api("reminders"), M = r, picked = new Set();
  if (GONE) r.people = r.people.filter(p => !GONE.ids.has(p.id));
  const again = x => drawReminders(page, x);
  // a change that makes someone late now is saved only after a yes, because it mails them
  const change = async (route, data) => {
    try {
      await removeNow();
      let x = await api(route, data);
      if (x.late) { if (!await confirmIt("Mail them now?", `${x.late} ${x.late === 1 ? "person is" : "people are"} already past the deadline and will be mailed now.`, "Save and mail")) return again(await api("reminders")); x = await api(route, { ...data, ok: true }); }
      if (x.say) toast(x.say);
      again(x);
    } catch (e) { if (e.field && at(e.field, e.message)) return; toast(e.message, true); again(await api("reminders")); }
  };
  const read = () => ({ about: M.about, details: M.details, subject: M.subject, body: M.body, sender: M.sender, where: M.where });
  let t = 0, saving = Promise.resolve();
  const save = () => { clearTimeout(t); t = 0; const now = read(); return saving = saving.catch(() => 0).then(() => api("rem_save", now)).then(() => savedWords("Saved " + timeNow())); };
  const later = () => { savedWords("Saving…"); clearTimeout(t); t = setTimeout(() => save().catch(e => toast(e.message, true)), 600); };
  const flush = () => t ? save() : saving;
  const text = (key, n) => { n.value = M[key]; n.disabled = M.on; n.dataset.f = key; n.oninput = () => { M[key] = n.value; later(); }; n.onblur = () => { if (t) save().catch(e => toast(e.message, true)); }; return n; };
  const pick = (key, options) => h("select", { disabled: M.on, onchange: e => { M[key] = e.target.value; save().catch(x => toast(x.message, true)); } }, options.map(([v, l]) => h("option", { value: v, selected: v === M[key] }, l)));
  const subject = text("subject", h("input")), body = text("body", h("textarea", { rows: 8 }));
  const write = async () => {
    await flush();
    if (!M.details.trim()) return void at("details", "Say what the mail is and why it is sent first.");
    if ((M.subject || M.body) && !await confirmIt("Replace the message?", "What is written now is replaced by the new draft.", "Replace it")) return;
    const d = await api("rem_write", { about: M.about, details: M.details });
    M.subject = subject.value = d.subject; M.body = body.value = d.body; allRight("subject"); allRight("body"); await save(); toast("Draft ready. Read it before you switch on.");
  };
  const turn = async () => {
    await flush(); await removeNow();
    let x = await api("rem_switch", { on: !M.on });
    if (x.ask) {
      if (!await modal("Switch reminders on?", h("div", null, h("div", { class: "kvs" }, h("span", null, "From"), h("b", null, x.ask.from), h("span", null, "Subject"), h("b", null, x.ask.subject)), h("p", null, x.ask.how)), [["Not yet", false], ["Switch on", true, "primary"]])) return;
      x = await api("rem_switch", { on: true, ok: true });
    }
    toast(x.say); again(x); setTimeout(() => view === "reminders" && !document.activeElement.closest("main input, main textarea") && again(null), 3000);
  };
  const importCsv = async given => { const [f] = given || await pickFile(".csv,text/csv"); if (!f) return; await removeNow(); let x = await sendFile(f, "people");
    if (x.late) { if (!await confirmIt("Mail them now?", `${x.late} of them are already past the deadline and will be mailed now.`, "Add and mail")) return; x = await sendFile(f, "people", true); } toast(x.say); again(x); };
  DROPS.reminders = files => importCsv(files).catch(fail);
  const add = { name: h("input", { placeholder: "Name", "aria-label": "Name" }), email: h("input", { type: "email", placeholder: "Email", "aria-label": "Email", "data-f": "add_email" }), deadline: h("input", { placeholder: "Deadline, e.g. 05/12/2026", "aria-label": "Deadline, day first", "data-f": "add_deadline" }) };
  const rm = btn("Remove selected", async () => {
    await removeNow();
    const one = GONE = { ids: new Set(picked), timer: setTimeout(removeNow, 6000) };
    again(await api("reminders"));
    toast(`${one.ids.size} taken off the reminder list.`, false, async () => { if (GONE !== one || one.going) return toast("Too late, it is already done.", true); clearTimeout(one.timer); GONE = null; toast("Put back."); if (view === "reminders") again(await api("reminders")); });
  }, "small"), retry = btn("Try again", () => change("rem_retry", { ids: [...picked] }), "small");
  const marks = () => { rm.disabled = !picked.size; retry.disabled = !r.people.some(p => picked.has(p.id) && p.retry); };
  const cell = (p, key) => { const n = h("input", { value: p[key], disabled: p.busy, "aria-label": `${capital(key)} of ${p.name || p.email}` }); n.onchange = () => change("rem_edit", { id: p.id, field: key, value: n.value }); return n; };
  page.replaceChildren(
    h("div", { class: "card" }, h("div", { class: "row" }, h("div", { class: "grow" }, h("h3", null, "Reminders are " + (M.on ? "on" : "off")), h("p", { class: "mute", style: "margin:0" }, "Each person is mailed once, the day after their deadline, unless you tick Done.")),
        M.on ? work("Check now", "Checking…", async () => { toast((await api("rem_check")).say); setTimeout(() => view === "reminders" && again(null), 2500); }, "small") : null, work(M.on ? "Switch off" : "Switch on", "One moment…", turn, M.on ? "" : "primary")),
      M.status ? h("p", { class: "warn-t" }, M.status) : M.last_check ? h("p", { class: "mute small" }, "Last check: " + M.last_check) : null),
    h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { class: "grow" }, "The message"), savedNote()), M.on ? h("p", { class: "mute small" }, "Switch reminders off to change the message.") : null,
      h("div", { class: "cols" }, h("label", { class: "f" }, h("span", null, "What is the deadline about?"), pick("about", M.abouts)), M.senders.length > 1 ? h("label", { class: "f" }, h("span", null, "Send from"), pick("sender", M.senders.map(a => [a, a]))) : null),
      h("label", { class: "f" }, h("span", null, "What is the mail, and why is it sent?"), text("details", h("textarea", { rows: 2, placeholder: "For example: payment for our invoice is due in 30 days; ask politely for it to be cleared." }))),
      M.on ? null : work("✧ Write the message with AI", "Writing…", write, "small"),
      h("label", { class: "f" }, h("span", null, "Subject"), subject), h("label", { class: "f" }, h("span", null, "Message"), body, h("small", null, "{name}, {deadline} and {days_late} are filled in for each person.")),
      h("div", { class: "toggle" }, h("span", null, h("b", null, "Send from Prism's server"), h("small", null, "So reminders go even when Prism is closed.")),
        h("input", { type: "checkbox", role: "switch", "aria-label": "Send from Prism's server", checked: M.where === "server", disabled: M.on, onchange: e => { M.where = e.target.checked ? "server" : "pc"; save().catch(x => toast(x.message, true)); } }))),
    h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { class: "grow" }, "People"), work("⇪ Import a CSV", "Reading…", () => importCsv(), "small"), denseBtn()),
      h("form", { class: "cols", novalidate: true, "data-f": "people", onsubmit: e => { e.preventDefault(); change("rem_add", { name: add.name.value, email: add.email.value, deadline: add.deadline.value }); } }, add.name, add.email, add.deadline, h("button", { type: "submit" }, "Add person")),
      h("div", { class: "remt", style: "margin:10px 0; overflow-x:auto" }, table([["", p => h("input", { type: "checkbox", "aria-label": "Select " + (p.name || p.email), onchange: e => { e.target.checked ? picked.add(p.id) : picked.delete(p.id); marks(); } })],
        ["Name", p => cell(p, "name")], ["Email", p => cell(p, "email")], ["Deadline", p => cell(p, "deadline")],
        ["Done", p => h("input", { type: "checkbox", checked: p.done, disabled: p.busy, "aria-label": "Done: " + (p.name || p.email), onchange: e => change("rem_edit", { id: p.id, field: "done", value: e.target.checked }) })],
        ["Status", p => h("span", { class: p.tone === "bad" ? "bad-t" : "" }, p.status)]], r.people)),
      r.people.length ? h("div", { class: "row" }, rm, retry) : null));
  marks();
}
