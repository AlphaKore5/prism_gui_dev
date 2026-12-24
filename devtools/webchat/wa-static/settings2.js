// Settings sections as settings_plan.py, settings_book.py, settings_audit.py, settings_acquire.py, settings_developers.py and media_lib.py.
"use strict";

const LIMIT_NAMES = { agents: "Team members", tags: "Tags", attributes: "Custom attributes", segments: "Saved segments", flows: "Chatbot flows", webhooks: "Webhooks", ai_messages: "AI replies this month", storage_mb: "Media storage", mps: "Sending speed (messages a second)" };
function usedWords(l) {
  const mb = v => v >= 1024 ? (v / 1024).toFixed(1) + " GB" : Math.round(v) + " MB", f = l.key === "storage_mb" ? mb : count;
  if (l.key === "mps") return l.limit == null ? "no limit" : "up to " + count(l.limit);
  return l.limit == null ? f(l.used || 0) + " · no limit" : `${f(l.used || 0)} of ${f(l.limit)}`;
}
SECTION.plan = async function (b) {
  const [p, rates] = await Promise.all([api("usage/plan"), api("usage/rates").catch(() => null)]), m = p.month || {}, mt = m.totals || {}, adds = [...(p.addons || []).map(a => ({ chatbot: "Chatbot flows", ai_agent: "AI agent" })[a] || a), p.extra_seats ? p.extra_seats === 1 ? "1 extra seat" : p.extra_seats + " extra seats" : ""].filter(Boolean);
  const CATS = ["MARKETING", "UTILITY", "AUTHENTICATION", "SERVICE"], box = Object.fromEntries(CATS.map(c => [c, h("input", { type: "number", min: 0, max: 1000, step: "0.0001", value: ((rates || {}).rates || {})[c] ?? 0, "aria-label": "Rate for " + SPEND[c] })]));
  const save = async () => { if (await act("usage/rates_save", { rates: Object.fromEntries(CATS.map(c => [c, Number(box[c].value) || 0])) }, "Saved.")) SECTION.plan(b); };
  b.replaceChildren(card("Your plan", h("div", { class: "row" }, h("h2", { class: "grow", style: "margin:0" }, p.label || p.plan || ""), btn("Compare plans", () => comparePlans(), "primary")), adds.length ? h("div", null, "Add-ons: " + adds.join(", ")) : null,
      h("p", { class: "small mute" }, (p.next_plan ? `The next plan up is ${p.next_plan[0].toUpperCase() + p.next_plan.slice(1)}.` : "This is the top plan.") + ` ${(p.features || []).length} features are part of it.`)),
    card("What you are using", h("p", { class: "small mute" }, "Each limit against what is in use now."), ...(p.limits || []).map(l => { const f = l.limit && l.key !== "mps" ? Math.min(1, (l.used || 0) / l.limit) : 0;
      return h("div", { class: "rstep" }, h("div", { class: "row" }, h("b", { class: "grow" }, LIMIT_NAMES[l.key] || l.key), h("span", { class: "small" }, usedWords(l))), h("div", { class: "barline" }, h("i", { style: `width:${f * 100}%;background:${f >= .9 ? "#ca8a04" : "#C8161D"}` }))); })),
    card("Spend this month", h("p", { class: "small mute" }, "An estimate from the price Meta reports on each delivered message. Meta's invoice is the real figure."), h("b", null, `${rupees(mt.cost)} so far in ${m.label || ""}`), ...(m.by_category || []).map(c => h("div", { class: "small" }, `${SPEND[c.category] || c.category}: ${count(c.billable)} billed · ${rupees(c.cost)}`)), h("p", { class: "small mute" }, `With 18% GST that is about ${rupees(mt.cost_with_gst)}.`)),
    rates ? card("Rate card", h("p", { class: "small mute" }, "Rupees per billable message, before GST. These start from Meta's published India rates. If your Meta invoice shows something different, enter what you were charged and the estimates follow."), h("div", { class: "row two" }, CATS.map(c => setField(SPEND[c] + " (₹)", box[c]))),
      h("div", { class: "row end" }, btn("Back to Meta's rates", () => { CATS.forEach(c => box[c].value = (rates.defaults || {})[c] ?? 0); save(); }, "ghost"), btn("Save rates", save, "primary"))) : null);
};

