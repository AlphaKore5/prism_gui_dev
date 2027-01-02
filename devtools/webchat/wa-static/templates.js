// The Templates tab as the desktop's templates_page.py and template_dialogs.py: a summary line, status chips, search, a
// category filter, numbers per template (templates/stats), Meta's refusal in words, "Fix with AI" (templates/rewrite),
// the ready-made library by industry, and "Write with AI" with category, tone, goal and language.
"use strict";

const TPL_STATUS = { APPROVED: ["Approved", "good"], PENDING: ["In review", "info"], REJECTED: ["Rejected", "bad"], PAUSED: ["Paused", "warn"],
  DISABLED: ["Disabled", "bad"], IN_APPEAL: ["In appeal", "info"], DRAFT: ["Not sent yet", ""] };
const REJECT_WORDS = {
  INVALID_FORMAT: "Meta found a formatting problem — usually a variable at the very start or end, variables out of order, or a sample value missing.",
  ABUSIVE_CONTENT: "Meta read the wording as abusive or threatening. Soften it and send it again.",
  TAG_CONTENT_MISMATCH: "The category did not match the content — a promotion sent as Utility. Send it again as Marketing.",
  SCAM: "Meta flagged the wording as looking like a scam — avoid urgency, prizes and requests for money." };
const TPL_LANGUAGES = [["en_US", "English (US)"], ["en_GB", "English (UK)"], ["en", "English"], ["hi", "Hindi"], ["gu", "Gujarati"], ["mr", "Marathi"], ["ta", "Tamil"],
  ["te", "Telugu"], ["kn", "Kannada"], ["ml", "Malayalam"], ["bn", "Bengali"], ["pa", "Punjabi"], ["ur", "Urdu"]];
const categoryWords = c => ({ MARKETING: "Marketing", UTILITY: "Utility", AUTHENTICATION: "Authentication" })[c] || c || "";
function kindWordsOf(t) {
  const comps = t.components || [];
  if (comps.some(c => c.type === "CAROUSEL")) return "Carousel";
  if (comps.some(c => c.type === "LIMITED_TIME_OFFER")) return "Limited-time offer";
  const head = comps.find(c => c.type === "HEADER") || {};
  return { IMAGE: "Picture", VIDEO: "Video", DOCUMENT: "Document", LOCATION: "Location" }[head.format] || "";
}
function validityWords(s) {
  if (!s) return "";
  for (const [u, n] of [["days", 86400], ["hours", 3600], ["minutes", 60]]) if (s >= n && s % n === 0) return `Valid for ${s / n} ${u}`;
  return `Valid for ${s} seconds`;
}
function statsWords(st) {
  if (!st || !Number(st.sent)) return "";
  const out = [st.sent + " sent", Math.round(Number(st.read_rate || 0)) + "% read"];
  if (Number(st.clicks)) out.push(st.clicks + " clicks");
  if (Number(st.failed)) out.push(st.failed + " failed");
  return out.join("  ·  ");
}
function tplSummary(rows) {
  if (!rows.length) return "";
  const by = {}; for (const t of rows) by[String(t.status || "").toUpperCase()] = (by[String(t.status || "").toUpperCase()] || 0) + 1;
  const parts = [rows.length === 1 ? "1 template" : rows.length + " templates"];
  for (const [k, w] of [["APPROVED", "approved"], ["PENDING", "in review"], ["REJECTED", "rejected"]]) if (by[k]) parts.push(by[k] + " " + w);
  return parts.join("  ·  ");
}
const TPL = { chip: "ALL", cat: "", search: "", stats: {}, rows: [] };

