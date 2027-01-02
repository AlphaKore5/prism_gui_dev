// Draws a desktop Prism screen (mirror.py) as a web page and sends back what the person does.
"use strict";
const $ = s => document.querySelector(s), EMBEDDED = window.parent !== window;
const drawn = new Set(), byId = new Map();              // stylesheets we have; control number -> element
let seen = "", tab = "", line = Promise.resolve(), waiting = 0, timer = 0, lastSpot = null, ringed = null;

const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function toast(text, link) {
  const t = $("#toast"); t.replaceChildren(text);
  if (link) { const a = h("a", "", " Open"); a.href = link; a.target = "_blank"; a.rel = "noopener"; t.append(a); }
  t.hidden = false; if (t.showPopover) { t.popover = "manual"; if (t.matches(":popover-open")) t.hidePopover(); t.showPopover(); }      // above an open dialog too
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; if (t.hidePopover && t.matches(":popover-open")) t.hidePopover(); }, link ? 9000 : 4500);
}

// ── talking to the server, one thing at a time and in order ──────────────
function ask(route, data = {}) {
  waiting++;
  line = line.then(async () => {
    try {
      const r = await fetch(BASE + "/" + route, { method: "POST", headers: { "X-Prism": TOKEN }, body: JSON.stringify({ ...data, seen, css: [...drawn] }) });
      if (r.status === 401 || r.status === 403) return location.reload();
      const got = await r.json();
      if (!got.ok) { quiet += 3; return toast(got.error || "That did not work."); }
      take(got);
    } catch (e) { quiet += 3; toast("Prism could not be reached. Check the internet and try again."); console.error(e); }
    finally { waiting--; next(); }
  });
  return line;
}
let quiet = 0;
function next() {                                       // look again: soon while things change, slower when nothing does
  clearTimeout(timer);
  timer = setTimeout(() => waiting ? next() : ask("see"), document.hidden ? 8000 : Math.min(2000, 350 + quiet * 250));
}
const typing = new Map();                               // boxes with words not sent yet
function flush() { for (const [el, t] of typing) { clearTimeout(t); sendText(el); } }
function sendText(el) { typing.delete(el); el._srv = el.value; ask("act", { do: "text", i: el._n.i, v: el.value }); }
function act(el, what, more = {}) { flush(); quiet = 0; if (el && el.getBoundingClientRect) lastSpot = el; return ask("act", { do: what, i: el._n ? el._n.i : el.i, ...more }); }

function take(got) {
  for (const [name, css] of Object.entries(got.css || {})) { drawn.add(name); $("#app").append(`@layer ${name === "app" ? "app" : "own"} {\n${css}\n}\n`); }
  if (got.tree) {
    seen = got.tag; quiet = 0;
    byId.clear();
    const main = $("#main"), root = draw(got.tree.root, main._root);
    if (root !== main._root) { main.replaceChildren(root); main._root = root; }
    overlays(got.tree.over);
    if (ringed && !document.querySelector(".k-tour")) { ringed.classList.remove("ringed"); ringed = null; }
  } else quiet++;
  if (got.tab && got.tab !== tab) { const first = !tab; tab = got.tab; if (location.hash.slice(1) !== tab) history[first ? "replaceState" : "pushState"](null, "", "#" + tab); }
  (got.events || []).forEach(happen);
}

function happen(e) {
  if (e.do === "say") toast(e.text);
  else if (e.do === "copy") navigator.clipboard.writeText(e.text).then(() => toast("Copied."), () => toast("Your browser did not allow copying."));
  else if (e.do === "open") {
    if (/^(mailto|tel):/i.test(e.url)) location.href = e.url;
    else if (/^https?:/i.test(e.url) && !window.open(e.url, "_blank", "noopener")) toast("Your browser may have blocked the page.", e.url);
  } else if (e.do === "download") { const a = h("a"); a.href = e.url; a.download = e.name; document.body.append(a); a.click(); a.remove(); toast("Downloading " + e.name); }
  else if (e.do === "pick") pick(e);
}
function pick(e) {
  const input = h("input"); input.type = "file"; input.multiple = e.many; input.accept = e.accept || "";
  const put = (name, body, more) => fetch(BASE + "/upload", { method: "POST", headers: { "X-Prism": TOKEN, "X-Pick": e.id, "X-Filename": encodeURIComponent(name), "X-Done": more ? "" : "1" }, body });
  let done = false;
  const finish = async files => {
    if (done) return; done = true; box.remove();
    const big = files.filter(f => f.size > 10e6), ok = files.filter(f => f.size <= 10e6);
    if (big.length) toast("That file is too big (10 MB at most).");
    if (!ok.length) await put("", "", false);
    for (let i = 0; i < ok.length; i++) await put(ok[i].name, ok[i], i < ok.length - 1);
    quiet = 0; ask("see");
  };
  const box = h("dialog"), words = h("div", "QMessageBox");
  const choose = h("button", "plain first", "Choose a file"), stop = h("button", "plain", "Cancel");
  words.append(h("p", "", "Pick the file from your computer or phone."), choose, " ", stop); box.append(words); document.body.append(box); box.showModal();
  choose.onclick = () => input.click(); stop.onclick = () => finish([]); box.oncancel = ev => { ev.preventDefault(); finish([]); };
  input.onchange = () => finish([...input.files]);
}

