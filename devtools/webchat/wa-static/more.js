// The desktop's plan screens (plan_compare.py) and company sign-in (settings_sso.py, sso_state.py), on the web.
"use strict";

// ═════════════ plans: Compare plans, the upgrade prompt, a locked tab ═════════════
const CYCLES = [["monthly", "Monthly"], ["quarterly", "Quarterly"], ["yearly", "Yearly"]];
function priceText(price, cycle = "monthly", discounts = {}) {
  if (price == null) return "Talk to us";
  if (!price) return "Free";
  const off = Number(discounts[cycle] || 0), monthly = price * (100 - off) / 100;
  return cycle === "monthly" || !off ? rupees(monthly) + " / month" : `${rupees(monthly)} / month, billed ${cycle}`;
}
function limitText(key, v) {
  if (v == null) return "No limit";
  if (v === 0) return "–";
  if (key === "storage_mb") return v >= 1024 ? (v / 1024) + " GB" : v + " MB";
  return Number(v).toLocaleString("en-IN");
}
function needsWords(needs, cat = {}) {
  needs = String(needs || "");
  if (needs.startsWith("addon:")) { const k = needs.slice(6); const a = (cat.addons || []).find(x => x.addon === k); return "the " + (a ? a.label : k.replace(/_/g, " ")) + " add-on"; }
  if (!needs) return "";
  const t = (cat.tiers || []).find(x => x.plan === needs);
  return t ? t.label : needs[0].toUpperCase() + needs.slice(1);
}
const lowestPlan = (feature, cat = {}) => ((cat.tiers || []).find(t => (t.features || []).includes(feature)) || {});
const wantOf = needs => { needs = String(needs || ""); return needs.startsWith("addon:") ? { addons: [needs.slice(6)] } : needs ? { plan: needs } : {}; };
async function askPlan(want, why, noteBox) {
  noteBox.replaceChildren(note("Sending your request…"));
  try {
    const r = await api("plan/request", { want, note: why });
    const name = ((r || {}).request || {}).offer_name || "";
    noteBox.replaceChildren(note((r || {}).created === false ? `You have already asked for ${name}. Alphakore will be in touch.` : (name ? `Asked for ${name}. ` : "Asked. ") + "Alphakore will be in touch to switch it on.", "good"));
  } catch (e) { noteBox.replaceChildren(note(e.message, "bad")); }
}
async function comparePlans() {
  try { PLAN = await api("usage/plan"); } catch (e) { /* show what we have */ }
  const cat = PLAN.catalogue || {}, tiers = cat.tiers || [], disc = cat.billing_discount || {}, mine = PLAN.plan || "", have = new Set(PLAN.addons || []);
  const here = tiers.findIndex(t => t.plan === mine);
  let cycle = "monthly";
  const grid = h("div", { class: "plangrid" }), addons = h("div"), msg = h("div");
  const chipsBox = h("div");
  function fill() {
    chipsBox.replaceChildren(chips(CYCLES.map(([k, l]) => [k, l + (disc[k] ? ` · −${disc[k]}%` : "")]), cycle, k => { cycle = k; fill(); }));
    const cols = innerWidth < 760 ? `120px repeat(${tiers.length}, 118px)` : `minmax(180px, 1.4fr) repeat(${tiers.length}, minmax(120px, 1fr))`;
    const cell = (x, cls = "") => h("div", { class: "pc " + cls }, x);
    const rows = [cell(""), ...tiers.map(t => cell(h("b", { class: "ptitle" }, t.label || ""), t.plan === mine ? "mine" : "")),
      cell(""), ...tiers.map(t => cell(h("small", { class: "mute" }, t.tagline || ""), t.plan === mine ? "mine" : "")),
      cell(""), ...tiers.map(t => cell(h("b", null, priceText(t.price, cycle, disc)), t.plan === mine ? "mine" : "")),
      cell(""), ...tiers.map((t, i) => cell(t.plan === mine ? pill("Your plan", "good") : i < here ? "" :
        btn(t.price != null ? "Ask for " + t.label : "Talk to us", () => askPlan({ plan: t.plan }, "Asked from Compare plans", msg), "small"), t.plan === mine ? "mine" : "")),
      cell(h("b", null, "Limits"), "head"), ...tiers.map(t => cell("", "head" + (t.plan === mine ? " mine" : "")))];
    for (const lim of cat.limits || []) rows.push(cell(lim.label || ""), ...tiers.map(t => cell(limitText(lim.key, (t.limits || {})[lim.key]), t.plan === mine ? "mine" : "")));
    rows.push(cell(h("b", null, "Features"), "head"), ...tiers.map(t => cell("", "head" + (t.plan === mine ? " mine" : ""))));
    for (const f of cat.features || []) rows.push(cell(f.label || ""), ...tiers.map(t => cell((t.features || []).includes(f.key) ? h("span", { class: "yes", "aria-label": "Included" }, "✓") : h("span", { class: "mute", "aria-label": "Not included" }, "–"), t.plan === mine ? "mine" : "")));
    grid.style.gridTemplateColumns = cols; grid.replaceChildren(...rows);
    addons.replaceChildren(h("h3", null, "Add-ons, on top of any plan"), ...(cat.addons || []).map(a => h("div", { class: "row addonrow" },
      h("b", { class: "grow" }, a.label || ""), h("span", null, rupees(a.price || 0) + (a.addon === "seat" ? " / seat / month" : " / month")),
      have.has(a.addon) ? pill("You have it", "good") : btn("Ask for it", () => askPlan(a.addon === "seat" ? { seats: 1 } : { addons: [a.addon] }, "Asked from Compare plans", msg), "small"))));
  }
  fill();
  const d = modal("Compare plans", h("div", null, h("p", { class: "mute" }, "What each plan includes. Messages are billed by Meta on every plan."), chipsBox, h("div", { class: "planwrap" }, grid), addons, msg), [["Done", null, "primary"]]);
  document.querySelector("dialog:last-of-type").classList.add("wide", "xwide");
  return d;
}
// a refusal for the plan (any screen): what was refused, which plan has it, the way there — one at a time
let upgradeOpen = false;
offerPlan = async function (message, detail = {}) {
  if (upgradeOpen) return;
  upgradeOpen = true;
  const msg = h("div"), where = h("p", { class: "mute" });
  let what = needsWords(detail.needs, (PLAN || {}).catalogue);
  where.textContent = what ? `It is part of ${what}.` : "";
  try { const p = await api("usage/plan"); PLAN = p; what = needsWords(detail.needs, p.catalogue); where.textContent = what ? `It is part of ${what}.` : ""; } catch (e) { /* the words we have */ }
  await modal("Not on your plan", h("div", null, h("p", null, message), where, msg), [["Close", null], ["Compare plans", () => { comparePlans(); return null; }],
    [what ? "Ask for " + what : "Ask Alphakore", async () => { const w = wantOf(detail.needs); if (!Object.keys(w).length) { comparePlans(); return null; } await askPlan(w, "Asked when a feature was locked", msg); return undefined; }, "primary"]]);
  upgradeOpen = false;
};
// a tab the plan does not include does not open: it says which plan has it, and the way there
function lockedTab(root, tabName, feature) {
  const cat = (PLAN || {}).catalogue || {}, t = lowestPlan(feature, cat), where = t.label || "a bigger plan", msg = h("div");
  root.replaceChildren(h("div", { class: "card", style: "min-height:60vh;display:flex" }, emptyState("🔒", `${tabName} is part of ${where}`,
    `Your plan does not include it. Compare the plans, or ask Alphakore to switch you to ${where}.`,
    h("div", { class: "row center" }, btn("Compare plans", () => comparePlans()), btn("Ask for " + where, () => t.plan ? askPlan({ plan: t.plan }, "Asked from a locked tab", msg) : comparePlans(), "primary")), msg)));
}
// go() opens the lock screen instead of a locked tab, as the desktop does
(function () {
  const open = go;
  go = function (tab, args = {}) {
    const p = PAGES[tab];
    const has = f => !f || !PLAN.features || !PLAN.features.length || PLAN.features.includes(f);
    if (p && !has(p.feature)) {
      current = tab;
      history.replaceState(null, "", "#" + tab);
      document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("cur", b.dataset.tab === tab));
      clearInterval(window.pollTimer);
      return lockedTab(document.getElementById("main"), p.title, p.feature);
    }
    return open(tab, args);
  };
  window.PrismWA.go = go;
})();