PAGES.templates.render = async function (root) {
  const redraw = () => PAGES.templates.render(root);
  const list = h("div", null, h("div", { class: "skel" }), h("div", { class: "skel" }));
  const summary = h("div", { class: "mute small grow" });
  const search = h("input", { type: "search", class: "search grow", placeholder: "Search names and words", value: TPL.search });
  const cat = h("select", { "aria-label": "Category" }, [["", "All categories"], ["MARKETING", "Marketing"], ["UTILITY", "Utility"], ["AUTHENTICATION", "Authentication"]].map(([v, l]) => h("option", { value: v }, l)));
  cat.value = TPL.cat;
  const chipBox = h("div");
  const drawChips = () => chipBox.replaceChildren(chips([["ALL", "All"], ["APPROVED", "Approved"], ["PENDING", "In review"], ["REJECTED", "Rejected"], ["PAUSED", "Paused"]], TPL.chip, k => { TPL.chip = k; drawChips(); draw(); }));
  drawChips();
  search.oninput = () => { TPL.search = search.value; draw(); };
  cat.onchange = () => { TPL.cat = cat.value; draw(); };
  root.replaceChildren(
    h("div", { class: "bar" }, summary,
      btn("Update from Meta", async () => { const r = await act("templates/sync"); if (r) { toast(r.synced + " templates up to date."); redraw(); } }),
      btn("Ready-made", () => templateLibrary(redraw)), btn("✦ Write with AI", () => templateAI(redraw)), btn("Copy from old account", () => templateCopy(redraw)),
      btn("New template", () => templateEditor(null, redraw), "primary")),
    h("div", { class: "bar" }, chipBox, h("div", { class: "grow" }, search), cat), list);
  function draw() {
    const needle = TPL.search.trim().toLowerCase();
    const rows = TPL.rows.filter(t => (TPL.chip === "ALL" || String(t.status).toUpperCase() === TPL.chip) && (!TPL.cat || t.category === TPL.cat)
      && (!needle || String(t.name).toLowerCase().includes(needle) || bodyText(t).toLowerCase().includes(needle)));
    summary.textContent = tplSummary(TPL.rows) || "Only an approved template can start a conversation.";
    if (!TPL.rows.length) return list.replaceChildren(emptyState("✉", "No templates yet", "Write your first one, or start from a ready-made template for quotations, site visits and festival greetings.",
      btn("Start from a ready-made one", () => templateLibrary(redraw), "primary")));
    if (!rows.length) return list.replaceChildren(emptyState("⌕", "No template matches", "Try another search, status or category."));
    list.replaceChildren(h("div", { class: "grid" }, rows.map(t => {
      const [sw, sc] = TPL_STATUS[String(t.status).toUpperCase()] || [t.status, ""];
      const st = statsWords(TPL.stats[t.name + "|" + t.language]);
      const meta = [categoryWords(t.category), t.language, kindWordsOf(t), validityWords(t.message_send_ttl_seconds), { GREEN: "good quality", YELLOW: "medium quality", RED: "low quality" }[String(t.quality || "").toUpperCase()]].filter(Boolean).join(" · ");
      const reason = String(t.status).toUpperCase() === "REJECTED" ? (REJECT_WORDS[String(t.reject_reason || "").toUpperCase()] || (t.reject_reason ? "Meta said: " + t.reject_reason.replace(/_/g, " ").toLowerCase() : "Meta gave no reason.")) : "";
      return h("div", { class: "card tplcard" },
        h("div", { class: "row" }, h("b", { class: "grow ell" }, t.name), pill(sw, sc)),
        h("div", { class: "small mute" }, meta),
        h("div", { class: "preview small", style: "margin:8px 0;white-space:pre-wrap" }, bodyText(t)),
        st ? h("div", { class: "small", style: "color:var(--n700)" }, st) : null,
        reason ? note(reason, "bad") : null,
        h("div", { class: "row" },
          String(t.status).toUpperCase() === "APPROVED" ? btn("Use", () => newCampaign({ template: t.name }), "small") : null,
          String(t.status).toUpperCase() === "REJECTED" ? btn("✦ Fix with AI", () => templateFix(t, redraw), "small") : null,
          btn(String(t.status).toUpperCase() === "REJECTED" ? "Edit and send again" : "Edit", () => templateEditor(t, redraw), "small"),
          btn("Copy", () => templateEditor({ ...t, name: t.name + "_copy", id: null }, redraw), "small"),
          btn("Delete", async () => { if (await confirmIt("Delete template", `Delete “${t.name}”? It is removed from your WhatsApp account too, so it can no longer be sent. Campaigns already sent are not affected.`, "Delete", "danger")
            && await act("templates/delete", { template_id: t.id }, "Deleted.")) redraw(); }, "ghost small danger")));
    })));
  }
  try { TPL.rows = (await api("templates/list")).templates || []; } catch (e) { return list.replaceChildren(emptyState("!", "Couldn't load your templates", e.message, btn("Try again", redraw))); }
  draw();
  api("templates/stats").then(r => { TPL.stats = {}; for (const s of r.stats || []) TPL.stats[s.name + "|" + s.language] = s; draw(); }).catch(() => {});      // numbers are a bonus
  if (TPL.rows.some(t => String(t.status).toUpperCase() === "PENDING")) setTimeout(() => { if (current === "templates" && root.isConnected) redraw(); }, 30000);
};

// a suggestion card: the message, and what Meta is known to refuse in it
function tplSuggestion(x, done, label) {
  const issues = x.issues || [], errors = issues.filter(i => i.severity === "error");
  const words = !issues.length ? "Nothing Meta is known to refuse." : (errors.length ? "Needs a fix before Meta will take it:" : "Worth a look:");
  return h("div", { class: "card" }, label ? h("div", { class: "sect" }, label) : null,
    h("div", { class: "preview small", style: "white-space:pre-wrap" }, x.body || bodyText(x) || x.text || ""),
    h("div", { class: "small " + (errors.length ? "" : "mute"), style: errors.length ? "color:var(--err-ink)" : "" }, words,
      [...errors, ...issues.filter(i => !errors.includes(i))].slice(0, 4).map(i => h("div", null, "• " + i.message))),
    btn("Use this template", () => { document.querySelectorAll("dialog").forEach(d => { d.close(); d.remove(); });
      templateEditor({ name: x.name || "", category: x.category, language: x.language, components: x.components || [{ type: "BODY", text: x.body || x.text || "" }] }, done); }, "small primary"));
}