// ── drawing: an element is kept as long as its control is, so typing and scrolling are not disturbed ──
function draw(n, old) {
  const k = n.k || "box";
  let el = old && old._k === k && (!old._n.i || old._n.i === n.i) ? old : null;
  if (!el) { el = make[k] ? make[k](n) : h("div"); el._k = k; }
  const was = el._n; el._n = n;
  if (n.i) byId.set(n.i, el);
  const cls = ["k-" + k, n.c || "", n.n ? "n-" + n.n : "", n.q || "", n.off ? "off" : "", n.on ? "on" : ""];
  for (const f of ["wrap", "cut", "caps", "mark", "sel", "down"]) if (n[f]) cls.push(f);
  if (n.rule) cls.push("rule-" + n.rule);
  if (k === "label" && n.W != null && n.H != null) cls.push("fixed");
  if (n.W >= 200) cls.push("big");
  if (n.lay) cls.push("d-" + n.lay.d);
  if (n.float) cls.push("on-top");
  el.className = cls.filter(Boolean).join(" ") + (el === ringed ? " ringed" : "");
  for (const a of el.getAttributeNames()) if (a.startsWith("data-p-") && !(a.slice(7) in (n.p || {}))) el.removeAttribute(a);
  for (const [p, v] of Object.entries(n.p || {})) el.setAttribute("data-p-" + p, v);
  if (n.tip) el.title = n.tip; else el.removeAttribute("title");
  let css = n.s || "";
  if (n.W != null) css += k === "button" && n.text ? `;min-width:${n.W}px;flex-shrink:0` : `;width:${n.W}px;flex-shrink:0`;
  if (n.xw) css += `;max-width:${n.xw}px`;
  if (n.mw && k !== "spin") css += `;min-width:min(${n.mw}px,100%)`;
  if (n.H != null && (k !== "label" || n.W != null)) css += k === "button" || k === "line" || k === "combo" ? `;min-height:${n.H}px` : `;height:${n.H}px`;
  if (n.pad) css += `;padding:${n.pad.map(x => x + "px").join(" ")}`;
  if (n.ta) css += ";text-align:" + n.ta;
  if (n.lay) css += layout(n.lay);
  if (n.float) css += `;top:${n.float[1]}px;width:min(${n.float[2]}px,100%);height:${n.float[3]}px;` + (n.right ? "right:0" : `left:${n.float[0]}px`);
  el._css = css; el.style.cssText = css;
  if (n.press) { el.dataset.press = 1; if (k === "box" || k === "label") pressable(el); }
  if (fill[k]) fill[k](el, n, was);
  if (n.lay) kids(el, [...n.lay.items, ...(n.over || [])], n.lay);
  return el;
}
function layout(l) {
  let s = l.m.some(Boolean) ? `;padding:${l.m.map(x => x + "px").join(" ")}` : "";
  if (l.gap2) s += `;gap:${l.gap2[0]}px ${l.gap2[1]}px`; else if (l.gap) s += `;gap:${l.gap}px`;
  if (l.d === "grid") s += `;grid-template-columns:${l.cols.map(c => c ? `minmax(0,${c}fr)` : "auto").join(" ")}`;
  return s;
}
const AL = { l: "flex-start", c: "center", r: "flex-end", t: "flex-start", b: "flex-end" };
function place(el, n, l) {                              // where a control sits in its row, column or grid
  let s = "";
  if (l.d === "row") {
    s += n.g ? `;flex:${n.g} 1 auto` : n.W != null || n.k === "button" || (n.k === "label" && !n.wrap && !n.cut) ? ";flex-shrink:0" : "";
    if (n.al && n.al[1]) s += ";align-self:" + AL[n.al[1]];
    if (n.al && n.al[0] === "r") s += ";margin-left:auto";
  } else if (l.d === "col") {
    s += n.g ? `;flex:${n.g} 1 auto;min-height:0` : ";flex:0 0 auto";
    if (n.al && n.al[0]) s += ";align-self:" + AL[n.al[0]];
    else if (n.k === "button" && n.W == null) s += ";align-self:stretch";
  } else if (l.d === "grid" && n.at) {
    s += `;grid-area:${n.at[0] + 1}/${n.at[1] + 1}/span ${Math.max(1, n.at[2])}/span ${Math.max(1, n.at[3])}`;
    if (n.al && n.al[1]) s += ";align-self:" + (n.al[1] === "t" ? "start" : n.al[1] === "b" ? "end" : "center");
    if (n.al && n.al[0]) s += ";justify-self:" + (n.al[0] === "r" ? "end" : n.al[0] === "c" ? "center" : "start");
  }
  if (n.k === "gap") s += l.d === "row" ? `;min-width:${n.size}px` : `;min-height:${n.size}px`;
  if (s) el.style.cssText = (el._css || "") + s;
}
function kids(el, nodes, l) {
  const before = el._kids || new Map(), now = new Map(); let at = el.firstChild;
  nodes.forEach((n, i) => {
    const key = n.i || "p" + i, e = draw(n, before.get(key));
    if (l && !n.float) place(e, n, l);
    now.set(key, e);
    if (e === at) at = at.nextSibling; else el.insertBefore(e, at);
  });
  for (const c of now.values()) if (c._k === "check" && !c._n.text && !c._n.name && !c._n.tip) c._i.setAttribute("aria-label", "Select " + ((el.querySelector(".k-label.cut") || {}).textContent || "this row"));
  while (at) { const gone = at; at = at.nextSibling; gone.remove(); }
  el._kids = now;
}
function pressable(el) {
  if (el._press) return; el._press = 1;
  if (el._n.k !== "label") { el.tabIndex = 0; el.setAttribute("role", "button"); }
  el.addEventListener("click", e => { if (e.target.closest("button,input,label,a,select,textarea") && e.target.closest("button,input,label,a,select,textarea") !== el) return; e.stopPropagation(); act(el, "press"); });
  el.addEventListener("keydown", e => { if (e.target === el && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); act(el, "press"); } });
}
function safe(html) {                                   // words from the web can be inside: only plain formatting and web links survive
  const from = new DOMParser().parseFromString(html, "text/html").body, out = document.createDocumentFragment();
  const walk = (a, b) => { for (const c of a.childNodes) {
    if (c.nodeType === 3) b.append(c.data);
    else if (c.nodeType === 1 && !/^(SCRIPT|STYLE|HEAD|TITLE)$/.test(c.tagName)) {
      const t = /^(B|I|U|BR|P|UL|OL|LI|STRONG|EM|A|H1|H2|H3|H4|TABLE|TR|TD|TH|TBODY)$/.test(c.tagName) ? h(c.tagName) : h("span");
      if (c.tagName === "A") { t.href = "#"; t.dataset.to = c.getAttribute("href") || ""; }
      walk(c, t); b.append(t);
    }
  } };
  walk(from, out); return out;
}
const pic = img => { const i = h("img"); i.src = BASE + "/img/" + img.src; i.width = img.w; i.height = img.h; i.alt = ""; i.draggable = false; return i; };
const named = (el, n) => { const name = n.name || (!n.text && n.tip) || ""; if (name) el.setAttribute("aria-label", name); else el.removeAttribute("aria-label"); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function box(tag, type) {                               // a place to type: sent shortly after the last key
  const e = h(tag); if (type) e.type = type;
  e.addEventListener("input", () => { clearTimeout(typing.get(e)); typing.set(e, setTimeout(() => sendText(e), 250)); });
  e.addEventListener("keydown", ev => {
    if (ev.isComposing) return;
    if (ev.key === "Enter" && (tag === "input" || ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); act(e, "key", { v: "Enter", ctrl: ev.ctrlKey || ev.metaKey }); }
    if (ev.key === "Escape" && tag === "input" && e.value) { ev.preventDefault(); ev.stopPropagation(); act(e, "key", { v: "Escape" }); }
  });
  e.addEventListener("paste", ev => { const t = (ev.clipboardData || {}).getData?.("text") || ""; if (tag === "input" && /[\n,]/.test(t.trim())) { ev.preventDefault(); act(e, "paste", { v: t }); } });
  e.addEventListener("change", () => { if (tag === "input") { flush(); ask("act", { do: "left", i: e._n.i }); } });
  return e;
}
function setText(e, n) {                                // what is being typed wins, unless the screen itself changed the box
  if (typing.has(e) || e._srv === n.v) return;
  if (e.value !== n.v) e.value = n.v; e._srv = n.v;
}
const make = {
  button: () => { const e = h("button"); e.type = "button"; e.onclick = ev => { ev.stopPropagation(); if (!e._n.off) act(e, "click"); }; return e; },
  press: () => { const e = h("div"); e.tabIndex = 0; e.setAttribute("role", "button");
    e.onclick = ev => { if (ev.target.closest(".k-button")) return; if (!e._n.off) act(e, "click"); };
    e.onkeydown = ev => { if (ev.target !== e) return; if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); act(e, "click"); } else if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); act(e, "key", { v: "Delete" }); } }; return e; },
  switch: () => { const e = h("button"); e.type = "button"; e.setAttribute("role", "switch"); e.onclick = ev => { ev.stopPropagation(); act(e, "click"); }; return e; },
  check: () => { const e = h("label"), i = h("input"); i.type = "checkbox"; e._i = i; e.append(i, h("span")); i.onclick = ev => { ev.stopPropagation(); act(e, "click"); }; return e; },
  radio: () => { const e = make.check(); e._i.type = "radio"; return e; },
  line: n => box("input", n.secret ? "password" : "text"),
  area: () => box("textarea"),
  spin: () => { const e = h("span"), i = h("input"); i.type = "number"; e._i = i; e.append(h("span"), i, h("span")); i.onchange = () => i.value !== "" && act(e, "value", { v: i.value }); return e; },
  date: () => { const e = h("input"); e.type = "date"; e.onchange = () => e.value && act(e, "value", { v: e.value }); return e; },
  combo: () => { const e = h("select"); e.onchange = () => act(e, "value", { v: e.selectedIndex }); return e; },
  either: () => { const e = h("span"), i = h("input"), l = h("datalist"); l.id = "list" + Math.random().toString(36).slice(2); i.setAttribute("list", l.id); i.autocomplete = "off"; e._i = i; e.append(i, l); i.onchange = () => act(e, "value", { text: i.value }); return e; },
  label: () => { const e = h("div"); e.addEventListener("click", ev => { const a = ev.target.closest("a"); if (!a || a.dataset.to == null) return; ev.preventDefault(); ev.stopPropagation();
    if (/^https?:/i.test(a.dataset.to)) window.open(a.dataset.to, "_blank", "noopener"); else act(e, "link", { v: a.dataset.to }); }); return e; },
  tabs: () => { const e = h("div"), strip = h("div", "strip"); strip.setAttribute("role", "tablist"); e._strip = strip; e._page = h("div", "page"); e.append(strip, e._page);
    strip.onkeydown = ev => { const b = { ArrowRight: "nextElementSibling", ArrowLeft: "previousElementSibling" }[ev.key], to = b && document.activeElement[b]; if (to) { ev.preventDefault(); to.focus(); to.click(); } }; return e; },
  list: () => { const e = h("div"); e.setAttribute("role", "listbox"); return e; },
  bar: () => { const e = h("div"); e.append(h("i")); e.setAttribute("role", "progressbar"); return e; },
  table: () => { const e = h("div"); e.append(h("table")); return e; },
};
const fill = {
  button(e, n, was) {
    if (was && was.text === n.text && same(was.img, n.img) && was.menu === n.menu) { /* same face */ }
    else { e.replaceChildren(...(n.img ? [pic(n.img)] : []), ...(n.text ? [n.text] : [])); if (n.menu) e.append(h("i", "more")); }
    named(e, n); e.setAttribute("aria-disabled", !!n.off); if (n.on != null) e.setAttribute("aria-pressed", !!n.on); if (n.menu) e.setAttribute("aria-haspopup", "menu");
  },
  press: (e, n) => named(e, n),
  switch(e, n) { named(e, n); e.setAttribute("aria-checked", !!n.on); },
  check(e, n) { e._i.checked = !!n.on; e._i.indeterminate = !!n.part; e._i.disabled = !!n.off; if (e.lastChild.textContent !== n.text) e.lastChild.textContent = n.text; named(e._i, n); },
  radio: (e, n) => fill.check(e, n),
  line(e, n) { setText(e, n); e.placeholder = n.ph || ""; e.readOnly = !!n.ro; e.disabled = !!n.off; e.autocomplete = n.secret ? "new-password" : "off"; if (n.max > 0) e.maxLength = n.max; e.setAttribute("aria-label", n.name || n.ph || n.tip || "Text"); },
  area(e, n) { setText(e, n); e.placeholder = n.ph || ""; e.readOnly = !!n.ro; e.disabled = !!n.off; e.setAttribute("aria-label", n.name || n.ph || n.tip || "Text"); },
  spin(e, n) { const i = e._i; if (document.activeElement !== i || e._srv !== n.v) i.value = n.v; e._srv = n.v; i.min = n.lo; i.max = n.hi; i.step = n.step; i.disabled = !!n.off; e.firstChild.textContent = n.pre; e.lastChild.textContent = n.special && n.v === n.lo ? n.special : n.suf; i.setAttribute("aria-label", n.name || n.tip || "Number"); },
  date(e, n) { if (e._srv !== n.v) e.value = n.v; e._srv = n.v; e.disabled = !!n.off; e.setAttribute("aria-label", n.name || n.tip || "Date"); },
  combo(e, n, was) { if (!was || !same(was.items, n.items)) e.replaceChildren(...n.items.map(t => h("option", "", t))); e.selectedIndex = n.v; e.disabled = !!n.off; e.setAttribute("aria-label", n.name || n.tip || "Choose"); },
  either(e, n, was) { const i = e._i; if (e._srv !== n.v) i.value = n.v; e._srv = n.v; i.placeholder = n.ph || ""; i.disabled = !!n.off; i.setAttribute("aria-label", n.name || n.ph || n.tip || "Type or choose"); if (!was || !same(was.items, n.items)) e.lastChild.replaceChildren(...n.items.filter(Boolean).map(t => { const o = h("option"); o.value = t; return o; })); },
  label(e, n, was) { if (was && was.text === n.text && was.html === n.html) return; if (n.html != null) e.replaceChildren(safe(n.html)); else e.textContent = n.text; },
  img(e, n, was) { if (was && same(was.img, n.img)) return; e.replaceChildren(...(n.img ? [pic(n.img)] : [])); },
  bar(e, n) { e.firstChild.style.width = Math.round(Math.max(0, Math.min(1, n.v)) * 100) + "%"; e.setAttribute("aria-valuenow", Math.round(n.v * 100)); },
  tabs(e, n, was) {
    if (!was || !same(was.tabs, n.tabs)) e._strip.replaceChildren(...n.tabs.map((t, i) => { const b = h("button", "", t.text); b.type = "button"; b.setAttribute("role", "tab"); b.hidden = t.gone; b.disabled = t.off; b.title = t.tip; b.onclick = () => act(e, "value", { v: i }); return b; }));
    [...e._strip.children].forEach((b, i) => { b.setAttribute("aria-selected", i === n.v); b.tabIndex = i === n.v ? 0 : -1; });
    if (was && was.v !== n.v && e._strip.children[n.v]) e._strip.scrollLeft = e._strip.children[n.v].offsetLeft - e._strip.offsetLeft - 40;
    e._strip.hidden = !n.tabs.length; kids(e._page, n.kids);
  },
  list(e, n, was) {
    if (!was || !same(was.items, n.items)) e.replaceChildren(...n.items.map((t, i) => { const b = h("button", "", t.text); b.type = "button"; b.setAttribute("role", "option"); b.hidden = t.gone; b.title = t.tip; b.onclick = ev => act(e, ev.detail === 2 ? "twice" : "value", { v: i, text: t.text }); return b; }));
    [...e.children].forEach((b, i) => b.setAttribute("aria-selected", i === n.v));
  },
  scroll: (e, n) => kids(e, n.kids),
  stack: (e, n) => kids(e, n.kids),
  split(e, n) { kids(e, n.kids); n.kids.forEach(k => { const c = e._kids.get(k.i); c.style.cssText = c._css + (k.g ? ";flex:1 1 0" : `;flex:0 0 ${k.size}px`); }); },
  tour(e, n) {
    kids(e, [n.body]); const at = byId.get(n.at) || null;
    if (ringed !== at) { ringed && ringed.classList.remove("ringed"); ringed = at; if (at) { at.classList.add("ringed"); at.scrollIntoView({ block: "nearest" }); } }
  },
  table(e, n, was) {
    if (was && same({ ...was, i: 0 }, { ...n, i: 0 })) return;
    e.classList.toggle("pick", !!n.press);
    const words = r => r.cells.map(c => c.t || ""), t = h("table"), head = h("thead"), body = h("tbody"), hr = h("tr");
    n.cols.forEach(c => {
      const th = h("th", "", c.look === "_TickDelegate" ? "" : c.text);
      if (c.look === "_TickDelegate" && n.all != null) {
        const all = h("input"); all.type = "checkbox"; all.checked = n.all === 2; all.indeterminate = n.all === 1; all.setAttribute("aria-label", "Select this page"); all.onclick = () => act(e, "all");
        const more = h("button", "pickmore", "▾"); more.type = "button"; more.setAttribute("aria-label", "Select more"); more.onclick = () => { act(e, "bulk"); lastSpot = more; };
        th.append(all, more);
      }
      hr.append(th);
    });
    head.append(hr); if (!n.headless) t.append(head);
    n.rows.forEach(r => {
      const tr = h("tr", r.r === n.cur || (n.sel || []).includes(r.r) ? "cur" : "");
      r.cells.forEach((c, i) => {
        const look = n.cols[i].look, td = h("td"), send = what => ev => { ev.stopPropagation(); act(e, what === "cell" && ev.detail === 2 ? "twice" : what, { r: r.r, c: n.idx[i], words: all, add: !!(ev.ctrlKey || ev.metaKey) }); }, all = row(n, r);
        if (c.tip) td.title = c.tip; if (c.ta) td.style.textAlign = c.ta;
        if (c.fg) td.style.color = c.fg; if (c.bg) td.style.background = c.bg;
        if (c.node) td.append(draw(c.node));
        else if (c.edit) {
          const b = h("input"); b.type = "text"; b.value = c.t || ""; b.dataset.at = r.r + "," + n.idx[i]; b.setAttribute("aria-label", (n.cols[i].text || "Value") + ", line " + (r.r + 1));
          b.onchange = () => act(e, "write", { r: r.r, c: n.idx[i], v: b.value, old: c.t || "" }); b.onkeydown = ev => ev.key === "Enter" && b.blur(); td.append(b); td.classList.add("typed");
        }
        else if (c.on != null) { const b = h("input"); b.type = "checkbox"; b.checked = c.on; b.setAttribute("aria-label", "Select " + (words(r)[1] || "row")); b.onclick = send("tick"); td.append(b); td.onclick = ev => ev.target === td && b.click(); }
        else if (c.act) { const b = h("button", "", c.t); b.type = "button"; b.onclick = send("cell"); td.append(b); }
        else if (c.tone) { if (c.t) { const p = h("i", "tone" + (c.tone.length ? "" : " quiet"), c.t); p.style.fontStyle = "normal"; if (c.tone.length) { p.style.color = c.tone[0]; p.style.background = c.tone[1]; } td.append(p); } }
        else {
          if (look === "_LeadDelegate") { td.className = "pic"; td.append(h("i", "", (c.t || "?").split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase())); }
          td.append(h(look === "_LeadDelegate" ? "b" : "span", "", c.t || "")); if (look !== "_LeadDelegate" && !c.t2) td.lastChild.style.color = "inherit";
          if (c.t2) td.append(h("span", "", c.t2));
          if (n.press) td.onclick = send("cell");
          if (look === "_LeadDelegate") { td.tabIndex = 0; td.setAttribute("role", "button"); td.onkeydown = ev => { if (ev.key === "Enter") td.onclick(ev); }; }
        }
        tr.append(td);
      });
      body.append(tr);
    });
    t.append(body); const top = e.scrollTop, on = e.contains(document.activeElement) && document.activeElement.dataset.at ? document.activeElement : null, half = on && { at: on.dataset.at, v: on.value, was: on.defaultValue, s: on.selectionStart };
    if (on) on.onchange = null; e.replaceChildren(t); e.scrollTop = top;
    const again = half && e.querySelector(`[data-at="${half.at}"]`); if (again) { again.focus({ preventScroll: true }); if (half.v !== half.was) again.value = half.v; again.setSelectionRange(half.s, half.s); }
  },
};
// the words of a whole row go back with a click: if the list moved meanwhile, the wrong person is never opened
const row = (n, r) => { const out = []; n.idx.forEach((c, i) => out[c] = r.cells[i].t || ""); return Array.from(out, x => x || ""); };