// ── tags and details ──
const DETAIL_TYPES = [["string", "Text"], ["number", "Number"], ["date", "Date"], ["bool", "Yes or no"], ["enum", "One of a list"]], people = n => n === 1 ? "1 person" : count(n) + " people";
tagsView = async function () {
  const box = h("div"), name = h("input", { placeholder: "A new tag", maxlength: 60, "aria-label": "A new tag", onkeydown: e => e.key === "Enter" && add() }), add = async () => { if (name.value.trim() && await act("tags/create", { name: name.value.trim() }, "Added.")) { name.value = ""; load(); } };
  const load = async () => { const tags = (await api("tags/list")).tags || [];
    box.replaceChildren(card("Tags", h("p", { class: "small mute" }, "Labels you put on people, like vip or builder. A campaign can aim at a tag, and a filter can narrow by one."), ...(tags.length ? tags.map(t => h("div", { class: "row", style: "margin:4px 0" }, h("b", { class: "grow" }, t.name), h("span", { class: "small mute" }, people(t.contacts || 0)),
        btn("Rename", async () => { const v = await form("Rename tag", [{ key: "name", label: `New name for “${t.name}”:`, value: t.name, required: true }]); if (v && v.name !== t.name && await act("tags/rename", { old: t.name, new: v.name }, "Renamed.")) load(); }, "ghost small"),
        btn("Delete", async () => { if (await confirmIt("Delete tag", `Delete “${t.name}”? It is taken off ${people(t.contacts || 0)}. They are not deleted.`, "Delete", "danger") && await act("tags/delete", { name: t.name }, "Deleted.")) load(); }, "ghost small danger"))) : [h("p", { class: "mute" }, "No tags yet.")]),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, name, btn("Add tag", add, "primary")))); };
  await load(); return box;
};
SECTION.tags = async function (b) {
  const attrs = (await api("attributes/list")).attributes || [], again = () => SECTION.tags(b), kinds = Object.fromEntries(DETAIL_TYPES), key = h("input", { placeholder: "A name, like City" }), opts = h("input", { placeholder: "The choices, separated by commas", hidden: true }), type = sel(DETAIL_TYPES, "string", v => opts.hidden = v !== "enum"), all = h("input", { type: "checkbox" }); type.setAttribute("aria-label", "Kind of detail");
  b.replaceChildren(await tagsView(), card("Attributes", h("p", { class: "small mute" }, "Details you keep about a person. They can fill a message's blanks and narrow a filter."), ...(attrs.length ? attrs.map(a => h("div", { class: "row", style: "margin:4px 0" }, h("div", { class: "grow" }, h("b", null, a.key), h("div", { class: "small mute" }, (kinds[a.type] || "") + " · " + (a.global ? "whole workspace" + (a.value != null && a.value !== "" ? ": " + a.value : "") : (a.filled === 1 ? "1 person has it" : `${count(a.filled || 0)} people have it`)))),
      a.global ? btn("Set value", async () => { const v = await form("Workspace-wide value", [{ key: "value", label: `The value of ${a.key} for everyone:`, value: a.value ?? "", required: true }]); if (v && await act("attributes/set_global", { key: a.key, value: v.value }, "Saved.")) again(); }, "small") : null,
      btn("Delete", async () => { if (await confirmIt("Delete attribute", `Delete ${a.key}? Its value is removed from everyone who has one.`, "Delete", "danger") && await act("attributes/delete", { key: a.key }, "Deleted.")) again(); }, "ghost small danger"))) : [h("p", { class: "mute" }, "No attributes yet.")]),
    h("div", { class: "row two" }, key, h("div", null, type), opts), checkLine(all, "One value for the whole workspace (like your company name)"), btn("Add attribute", async () => { if (key.value.trim() && await act("attributes/define", { key: key.value.trim(), type: type.value, global: all.checked, options: type.value === "enum" ? commaTags(opts.value) : null }, "Added.")) again(); }, "primary")));
};

