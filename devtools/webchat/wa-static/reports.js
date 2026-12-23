// A campaign's results (campaign_detail.py), Analytics (analytics_page.py) and "Copy from old account" (copy_dialog.py).
"use strict";

campaignReport = async function (root, id) {
  const [r, templates] = await Promise.all([api("campaigns/report", { campaign_id: id }).then(x => x.report || {}), api("templates/list").then(x => x.templates || []).catch(() => [])]);
  const c = r.campaign || {}, n = r.counts || {}, rate = r.rates || {}, sent = n.sent || 0, tpl = templates.find(t => t.name === (c.template || c.template_name)) || {}, quick = ((tpl.components || []).find(x => x.type === "BUTTONS") || {}).buttons || [];
  const step = (label, v, p) => h("div", { class: "rstep" }, h("div", { class: "row" }, h("span", { class: "grow" }, label), h("b", null, `${v || 0}  ·  ${p ?? 0}%`)), h("div", { class: "barline" }, h("i", { style: `width:${sent ? Math.min(100, (v || 0) / sent * 100) : 0}%` })));
  const again = (label, action, negate, button) => btn(label, () => newCampaign({ retarget: { campaign_id: id, action, negate, button }, name: (c.name || "") + " · follow up" }), "small");
  const PAGE = 50; let off = 0, state = "", tok = 0, t = 0;
  const q = h("input", { type: "search", class: "search", placeholder: "Search name or number", oninput: () => { clearTimeout(t); t = setTimeout(() => { off = 0; people(); }, 300); } }), who = h("div"), chipBox = h("div"), pager = h("div", { class: "row end" });
  const WORDS = { read: ["Read", "good"], delivered: ["Delivered", "good"], sent: ["Sent", "info"], failed: ["Failed", "bad"], skipped: ["Left out", ""], pending: ["Waiting", ""] };
  const drawChips = () => chipBox.replaceChildren(chips([["", "Everyone"], ["sent", "Sent"], ["delivered", "Delivered"], ["read", "Read"], ["replied", "Replied"], ["clicked", "Clicked"], ["failed", "Failed"], ["skipped", "Left out"]], state, v => { state = v; off = 0; drawChips(); people(); }));
  async function people() {
    const mine = ++tok;
    try {
      const x = await api("campaigns/recipients", { campaign_id: id, limit: PAGE, offset: off, search: q.value.trim(), ...(state ? { status: state } : {}) }), rows = x.recipients || [], total = x.total || 0; if (mine !== tok) return;
      who.replaceChildren(rows.length ? table([["Name", p => p.name || ""], ["Mobile", p => String(p.phone || "").startsWith("*") ? p.phone : phone(p.phone)], ["Status", p => pill(...(WORDS[p.status] || [p.status || "", ""]))], ["Reacted", p => [p.replied ? "replied" : "", p.clicked ? "clicked" : ""].filter(Boolean).join(", ")],
        ["Why it didn't go", p => [p.reason, p.advice].filter(Boolean).join("  ")]], rows) : h("p", { class: "mute" }, "No one here."));
      const prev = btn("Previous", () => { off = Math.max(0, off - PAGE); people(); }, "ghost small"), next = btn("Next", () => { off += PAGE; people(); }, "ghost small"); prev.disabled = !off; next.disabled = off + PAGE >= total;
      pager.replaceChildren(rows.length ? h("span", { class: "small mute grow" }, `${off + 1}–${off + rows.length} of ${total}`) : null, prev, next);
    } catch (e) { if (mine === tok) who.replaceChildren(note(e.message, "bad")); }
  }
  root.replaceChildren(h("div", { class: "bar" }, btn("← All campaigns", () => go("campaigns"), "small"), h("h2", { style: "margin:0" }, c.name || "Campaign"), campaignPill(c.status)),
    card("How it was received", h("p", { class: "mute" }, `${n.recipients || 0} people were meant to get this; ${sent} were sent.`), step("Delivered", n.delivered, rate.delivered), step("Read", n.read, rate.read), step("Replied", n.replied, rate.replied), n.clicked || n.clicks ? step("Clicked a link", n.clicked, rate.clicked) : null,
      n.failed ? h("div", { class: "errtext" }, h("b", null, n.failed + " could not be delivered.")) : null, ...(n.failed ? (r.failures || []).slice(0, 4).map(f => h("div", { class: "small" }, `•  ${f.count || 0} × ${f.reason || ""}  ${f.advice || ""}`)) : []),
      r.spend_estimate ? h("p", { class: "small mute" }, `About ${rupees(r.spend_estimate.inr)} in Meta's charges, including GST — an estimate; Meta bills the exact amount.`) : null),
    sent ? card("Follow up", h("div", { class: "row" }, again("Message people who didn't read it", "read", true), again("Message people who read it", "read", false), again("Message people who replied", "replied", false), again("Message people who clicked", "clicked", false),
      quick.filter(b => b.type === "QUICK_REPLY").map((b, i) => again(`Message people who pressed “${b.text}”`, "button", false, i)))) : null,
    card("People", h("div", { class: "row", style: "flex-wrap:nowrap" }, q, btn("Export", async () => { const x = await act("campaigns/recipients_csv", { campaign_id: id, ...(state ? { status: state } : {}) }); if (x) download("campaign-people.csv", "\uFEFF" + (x.csv || "")); }, "small")), chipBox, who, pager));
  drawChips(); people();
};