// ── dialogs, menus and popups ────────────────────────────────────────────
function overlays(list) {
  const holder = $("#over"), before = holder._all || new Map(), now = new Map();
  for (const o of list) {
    let e = before.get(o.i);
    if (o.menu) { e = e || h("div", "menu"); if (!same(e._o, o)) { e.replaceChildren(...lines(o.menu)); e.setAttribute("role", "menu"); } }
    else if (o.pop) { e = e || h("div", "popup"); const b = draw(o.body, e._body); if (b !== e._body) { e.replaceChildren(b); e._body = b; } }
    else {
      if (!e) { e = h("dialog"); e.oncancel = ev => { ev.preventDefault(); if (ev.target === e) act(e, "shut"); }; e._fill = h("div", "fill"); }
      const b = draw(o.body, e._body);
      if (b !== e._body) { e._fill.replaceChildren(b); e._body = b; }
      e.replaceChildren(...(o.title ? [h("h2", "", o.title)] : []), e._fill);
      e.style.width = `min(${Math.max(320, o.w)}px, calc(100vw - 24px))`;
    }
    e._o = o; e._n = o; now.set(o.i, e);
    if (!e.isConnected) {
      const host = [...document.querySelectorAll("dialog[open]")].pop();
      if (e.tagName === "DIALOG") { holder.append(e); e.showModal(); }
      else { (host || holder).append(e); near(e, byId.get(o.at) || lastSpot); const f = e.querySelector("button:not(:disabled)"); f && f.focus({ preventScroll: true }); }
    }
  }
  for (const [i, e] of before) if (!now.has(i)) { if (e.tagName === "DIALOG") e.close(); e.remove(); }
  holder._all = now;
}
function near(e, spot) {
  const r = spot && spot.isConnected ? spot.getBoundingClientRect() : { left: 80, right: 200, top: 80, bottom: 80 }, w = e.offsetWidth, tall = e.offsetHeight;
  e.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + "px";
  e.style.top = Math.max(8, r.bottom + 4 + tall > innerHeight ? Math.max(8, r.top - tall - 4) : r.bottom + 4) + "px";
}
function lines(items, sub) {
  return items.flatMap(a => {
    if (a.sep) return [h("hr")];
    const b = h("button", (sub ? "sub " : "") + (a.on ? "on" : ""), a.text); b.type = "button"; b.setAttribute("role", "menuitem"); b.disabled = a.off || !!a.sub; if (a.tip) b.title = a.tip;
    b.onclick = () => act({ i: a.i }, "menu");
    return [b, ...(a.sub ? lines(a.sub, true) : [])];
  });
}
document.addEventListener("pointerdown", e => {
  for (const o of ($("#over")._all || new Map()).values()) if (o.tagName !== "DIALOG" && !o.contains(e.target)) act(o, "shut");
});
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  const o = [...($("#over")._all || new Map()).values()].pop();
  if (o && o.tagName !== "DIALOG") { e.preventDefault(); act(o, "shut"); lastSpot && lastSpot.focus && lastSpot.focus(); }
});

// ── the page itself ──────────────────────────────────────────────────────
const open = (where, args = {}) => { const [tab, record] = String(where || "").split("/"); return ask("open", { tab, record: decodeURIComponent(record || ""), ...args, small: innerWidth <= 1000, w: innerWidth }); };
let sized = 0; window.addEventListener("resize", () => { clearTimeout(sized); sized = setTimeout(() => ask("size", { w: innerWidth }), 400); });
$("#bar").hidden = !EMBEDDED;
$("#back").onclick = () => window.parent.postMessage({ wa: "back" }, location.origin);
window.addEventListener("popstate", () => open(location.hash.slice(1) || (BASE === "/leads" ? "people" : "pipeline")));
window.addEventListener("message", e => { if (e.origin === location.origin && e.data && e.data.wa === "go") { open(e.data.tab, e.data.args || {}); } });
document.addEventListener("visibilitychange", () => { if (!document.hidden) { quiet = 0; next(); } });
window.addEventListener("beforeunload", flush);
open(location.hash.slice(1));
