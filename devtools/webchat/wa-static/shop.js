// The Shop and Forms tabs as shop_products.py, shop_orders.py, shop_payments.py, shop_settings.py and forms_page.py.
"use strict";

// a customer found by typing a name or a number (contact_picker.py)
function whoField(contact) {
  let chosen = contact || null, t = 0, tok = 0;
  const q = h("input", { placeholder: "Type a name or a number", "aria-label": "Find a customer", value: chosen ? chosen.name || phone(chosen.phone) : "" }), list = h("div", { class: "wholist" });
  const find = async () => { const mine = ++tok;
    try { const r = await api("contacts/list", { search: q.value.trim(), limit: 20 }); if (mine !== tok) return;
      list.replaceChildren(...((r.contacts || []).length ? r.contacts.map(k => h("button", { type: "button", onclick: () => { chosen = k; q.value = k.name || phone(k.phone); list.replaceChildren(h("div", { class: "small mute" }, "To: " + (k.name || "—") + " · " + phone(k.phone))); } }, h("b", null, k.name || "—"), "  " + phone(k.phone))) : [h("div", { class: "small mute" }, "Nobody found.")])); }
    catch (e) { list.replaceChildren(note(e.message, "bad")); } };
  q.oninput = () => { chosen = null; clearTimeout(t); t = setTimeout(find, 300); };
  if (!chosen) find();
  return { node: h("div", null, q, list), id: () => chosen && chosen.id };
}
// a dialog whose fields are nodes; ok() returns words to show, or a truthy result to close with
function ask(title, body, okLabel, ok, intro) {
  const err = h("div");
  return modal(title, h("div", null, intro ? h("p", { class: "mute" }, intro) : null, body, err), [["Cancel", null], [okLabel, async () => {
    try { const r = await ok(); if (typeof r === "string") { err.replaceChildren(note(r, "bad")); return undefined; } return r; } catch (e) { err.replaceChildren(note(e.message, "bad")); return undefined; } }, "primary"]]);
}