// ═════════════════════════════ Analytics ═════════════════════════════
const lasted = s => { if (s == null) return "—"; s = Math.round(s); if (s < 60) return s + " s"; let m = Math.floor(s / 60); s %= 60; if (m < 60) return m + " min" + (s ? ` ${s} s` : ""); const hr = Math.floor(m / 60); m %= 60; return hr + " h" + (m ? ` ${m} min` : ""); };
const SPEND = { MARKETING: "Marketing", UTILITY: "Utility", AUTHENTICATION: "Authentication", SERVICE: "Service (free)", UNKNOWN: "Not yet priced" };
PAGES.analytics.render = async function (root) {
  const span = isoDays(range), r = await api("reports/dashboard", span), o = r.overview || {}, t = o.totals || {}, days = o.days || [], u = r.usage || {}, ut = u.totals || {}, ot = (r.optins || {}).totals || {}, now = (r.optins || {}).now || {};
  const big = (l, v, s) => h("div", { class: "stat" }, h("span", null, l), h("b", null, v), h("span", null, s));
  const dl = e => { if (!r.can_download) return toast("Downloading reports is part of the Premium plan.", true);
    popMenu(e.currentTarget, [["overview", "Messages by day"], ["usage", "Spend by day"], ["campaigns", "Campaigns"], ["agents", "Team"], ["optins", "Opt-ins and opt-outs"]].map(([kind, l]) => [l, async () => { const x = await act("reports/download", { kind, ...span }); if (x) download(x.filename || kind + ".csv", "\uFEFF" + (x.csv || "")); }])); };
  root.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, days.length ? `${dayWords(days[0].day)} to ${dayWords(days[days.length - 1].day)}` : "How your WhatsApp number is doing."), chips([["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["month", "This month"]], range, v => { range = v; PAGES.analytics.render(root); }), btn("Download", dl)),
    h("div", { class: "stats" }, big("Messages sent", count(t.sent), count(t.failed) + " failed"), big("Delivered", pct(t.delivered_rate), count(t.delivered) + " delivered"), big("Read", pct(t.read_rate), count(t.read) + " read"), big("Received", count(t.received), count(t.handoffs) + " asked for a person"),
      big("New chats", count(t.new_chats), count(t.new_contacts) + " new contacts"), big("Meta spend (estimate)", rupees(ut.cost), rupees(ut.cost_with_gst) + " with GST")),
    card("Messages by day", bars(days, [["sent", "Sent", "#A8A29E"], ["read", "Read", "#C8161D"]])),
    card("Where the spend goes", h("p", { class: "small mute" }, "An estimate from Meta's own pricing on each delivered message. Meta's invoice is the real figure."), (u.by_category || []).length ? table([["Category", c => SPEND[c.category] || c.category], ["Messages", c => count(c.messages)], ["Billed", c => count(c.billable)], ["Rate", c => c.rate ? "₹" + Number(c.rate).toFixed(2) : "—"], ["Cost", c => rupees(c.cost)]], u.by_category) : h("p", { class: "mute" }, "Nothing has been billed in this range."),
      h("p", { class: "small mute" }, "Estimated at the rates in Settings, Plan and usage, plus 18% GST."), btn("Correct the rates", () => go("settings", { section: "plan" }), "ghost small")),
    card("Opt-ins and opt-outs", h("b", null, count(ot.opt_in) + " opted in"), h("div", null, count(ot.opt_out) + " opted out"), h("p", { class: "small mute" }, `Right now ${count(now.opted_in)} of your ${count(now.contacts)} contacts can be messaged and ${count(now.opted_out)} have opted out. ${count(r.open_chats)} chats are open right now.`)),
    card("Team", h("p", { class: "small mute" }, "What each person did in this range."), (r.agents || []).length ? table([["Name", a => h("b", null, a.name)], ["Replies", a => count(a.replies)], ["Chats", a => count(a.chats)], ["Resolved", a => count(a.resolved)], ["Open now", a => count(a.open_now)], ["Average reply", a => lasted(a.avg_reply_seconds)]], r.agents) : h("p", { class: "mute" }, "No one has replied in this range.")),
    card("Latest campaigns", (r.campaigns || []).length ? table([["Campaign", c => h("b", null, c.name)], ["Sent", c => count(c.sent)], ["Delivered", c => pct((c.rates || {}).delivered)], ["Read", c => pct((c.rates || {}).read)], ["Replied", c => count(c.replied)], ["Clicked", c => count(c.clicked)], ["Spend", c => rupees(c.spend)]], r.campaigns, c => go("campaigns", { campaign_id: c.id })) : h("p", { class: "mute" }, "No campaign was created in this range.")));
};

// ═════════════════════════════ Copy templates from another WhatsApp account ═════════════════════════════
async function templateCopy(done) {
  const id = h("input", { inputmode: "numeric", placeholder: "e.g. 102290129340398" }), key = h("input", { type: "password", autocomplete: "off" }), out = h("div"); let any = 0;
  await modal("Copy templates from your old account", h("div", null, h("p", { class: "mute" }, "Bring the approved templates you used with another provider. Meta checks each copy again."), setField("Old account ID", id, "In Meta Business settings, the long number under the account your old provider used."),
    setField("Access token", key, "From a system user that has both the old account and this one. It is used once and never saved."), h("p", { class: "small mute" }, "Both accounts must belong to the same business. Chats are not copied."), out), [["Close", null], ["Copy", async d => {
    const waba = id.value.trim(); if (!/^\d+$/.test(waba)) { out.replaceChildren(note("Enter the old account's ID. It is a long number.", "bad")); return undefined; }
    const go_ = [...d.querySelectorAll(".foot button")].pop(), token = key.value.trim(); let copied = 0, approved = 0, page = 0; const refused = []; go_.disabled = true; out.replaceChildren(loading("Copying…"));
    const words = () => (copied ? `Copied ${copied}. They are in your templates list.` : "Nothing was copied.") + (refused.length ? ` Meta did not copy ${refused.length}: ` + refused.slice(0, 8).map(x => x.name + (x.reason ? ` (${x.reason})` : "")).join(", ") + (refused.length > 8 ? ` and ${refused.length - 8} more` : "") + "." : "");
    try {
      for (;;) { const r = await api("templates/copy", { source_waba_id: waba, page, _timeout: 75, ...(token ? { access_token: token } : {}) }); copied += Array.isArray(r.copied) ? r.copied.length : r.copied || 0; refused.push(...(r.not_copied || [])); approved += r.approved || 0; if (!r.more) break; page = (Number(r.page) || 0) + 1; out.replaceChildren(loading(`Copied ${copied} so far…`)); }
      key.value = "";
      out.replaceChildren(note(!copied && !refused.length && !approved ? "That account has no approved template to copy." : words(), copied ? "good" : ""));
    } catch (e) { out.replaceChildren(note(copied ? `Copied ${copied}, then stopped: ${e.message}` : e.message, "bad")); }
    any += copied; go_.disabled = false; return undefined; }, "primary"]]);
  if (any) done();
}
