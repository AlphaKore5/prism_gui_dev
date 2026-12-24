// Find anything (Ctrl or ⌘ + K), the keyboard shortcuts, and the quiet look at the Inbox while another page is open.
"use strict";

function findAnything() {
  if (document.querySelector("dialog[open]")) return;
  const places = [...ORDER.map(k => [PAGES[k].title, "Page", () => go(k)]), ["New campaign", "Do", () => newCampaign()], [kept("dense") ? "Roomy rows in tables" : "Compact rows in tables", "Do", () => compactRows(!kept("dense"))], ["AI agents", "Page", () => go("automations", { sub: "agents" })],
    ...SETTINGS.map(([k, l]) => [l, "Settings", () => go("settings", { section: k })])];
  const names = Promise.all([api("templates/list").then(r => r.templates || []), api("flows/list").then(r => r.flows || []).catch(() => [])]).then(([t, f]) =>
    [...t.map(x => [x.name, "Template", () => { TPL.chip = "ALL"; TPL.cat = ""; TPL.search = x.name; go("templates"); }]), ...f.map(x => [x.name, "Flow", () => go("automations", { sub: "flows", flow_id: x.id })])]);
  const more = w => api("contacts/list", { filter: { all: [] }, search: w, limit: 8, offset: 0 }).then(r => (r.contacts || []).map(c =>
    [(c.name || "No name") + " · " + phone(c.phone), "Person", () => { CT.search = c.phone || c.name || ""; CT.chip = "all"; CT.filter = {}; CT.offset = 0; go("contacts", { contact_id: c.id }); }]));
  findBox("A page, a person, a template or a flow", places, ORDER.length + 3, { names, more, keys: shortcuts });
}
const shortcuts = () => keyList([["Ctrl or ⌘ + K", "Find anything"], ["/", "Search this page. Inside a reply: quick replies"], ["J and K", "Next and previous chat"], ["E", "Resolve the open chat"], ["Enter", "Send. Shift + Enter starts a new line"], ["Esc", "Close a box"], ["?", "This list"]]);

document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return void findAnything(); }
  if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
  const press = { "?": shortcuts, "/": () => { const s = document.querySelector("main input[type=search]"); if (s) s.focus(); } }[e.key]
    || (current === "inbox" && { j: () => stepChat(1), k: () => stepChat(-1), e: () => { const b = document.querySelector("#tbar [data-do=resolve]"); if (b) b.click(); } }[e.key.toLowerCase()]);
  if (press) { e.preventDefault(); press(); }
});
function stepChat(d) {
  const all = [...document.querySelectorAll(".clist .crow")], i = all.findIndex(n => n.classList.contains("cur")), n = all[i < 0 ? 0 : i + d];
  if (n) { n.click(); n.scrollIntoView({ block: "nearest" }); }
}

// on any other page (or in another browser tab) the unread number and the alerts still come, every half minute
setInterval(async () => {
  if (current === "inbox" || !current) return;
  try { noteUnread((await api("inbox/threads", { window: "live", limit: 100 })).conversations || []); } catch (e) { /* the next look will do */ }
}, 30000);