// ═════════════════════════════ Products ═════════════════════════════
const shopState = { q: "", cat: "", order: "", oq: "", pay: "" };
async function editProduct(p, done) {
  const o = p || {}, rs = v => v == null ? "" : (v / 100).toFixed(2);
  const ok = await form(p ? "Edit product" : "New product", [{ key: "name", label: "Name", value: o.name, required: true, placeholder: "Boundary wall panel" }, { key: "price", label: "Price (₹)", value: rs(o.price_paise), required: true, placeholder: "1299.50" },
    { key: "sale_price", label: "Sale price (₹)", value: rs(o.sale_price_paise), placeholder: "optional", hint: "Shown instead of the price when set." }, { key: "retailer_id", label: "Product code", value: o.retailer_id, placeholder: "made from the name", hint: "Your own code for it. Meta calls it the retailer id." },
    { key: "category", label: "Group", value: o.category, placeholder: "Walls" }, { key: "description", label: "Description", type: "textarea", value: o.description }, { key: "image_url", label: "Picture address", value: o.image_url, placeholder: "https://", hint: "A web address of a picture. Meta needs one to show the product in its catalogue." },
    { key: "url", label: "Page address", value: o.url, placeholder: "https://" }, { key: "available", label: "Available to order", type: "check", value: o.available !== false }], "Save",
    async v => { if (!v.sale_price) delete v.sale_price; await api("catalog/save", p ? { ...v, id: p.id } : v); toast("Saved."); return true; }, "What a customer sees when you send it in a chat.");
  if (ok) done();
}
async function importProducts(done) {
  const text = h("textarea", { rows: 8, placeholder: "id,title,price,category\nwall-6,Boundary wall panel,1299.50,Walls", "aria-label": "CSV text" }), file = h("input", { type: "file", accept: ".csv,.txt", onchange: async () => { if (file.files[0]) text.value = (await fileText(file.files[0])).replace(/^\uFEFF/, ""); } }), out = h("div"); let did = false;
  await modal("Import products", h("div", null, h("p", { class: "mute" }, "Columns it understands: title (or name), price, id, description, category, sale_price, availability."), setField("Choose a file", file), setField("Or paste it", text), out), [["Close", null], ["Import", async () => {
    if (!text.value.trim()) return fieldErr(text, "Paste the spreadsheet's text here, or choose a file above.");
    try { const r = await api("catalog/import", { csv: text.value }), bad = r.problems || []; did = true;
      out.replaceChildren(note(`${r.added || 0} added, ${r.updated || 0} updated.` + (bad.length ? `  ${r.skipped ?? bad.length} rows were skipped:  ` + bad.slice(0, 3).map(x => `row ${x.row}: ${x.error}`).join("; ") : ""), bad.length ? "" : "good")); }
    catch (e) { out.replaceChildren(note(e.message, "bad")); } return undefined; }, "primary"]]);
  if (did) done();
}
async function sendProduct(p) {
  const what = sel([...(p ? [["product", "This product: " + p.name]] : []), ["catalog", "The whole catalogue"]], p ? "product" : "catalog"), who = whoField(), words = h("input", { placeholder: "Have a look at this." });
  if (await ask("Send to a chat", h("div", null, setField("Send", what), setField("To", who.node), setField("Words with it", words)), "Send", async () => { if (!who.id()) return fieldErr(who.node, "Choose who to send it to.");
    await api("catalog/send", { kind: what.value, contact_id: who.id(), body: words.value.trim(), ...(what.value === "product" ? { retailer_id: p.retailer_id } : {}) }); return true; }, "Works inside the 24 hours after the customer last wrote.")) toast("Sent.");
}
async function productsView(body) {
  const again = () => productsView(body), r = await api("catalog/list", { q: shopState.q, category: shopState.cat }), rows = r.products || [];
  const q = h("input", { type: "search", class: "search", placeholder: "Search by name, code or group", value: shopState.q, onchange: () => { shopState.q = q.value.trim(); again(); } });
  const group = sel([["", "All groups"], ...(r.categories || []).map(c => [c, c])], shopState.cat, v => { shopState.cat = v; again(); }); group.setAttribute("aria-label", "Group");
  body.replaceChildren(h("div", { class: "bar" }, h("div", { class: "grow" }, q), h("div", null, group), btn("Import…", () => importProducts(again)), btn("Get from Meta", async () => { const x = await act("catalog/pull", {}); if (x) { toast(`From Meta: ${x.added || 0} new, ${x.updated || 0} updated.`); again(); } }, "ghost"),
      btn("Send to Meta", async () => { const x = await act("catalog/push", {}); if (x) { toast(`Sent ${x.sent || 0} products to Meta.`); again(); } }, "ghost"), btn("Send the catalogue", () => sendProduct(null), "ghost"), btn("Add product", () => editProduct(null, again), "primary")),
    ...(rows.length ? rows.map(p => h("div", { class: "card lcard" }, h("div", { class: "row" }, h("b", { class: "grow" }, p.name), p.category ? pill(p.category) : null, p.available ? pill("Available", "good") : pill("Not available")),
        h("div", { class: "small mute" }, [p.sale_price_paise != null ? `${money(p.sale_price_paise, p.currency)} (was ${money(p.price_paise, p.currency)})` : money(p.price_paise, p.currency), "Code " + p.retailer_id, p.synced_at ? "In your Meta catalogue" : "Not sent to Meta yet"].join("  ·  ")),
        h("div", { class: "row end" }, btn("Send to a chat…", () => sendProduct(p), "ghost small"), btn("Edit", () => editProduct(p, again), "small"),
          btn("Delete", async () => { if (await confirmIt("Delete product", `Delete “${p.name}”? Past orders keep their copy of it.`, "Delete", "danger") && await act("catalog/delete", { product_id: p.id }, "Deleted.")) again(); }, "ghost small danger"))))
      : [shopState.q || shopState.cat ? h("p", { class: "mute" }, "Nothing matches that.") : emptyState("🛍", "No products yet", "Add one, import a spreadsheet, or get your Meta catalogue.", btn("Add product", () => editProduct(null, again), "primary"))]));
}