// ── audit log ──
const AREAS = { ads: "Ads", ai: "AI agents", api: "API", autos: "Automatic messages", campaigns: "Campaigns", capi: "Conversions", consent: "Opt-in and opt-out", contacts: "Contacts", flows: "Chatbot flows", forms: "Forms", inbox: "Inbox", integrations: "Stores", media: "Media library", partner: "Resellers", profile: "Business profile", shop: "Shop", sso: "Sign-in", team: "Team", templates: "Templates", usage: "Plan and usage", webhooks: "Webhooks" };
SECTION.audit = async function (b) {
  const q = h("input", { type: "search", class: "search", placeholder: "Search what happened", onchange: () => load() }), area = sel([["", "Everything"]], "", () => load()), rows = h("div"), more = h("p", { class: "small mute" }); area.setAttribute("aria-label", "Area");
  const get = btn("Download", async () => { const x = await act("audit/export", {}, "Saved."); if (x) download("audit-log.csv", x.csv || ""); });
  const load = async () => {
    try { const r = await api("audit/list", { q: q.value.trim(), action: area.value, limit: 100 }), keep = area.value, list = r.entries || [], total = r.total ?? list.length;
      area.replaceChildren(h("option", { value: "" }, "Everything"), ...(r.areas || []).map(a => h("option", { value: a }, AREAS[a] || a))); area.value = keep;
      rows.replaceChildren(...(list.length ? list.map(e => h("div", { class: "row", style: "margin:4px 0" }, h("span", { class: "small mute" }, String(e.at || "").slice(0, 16).replace("T", " ")), h("span", { class: "grow" }, e.summary || ""), h("span", { class: "small mute" }, e.actor || "System"))) : [h("p", { class: "mute" }, "Nothing yet.")]));
      more.textContent = total > list.length ? `Showing the latest ${list.length} of ${total}. Download the log for all of it.` : ""; }
    catch (e) { get.disabled = e.reason === "plan_feature"; rows.replaceChildren(note(e.reason === "plan_feature" ? "The audit log is part of the Enterprise plan." : e.message, e.reason === "plan_feature" ? "" : "bad")); }
  };
  b.replaceChildren(card("Audit log", h("p", { class: "small mute" }, "Who changed what, and when. It never holds a secret, a message or a phone number, and lines are kept for 400 days."), h("div", { class: "bar" }, h("div", { class: "grow" }, q), h("div", null, area), get), rows, more)); await load();
};