async function templateFix(t, done) {
  const box = h("div", null, loading("Reading Meta's reason…"));
  modal("Fix this template", h("div", null, h("p", { class: "mute" }, "What Meta most likely objected to, and a rewrite that keeps your meaning."), box), [["Close", null]]);
  try {
    const r = await api("templates/rewrite", { template_id: t.id, _timeout: 120 });
    box.replaceChildren(h("div", { class: "notecard" }, (r.hints || []).join("\n")),
      r.suggestion ? tplSuggestion({ ...r.suggestion, name: r.suggestion.name || t.name, language: r.suggestion.language || t.language }, done, "Suggested rewrite")
        : note(!r.ai ? "AI is not available here, so only Meta's likely reason is shown." : "AI could not write a better version just now. The note above still applies."));
  } catch (e) { box.replaceChildren(note(e.message, "bad")); }
}

templateLibrary = async function (done) {
  let lib = [], inds = [];
  try { const r = await api("templates/library"); lib = r.library || []; inds = r.industries || [...new Set(lib.map(i => i.industry).filter(Boolean))].sort(); }
  catch (e) { return toast(e.message, true); }
  let ind = "";
  const search = h("input", { type: "search", class: "search", placeholder: "Search the ready-made templates" }), count = h("div", { class: "mute small" });
  const chipBox = h("div"), listBox = h("div", { class: "grid" });
  const draw = () => {
    chipBox.replaceChildren(chips([["", "All"], ...inds.map(x => [x, x])], ind, k => { ind = k; draw(); }));
    const term = search.value.trim().toLowerCase();
    const rows = lib.filter(it => (!ind || it.industry === ind) && (!term || (it.title + " " + bodyText(it)).toLowerCase().includes(term)));
    count.textContent = rows.length === 1 ? "1 template" : rows.length + " templates";
    listBox.replaceChildren(...rows.map(x => h("div", { class: "card" },
      h("div", { class: "row" }, h("b", { class: "grow" }, x.title), pill(categoryWords(x.category) + (x.industry ? " · " + x.industry : ""))),
      h("div", { style: "margin:6px 0" }, waBubble(x)),
      btn("Use this", () => { document.querySelectorAll("dialog").forEach(d => { d.close(); d.remove(); }); templateEditor({ ...x, name: x.key, id: null }, done); }, "small primary"))));
  };
  search.oninput = draw; draw();
  await modal("Ready-made templates", h("div", null, h("p", { class: "mute" }, "Templates for common business messages, by industry, shown as the customer will see them."), search, chipBox, count, listBox), [["Close", null]]);
};

templateAI = async function (done) {
  const v = await form("Write a template with AI", [
    { key: "description", label: "What is it for?", type: "textarea", required: true, placeholder: "e.g. Tell customers their site visit is confirmed, with the date and a way to reschedule" },
    { key: "category", label: "Category", type: "select", options: [["", "Let AI choose"], ["MARKETING", "Marketing"], ["UTILITY", "Utility"]] },
    { key: "tone", label: "Tone", type: "select", options: [["friendly", "Friendly"], ["formal", "Formal"], ["warm", "Warm"], ["urgent", "Urgent"], ["playful", "Playful"]] },
    { key: "goal", label: "Goal", type: "select", options: [["replies", "Get replies"], ["clicks", "Get clicks"], ["reads", "Be read"], ["conversions", "Get orders"]] },
    { key: "language", label: "Language", type: "select", options: TPL_LANGUAGES }], "Write templates", async x => {
    if (x.description.length < 8) return { wrong: ["description", "Describe what the message is for, in a sentence."] };
    return x;
  }, "Say what the message is for. Each suggestion is checked against Meta's rules before you see it.");
  if (!v) return;
  const box = h("div", null, loading("Writing…"));
  modal("Pick one to edit and send", box, [["Close", null]]);
  try {
    const r = await api("templates/generate", { ...v, count: 3, _timeout: 120 });
    const drafts = r.templates || [];
    box.replaceChildren(...(drafts.length ? drafts.map(x => tplSuggestion({ category: v.category || x.category, language: v.language, ...x }, done)) : [note("AI could not write one just now. Try again in a moment.")]));
  } catch (e) { box.replaceChildren(note(e.message, "bad")); }
};