// ═════════════════════════════ Orders ═════════════════════════════
const ORDER_WORDS = { draft: ["Cart", ""], awaiting_payment: ["Waiting for payment", "warn"], paid: ["Paid", "good"], processing: ["Being prepared", "info"], shipped: ["Shipped", "info"], completed: ["Done", "good"], failed: ["Payment failed", "bad"], cancelled: ["Cancelled", ""], refunded: ["Refunded", ""] };
const PAY_WORDS = { created: ["Not sent", ""], pending: ["Waiting", "warn"], captured: ["Received", "good"], failed: ["Failed", "bad"], expired: ["Ran out of time", "bad"], cancelled: ["Cancelled", ""], refunded: ["Refunded", ""], partially_refunded: ["Part refunded", "info"] };
const orderPill = s => pill(...(ORDER_WORDS[s] || [s, ""])), payPill = s => pill(...(PAY_WORDS[s] || [s, ""])), PAY_HOW = { razorpay: "Payment link", meta: "Pay in WhatsApp" };
const toPaise = s => { s = String(s).replace(/[,\s₹]/g, ""); return s === "" ? 0 : /^\d+(\.\d{1,2})?$/.test(s) ? Math.round(Number(s) * 100) : NaN; };
async function newOrder(done) {
  let cfg, products; try { [cfg, products] = await Promise.all([api("commerce/config/get").then(r => r.config || {}), api("catalog/list", { available: true }).then(r => r.products || [])]); } catch (e) { return toast(e.message, true); }
  const who = whoField(), lines = [], linesBox = h("div"), ship = h("input", { value: ((cfg.shipping_paise || 0) / 100).toFixed(2), inputmode: "decimal" }), disc = h("input", { value: "0", inputmode: "decimal" }), words = h("textarea", { rows: 2 }), sum = h("b"); let made = null;
  const unit = p => p.sale_price_paise != null ? p.sale_price_paise : p.price_paise;
  const line = () => { const l = { what: sel([["", "— choose —"], ...products.map(p => [p.retailer_id, p.name + "  ·  " + money(unit(p), p.currency)]), ["__custom__", "Something else…"]], ""), name: h("input", { placeholder: "What it is", hidden: true }), price: h("input", { placeholder: "Price", inputmode: "decimal", hidden: true, style: "width:100px" }), qty: h("input", { type: "number", min: 1, max: 1000, value: 1, style: "width:80px", "aria-label": "How many" }) };
    l.what.onchange = () => { l.name.hidden = l.price.hidden = l.what.value !== "__custom__"; total(); }; l.price.oninput = l.qty.oninput = total; lines.push(l); draw(); };
  const n = l => Math.max(1, Math.round(Number(l.qty.value)) || 1);
  function total() {                                       // shop_money.totals: tax is on the price after the discount
    const sub = lines.reduce((a, l) => { const p = products.find(x => x.retailer_id === l.what.value), u = p ? unit(p) : l.what.value === "__custom__" ? toPaise(l.price.value) : 0; return a + (u || 0) * n(l); }, 0), s = toPaise(ship.value), d = toPaise(disc.value);
    if (isNaN(s) || isNaN(d)) return sum.textContent = "";
    const off = Math.min(d, sub), tax = Math.round((sub - off) * (Number(cfg.tax_percent) || 0) / 100);
    sum.textContent = `Items ${money(sub)}  ·  Tax ${money(tax)}  ·  Shipping ${money(s)}  ·  Total ${money(sub - off + tax + s)}`;
  }
  const draw = () => { linesBox.replaceChildren(...lines.map((l, i) => h("div", { class: "row", style: "margin:6px 0" }, h("div", { class: "grow", style: "min-width:180px" }, l.what), l.name, l.price, l.qty, lines.length > 1 ? btn("✕", () => { lines.splice(i, 1); draw(); }, "ghost small") : null))); total(); };
  ship.oninput = disc.oninput = total; line();
  const ok = await ask("New order", h("div", null, setField("Customer", who.node), h("div", { class: "sect" }, "Items"), linesBox, btn("+ Add another item", line, "ghost small"), h("div", { class: "row two" }, setField("Shipping (₹)", ship), setField("Discount (₹)", disc)), setField("Note", words), sum), "Make the order", async () => {
    const items = lines.map(l => l.what.value === "__custom__" ? l.name.value.trim() ? { name: l.name.value.trim(), price: l.price.value.trim(), quantity: n(l) } : null : l.what.value ? { retailer_id: l.what.value, quantity: n(l) } : null).filter(Boolean);
    if (!items.length) return fieldErr(linesBox, "Add at least one item.");
    made = (await api("orders/create", { contact_id: who.id() || null, items, shipping: ship.value.trim() || "0", discount: disc.value.trim() || "0", ...(words.value.trim() ? { note: words.value.trim() } : {}) })).order; return true; }, "Choose the customer and what they are buying.");
  if (ok) { toast(`Order ${made.reference_id} made.`); await orderDialog(made.id); done(); }
}
async function ordersView(body) {
  const again = () => ordersView(body), r = await api("orders/list", { status: shopState.order, q: shopState.oq }), rows = r.orders || [], open = async o => { await orderDialog(o.id); again(); };
  const names = { ...Object.fromEntries(Object.entries(ORDER_WORDS).map(([k, v]) => [k, v[0]])), draft: "Carts" };
  const q = h("input", { type: "search", class: "search", placeholder: "Search by reference or customer", value: shopState.oq, onchange: () => { shopState.oq = q.value.trim(); again(); } }), st = sel([["", "All orders"], ...Object.entries(names)], shopState.order, v => { shopState.order = v; again(); }); st.setAttribute("aria-label", "Show");
  body.replaceChildren(h("div", { class: "bar" }, h("div", { class: "grow" }, q), h("div", null, st), btn("New order", () => newOrder(again), "primary")), h("p", { class: "small mute" }, Object.entries(r.counts || {}).map(([k, n]) => (names[k] || k) + " " + n).join("  ·  ")),
    ...(rows.length ? rows.map(o => h("div", { class: "card lcard" }, h("div", { class: "row" }, h("b", { class: "grow" }, (o.contact_name || "No customer yet") + "  ·  " + money(o.total_paise, o.currency)), o.source === "cart" ? pill("From WhatsApp cart", "info") : null, orderPill(o.status)),
        h("div", { class: "small mute" }, [(o.items || []).map(i => i.quantity + " × " + i.name).join(", ").slice(0, 140), o.reference_id, when(o.created_at)].join("  ·  ")),
        h("div", { class: "row end" }, ["draft", "failed"].includes(o.status) && o.contact_id ? btn("Ask to pay", () => open(o), "small") : null, btn("Open", () => open(o), "ghost small"))))
      : [shopState.order || shopState.oq ? h("p", { class: "mute" }, "No orders match.") : emptyState("🧾", "No orders yet", "A customer's cart from your catalogue shows up here, or make an order yourself.", btn("New order", () => newOrder(again), "primary"))]));
}