// ── links, QR code and the website button ──
const WIDGET_ICON = "M12 2a10 10 0 0 0-8.6 15l-1.4 5 5.1-1.3A10 10 0 1 0 12 2zm5.3 14.1c-.2.6-1.3 1.2-1.8 1.2-.5.1-1 .2-3.3-.7-2.8-1.1-4.5-3.9-4.7-4.1-.1-.2-1.1-1.5-1.1-2.8s.7-2 1-2.3c.2-.3.5-.3.7-.3h.5c.2 0 .4 0 .6.5l.8 1.9c.1.1.1.3 0 .5l-.3.4-.4.5c-.1.1-.3.3-.1.6.2.3.7 1.2 1.5 1.9 1 .9 1.8 1.2 2.1 1.3.3.1.4.1.6-.1l.8-1c.2-.2.4-.2.6-.1l1.8.9c.3.1.4.2.5.3.1.2.1.7-.1 1.2z";
function widgetSnippet(link, label, colour, side) {        // settings_acquire.widget_snippet, and as careful: nothing typed can break out of the button
  colour = /^#[0-9a-f]{6}$/i.test(colour) ? colour : "#25D366"; side = side === "left" ? "left" : "right";
  const text = (label || "Chat with us").slice(0, 40).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"), url = link.replace(/"/g, "%22");
  return `<!-- WhatsApp chat button: paste before </body> -->\n<a href="${url}" target="_blank" rel="noopener" aria-label="${text}"\n style="position:fixed;bottom:20px;${side}:20px;z-index:9999;display:flex;align-items:center;gap:8px;background:${colour};color:#fff;padding:12px 18px;border-radius:999px;font:600 15px/1 system-ui,sans-serif;text-decoration:none;box-shadow:0 4px 14px rgba(0,0,0,.25)">\n <svg width="22" height="22" viewBox="0 0 24 24" fill="#fff" aria-hidden="true"><path d="${WIDGET_ICON}"/></svg>\n <span>${text}</span>\n</a>\n`;
}
const acquireBase = SECTION.acquire;
SECTION.acquire = async function (b) {
  await acquireBase(b);
  const link = b.querySelector("input[readonly]"), qrBox = b.querySelector(".qrbox"), text = h("input", { value: "Chat with us", maxlength: 40 }), colour = h("input", { type: "color", value: "#25d366" }), side = sel([["right", "Bottom right"], ["left", "Bottom left"]], "right"), code = h("textarea", { rows: 8, readonly: true, "aria-label": "Snippet", style: "font-family:monospace;font-size:12px" });
  const draw = () => code.value = link.value ? widgetSnippet(link.value, text.value.trim(), colour.value, side.value) : "Connect a number first."; b.oninput = b.onchange = draw; draw();
  const png = btn("Save QR as picture", () => { const svg = qrBox.querySelector("svg"); if (!svg) return toast("Connect a number first.", true);
    const img = new Image(); img.onload = () => { const c = h("canvas", { width: 1024, height: 1024 }), x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, 1024, 1024); x.imageSmoothingEnabled = false; x.drawImage(img, 0, 0, 1024, 1024); const a = h("a", { href: c.toDataURL("image/png"), download: "whatsapp-qr.png" }); document.body.append(a); a.click(); a.remove(); };
    const copy = svg.cloneNode(true); copy.setAttribute("width", 1024); copy.setAttribute("height", 1024); img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(copy)); });
  const old = [...b.querySelectorAll("button")].find(x => x.textContent === "Save QR as picture"); if (old) { old.textContent = "Save for print (SVG)"; old.before(png); }
  b.append(card("Website button", h("p", { class: "small mute" }, "A “Chat with us” button on every page of your website. Paste the snippet once, just before </body>."), h("div", { class: "row two" }, setField("Button text", text), setField("Colour", colour), setField("Position", side)), code, btn("Copy the snippet", () => navigator.clipboard.writeText(code.value).then(() => toast("Copied.")), "primary")));
};

// ── media library ──
SECTION.media = async function (b) {
  let kind = "", t = 0; const q = h("input", { type: "search", class: "search", placeholder: "Search by file name", oninput: () => { clearTimeout(t); t = setTimeout(load, 280); } }), chipBox = h("div"), grid = h("div", { class: "mgrid" }), bar = h("i"), words = h("div", { class: "small mute" }), say = h("div");
  const size = n => n >= 1073741824 ? (n / 1073741824).toFixed(1) + " GB" : sizeText(n) || "0 B", up = h("input", { type: "file", multiple: true, hidden: true, onchange: async () => {
    const bad = []; let done = 0; say.replaceChildren(note("Uploading…")); for (const f of up.files) { if (f.size > 16 * 1048576) { bad.push(f.name + ": That file is over 16 MB, the most that can be sent."); continue; } try { await api("media/upload", { filename: f.name, mime: f.type, data: await fileB64(f), _timeout: 120 }); done++; } catch (e) { bad.push(f.name + ": " + e.message); } }
    say.replaceChildren(bad.length ? note(bad.slice(0, 3).join("; "), "bad") : note(done === 1 ? "Uploaded." : `Uploaded ${done}.`, "good")); up.value = ""; load(); } });
  const save = async a => { try { const f = await mediaBytes(a); if (!f) throw new Error("That file is too big to download from here."); const x = h("a", { href: URL.createObjectURL(f), download: a.filename || "file" }); document.body.append(x); x.click(); x.remove(); } catch (e) { toast(e.message, true); } };
  const open = async a => { try { const f = await mediaBytes(a); if (!f) throw new Error("That file is too big to open from here."); if (a.kind === "image") return modal(a.filename, h("div", { style: "text-align:center" }, h("img", { src: URL.createObjectURL(f), alt: a.filename, style: "max-width:100%;max-height:70vh" })), [["Close", null, "primary"]]); window.open(URL.createObjectURL(f), "_blank", "noopener"); } catch (e) { toast(e.message, true); } };
  const drawChips = () => chipBox.replaceChildren(chips([["", "All"], ["image", "Pictures"], ["video", "Videos"], ["audio", "Audio"], ["document", "Documents"]], kind, v => { kind = v; drawChips(); load(); }));
  async function load() {
    let r; try { r = await api("media/list", { kind: kind || null, search: q.value.trim(), limit: 200 }); } catch (e) { return say.replaceChildren(note(e.message, "bad")); }
    const rows = r.assets || [], u = r.quota || {}; bar.style.width = u.limit ? Math.min(100, (u.used || 0) / u.limit * 100) + "%" : "0"; words.textContent = u.limit == null ? `${size(u.used || 0)} used · no limit on your plan` : `${size(u.used || 0)} of ${size(u.limit)} used`;
    grid.replaceChildren(...(rows.length ? rows.map(a => { const pic = h("button", { type: "button", class: "mthumb", title: "Open", onclick: () => open(a) }, iconed(KIND_GLYPH[a.kind] || "📄")); if (a.kind === "image" && a.size <= 1536000) mediaBytes(a, 1536000).then(f => f && pic.replaceChildren(h("img", { src: URL.createObjectURL(f), alt: "" }))).catch(() => {});
      return h("div", { class: "card" }, pic, h("div", { class: "ell small", title: a.filename }, a.filename), h("div", { class: "small mute" }, (KIND_NAME[a.kind] || "File") + " · " + size(a.size)), h("div", { class: "row" }, btn("Save a copy", () => save(a), "ghost small"), btn("Delete", async () => { if (await confirmIt("Delete file", `Delete ${a.filename} from the library?`, "Delete", "danger") && await act("media/delete", { asset_id: a.id }, "Deleted.")) load(); }, "ghost small danger"))); })
      : [h("p", { class: "mute" }, kind || q.value.trim() ? "No file matches that." : "Nothing here yet. Upload a picture, video, voice note or document and it can be sent from any chat, campaign or auto-reply.")]));
  }
  b.replaceChildren(card("Media library", h("p", { class: "small mute" }, "Pictures, videos, audio and documents"), h("div", { class: "bar" }, h("div", { class: "grow" }, q), up, btn("Upload files", () => up.click(), "primary")), chipBox, say, h("div", { class: "barline" }, bar), words, grid)); drawChips(); await load();
};

// ── the words that stop and start messages ──
SECTION.compliance = async function (b) {
  const s = (await api("consent/get")).settings || {}, stop = h("input", { value: (s.opt_out_keywords || []).join(", ") }), start = h("input", { value: (s.opt_in_keywords || []).join(", ") }), reply = h("input", { type: "checkbox", checked: s.confirm !== false }), bye = h("textarea", { rows: 3 }, s.opt_out_reply || ""), hi = h("textarea", { rows: 3 }, s.opt_in_reply || ""), say = h("div");
  b.replaceChildren(card("Opt-in and opt-out words", h("p", { class: "small mute" }, "When someone sends one of these words, Prism records it and stops or starts your messages to them. At most five of each, separated by commas."),
    setField("To stop messages", stop, "e.g. stop, unsubscribe, cancel"), setField("To start messages again", start, "e.g. start, subscribe"), checkLine(reply, "Reply to confirm"), setField("Reply when someone opts out", bye), setField("Reply when someone opts in", hi), say,
    h("div", { class: "row end" }, btn("Save", async () => {
      const out = commaTags(stop.value), inn = commaTags(start.value); if (out.length > 5) return fieldErr(stop, "At most five, separated by commas."); if (inn.length > 5) return fieldErr(start, "At most five, separated by commas.");
      try { await api("consent/save", { settings: { opt_out_keywords: out, opt_in_keywords: inn, confirm: reply.checked, opt_out_reply: bye.value.trim(), opt_in_reply: hi.value.trim() } }); say.replaceChildren(note("Saved.", "good")); } catch (e) { say.replaceChildren(note(e.message, "bad")); } }, "primary"))));
};