// ═════════════════════════════ Payments ═════════════════════════════
async function paymentsView(body) {
  const again = () => paymentsView(body), [d, people, rows] = await Promise.all([api("payments/dashboard"), api("payments/retarget", {}).then(r => r.people || []), api("payments/list", { status: shopState.pay }).then(r => r.payments || [])]);
  const g = k => d[k] || { count: 0, paise: 0 }, big = (v, l, small) => h("div", { class: "stat" }, h("span", null, l), h("b", null, v), small ? h("span", null, small) : null), WHY = { failed: "failed", expired: "ran out of time", cancelled: "was cancelled", pending: "still open", created: "not sent" };
  const st = sel([["", "All payments"], ...["pending", "captured", "failed", "expired", "cancelled", "partially_refunded", "refunded"].map(k => [k, PAY_WORDS[k][0]])], shopState.pay, v => { shopState.pay = v; again(); }); st.setAttribute("aria-label", "Show");
  body.replaceChildren(h("div", { class: "stats" }, big(money(d.received_paise), "Received", d.received_count === 1 ? "1 payment" : (d.received_count || 0) + " payments"), big(money(d.refunded_paise), "Given back"), big(money(d.net_paise), "Kept", d.received_count ? money(d.average_paise) + " on average" : ""),
      big(g("pending").count, "Waiting", d.abandoned ? d.abandoned + " left open over an hour" : money(g("pending").paise)), big(g("failed").count + g("expired").count, "Failed or ran out", money(g("failed").paise + g("expired").paise)), big((d.conversion_percent || 0) + "%", "Paid after asking")),
    card("Received each day", bars((d.days || []).map(x => ({ day: x.day, rs: Math.round(x.paise / 100) })), [["rs", "Received (₹)", "#C8161D"]]), h("p", { class: "small mute" }, (d.methods || []).map(m => `${String(m.method).toUpperCase()} ${money(m.paise)} (${m.count})`).join("  ·  ") || "Nothing received in this period yet.")),
    card("People to remind", h("p", { class: "small mute" }, "Their payment failed, ran out of time or was left open, and they have not paid since. Open the order to ask again."), ...(people.length ? people.map(p => h("div", { class: "row", style: "margin:4px 0" }, h("span", { class: "grow small" }, `${p.name || phone(p.phone) || "Unknown"}  ·  ${money(p.total_paise, p.currency)}  ·  payment ${WHY[p.payment_status] || p.payment_status}`),
      btn("Open order", async () => { await orderDialog(p.order_id); again(); }, "ghost small"))) : [h("p", { class: "small mute" }, "Nobody to remind.")])),
    h("div", { class: "bar", style: "margin-top:14px" }, h("b", { class: "grow" }, "Payments"), h("div", null, st)),
    ...(rows.length ? rows.map(p => h("div", { class: "card row" }, h("span", { class: "grow small" }, [p.contact_name || "Unknown", money(p.amount_paise, p.currency), p.reference_id, PAY_HOW[p.provider] || p.provider, p.method ? p.method.toUpperCase() : "", when(p.paid_at || p.created_at)].filter(Boolean).join("  ·  ")), payPill(p.status),
      ["created", "pending"].includes(p.status) ? btn("Check", async () => { if (await act("payments/check", { payment_id: p.id }, "Checked with the gateway.")) again(); }, "ghost small") : null,
      ["captured", "partially_refunded"].includes(p.status) ? btn("Give money back…", async () => { if (await refundDialog(p.id)) { toast("Recorded."); again(); } }, "ghost small") : null)) : [h("p", { class: "mute" }, "No payments yet. Ask a customer to pay from an order.")]));
}

// ═════════════════════════════ Shop settings ═════════════════════════════
async function shopSettings(body) {
  const [c, vis] = await Promise.all([api("commerce/config/get").then(r => r.config || {}), api("catalog/visibility").catch(() => ({}))]);
  const inp = (v, p, o) => h("input", { value: v ?? "", placeholder: p || "", ...o }), secret = set => h("input", { type: "password", autocomplete: "off", placeholder: set ? "Saved — leave blank to keep" : "" });
  const f = { id: inp(c.catalog_id, "5551234567"), name: inp(c.catalog_name, "Shakti shop"), cur: inp(c.currency || "INR", "INR", { maxlength: 3 }), tax: inp(c.tax_percent ?? 0, "18"), ship: inp(((c.shipping_paise || 0) / 100).toFixed(2), "50"), exp: inp(c.order_expiry_hours ?? 48, "48"),
    key: inp(c.razorpay_key_id, "rzp_live_…"), sec: secret(c.razorpay_secret_set), hook: secret(c.razorpay_webhook_set), conf: inp(c.payment_configuration, "shakti-upi") };
  const show = h("input", { type: "checkbox", checked: !!vis.catalog_visible }), cart = h("input", { type: "checkbox", checked: !!vis.cart_enabled }), found = h("select", { hidden: true, "aria-label": "Your catalogues" }), msg = h("div"); let cats = [];
  const picked = () => { const x = cats[found.value]; if (x) { f.id.value = x.id; f.name.value = x.name || ""; } }; found.onchange = picked;
  const rz = h("div", null, setField("Key id", f.key, "From Razorpay → Account & Settings → API keys."), setField("Key secret", f.sec, "Stored encrypted; leave blank to keep the one saved."), setField("Webhook secret", f.hook, "Make up a long secret, put it here and in Razorpay's webhook settings."),
      setField("Webhook address", h("div", { class: "row", style: "flex-wrap:nowrap" }, inp(c.webhook_url, "", { readonly: true }), btn("Copy", () => navigator.clipboard.writeText(c.webhook_url || "").then(() => toast("Copied.")), "small")), "In Razorpay → Webhooks, add this address and tick: payment_link.paid, payment_link.expired, payment_link.cancelled, payment.failed.")),
    mt = h("div", null, setField("Payment configuration name", f.conf, "The name of the payment setup in WhatsApp Manager → Payments. It needs Meta's approval first, and the customer's phone must support it."));
  const way = sel([["none", "Not set up yet"], ["razorpay", "Razorpay payment links"], ["meta", "Pay inside WhatsApp (Meta payments)"]], c.gateway || "none", () => gate()), gate = () => { rz.hidden = way.value !== "razorpay"; mt.hidden = way.value !== "meta"; }; gate();
  const v = x => x.value.trim();
  body.replaceChildren(card("Your catalogue", h("p", { class: "small mute" }, "The products customers browse and put in a cart inside WhatsApp. Make one in Meta's Commerce Manager and connect it to your number."),
      setField("Catalogue number", h("div", { class: "row", style: "flex-wrap:nowrap" }, f.id, btn("Find mine", async () => { const r = await act("catalog/catalogs", {}); if (!r) return; cats = r.catalogs || []; found.hidden = !cats.length; found.replaceChildren(...cats.map((x, i) => h("option", { value: i }, (x.name || "Catalogue") + "  ·  " + x.id)));
        if (cats.length) picked(); else toast("Meta shows no catalogue connected to your number. Connect one in Commerce Manager.", true); }, "small")), "The number shown for your catalogue in Commerce Manager."), found, setField("Name", f.name),
      checkLine(show, "Show the catalogue button at the top of every chat"), checkLine(cart, "Let customers add products to a cart"),
      btn("Apply to my number", async () => { const r = await act("catalog/set_visibility", { catalog_visible: show.checked, cart_enabled: cart.checked }, "Your number now shows these in chats."); if (r) { show.checked = !!r.catalog_visible; cart.checked = !!r.cart_enabled; } }, "small")),
    card("Prices", h("p", { class: "small mute" }, "Used for every new order. Tax is worked out on the price after any discount."), h("div", { class: "row two" }, setField("Currency", f.cur), setField("Tax (%)", f.tax), setField("Shipping (₹)", f.ship), setField("Request open (hours)", f.exp))),
    card("How customers pay", h("div", { class: "row end" }, c.ready ? pill("Ready to take payments", "good") : pill("Not ready to take payments", "warn")), setField("Way of paying", way), rz, mt), msg,
    h("div", { class: "row", style: "margin-top:12px" }, btn("Save", async () => {
      const r = await act("commerce/config/save", { catalog_id: v(f.id), catalog_name: v(f.name), currency: v(f.cur) || "INR", tax_percent: v(f.tax) || "0", shipping: v(f.ship) || "0", order_expiry_hours: v(f.exp) || "48", gateway: way.value, payment_configuration: v(f.conf), razorpay_key_id: v(f.key),
        ...(v(f.sec) ? { razorpay_secret: v(f.sec) } : {}), ...(v(f.hook) ? { razorpay_webhook_secret: v(f.hook) } : {}) });
      if (r) { toast((r.config || {}).ready ? "Saved." : "Saved. Customers can't be asked to pay yet — finish the way of paying above."); shopSettings(body); } }, "primary")));
}

// ═════════════════════════════ Forms ═════════════════════════════
const manyWords = (n, one) => n + " " + one + (n === 1 ? "" : "s"), formSize = (s, f) => manyWords(s || 0, "screen") + ", " + manyWords(f || 0, "field");
PAGES.forms.render = async function (root, args) {
  if (args.form_id) return formEditor(root, args.form_id);
  const list = (await api("forms/list")).forms || [], again = () => go("forms"), make = async data => { const r = await act("forms/create", data); if (r) go("forms", { form_id: r.form.id }); };
  const fresh = async () => {
    let t; try { t = (await api("forms/templates")).templates || []; } catch (e) { return toast(e.message, true); }
    const key = await new Promise(done => modal("New form", h("div", null, h("p", { class: "mute" }, "Start from a ready form and change what you like, or start empty."), t.map(x => h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, x.name), x.live ? pill("Live times", "info") : null,
      btn("Use this", e => { const d = e.currentTarget.closest("dialog"); d.close(); d.remove(); done(x.key); }, "small")), h("div", { class: "small mute" }, x.about), h("div", { class: "small mute" }, formSize(x.screens, x.fields))))), [["Start empty", ""], ["Cancel", null, "primary"]]).then(done));
    if (key != null) make(key ? { template: key } : { name: "New form", screens: [{ id: "SCREEN_A", title: "Your details", button: "Send", texts: [], fields: [] }] });
  };
  const row = f => { const [w, tone] = FORM_STATUS[f.status] || [f.status || "", ""], pub = f.status === "published";
    return h("div", { class: "card lcard" }, h("div", { class: "row" }, h("b", { class: "grow" }, f.name), f.endpoint ? pill("Live times", "info") : null, pill(w, tone)), h("div", { class: "small mute" }, formSize(f.screens_count, f.fields_count) + "  ·  " + manyWords(f.responses || 0, "answer")),
      (f.problems || []).length ? h("div", { class: "small errtext" }, "Meta said: " + (f.problems[0].message || "")) : null,
      h("div", { class: "row end" }, pub ? btn("Send…", () => sendForm(f), "small") : null, pub || f.responses ? btn("Answers", () => formAnswers(f), "ghost small") : null, pub ? btn("Retire", () => retireForm(f, again), "ghost small") : null,
        btn("Copy", async () => { if (await act("forms/duplicate", { form_id: f.id }, "Copied.")) again(); }, "ghost small"), btn("Edit", () => go("forms", { form_id: f.id }), "small"),
        btn("Delete", async () => { if (await confirmIt("Delete form", `Delete “${f.name}”? Its answers are deleted with it.`, "Delete", "danger") && await act("forms/delete", { form_id: f.id }, "Deleted.")) again(); }, "ghost small danger"))); };
  root.replaceChildren(h("div", { class: "bar" }, h("span", { class: "mute grow" }, "A form opens inside the chat. Customers fill it in without leaving WhatsApp, and you get their answers as a tidy list."), btn("New form", fresh, "primary")),
    ...(list.length ? list.map(row) : [emptyState("📋", "No forms yet", "Start from a ready form: enquiries, booking a visit, feedback, a quotation.", btn("New form", fresh, "primary"))]));
};
async function retireForm(f, done) { if (await confirmIt("Retire form", `Retire “${f.name}”? It can no longer be sent. Answers already received are kept.`, "Retire", "danger") && await act("forms/retire", { form_id: f.id }, "Retired.")) done(); }
async function sendForm(f, contact) {
  const who = whoField(contact), words = h("input", { value: "Please fill in this short form." }), b = h("input", { value: "Open form", maxlength: 30 });
  if (await ask(`Send “${f.name}”`, h("div", null, setField("To", who.node), setField("Words above the button", words), setField("Button words", b)), "Send", async () => { if (!who.id()) return fieldErr(who.node, "Choose who to send it to.");
    await api("forms/send", { form_id: f.id, contact_id: who.id(), body: words.value.trim(), button: b.value.trim() }); return true; }, "Works inside the 24 hours after the customer last wrote.")) toast("Sent.");
}
async function formAnswers(f) {
  let rows; try { rows = (await api("forms/responses", { form_id: f.id })).responses || []; } catch (e) { return toast(e.message, true); }
  await modal(`Answers to “${f.name}”`, h("div", null, rows.length ? rows.map(r => h("div", { class: "card" }, h("b", null, (r.contact_name || (r.answers || {}).name || "Unknown") + "  ·  " + when(r.created_at)), Object.entries(r.answers || {}).map(([k, v]) => h("div", { class: "small" }, k + ":  " + (Array.isArray(v) ? v.join(", ") : v)))))
    : h("p", { class: "mute" }, "Nobody has filled this in yet.")), [["Download as a spreadsheet", async () => { const r = await act("forms/export", { form_id: f.id }); if (r) download("answers.csv", r.csv || ""); return undefined; }], ["Close", null, "primary"]]);
}
