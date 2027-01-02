// What people do in WhatsApp every day, for our Inbox: voice notes, the camera, forward, copy, pin, mark unread, find in a chat,
// start a chat, *bold* words and links that open. Loaded before inbox.js, which places these on the page.
"use strict";

// ── words as WhatsApp shows them: *bold* _italic_ ~struck~ ```code```, and links. Builds nodes, never HTML from a customer's text ──
const WA_MARK = /```([\s\S]+?)```|(https?:\/\/[^\s<>"]+)|(?<![\w*])\*(?=\S)([^*\n]*?\S)\*(?![\w*])|(?<!\w)_(?=\S)([^_\n]*?\S)_(?!\w)|(?<![\w~])~(?=\S)([^~\n]*?\S)~(?![\w~])/g;
function waText(text) {
  const out = []; let at = 0;
  for (const m of String(text || "").matchAll(WA_MARK)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    at = m.index + m[0].length;
    if (m[1]) out.push(h("code", null, m[1]));
    else if (m[2]) { const url = m[2].replace(/[.,!?;:)\]]+$/, ""); at -= m[2].length - url.length; out.push(h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, url)); }
    else out.push(h(m[3] ? "b" : m[4] ? "i" : "s", null, ...waText(m[3] || m[4] || m[5])));
  }
  if (at < String(text || "").length) out.push(text.slice(at));
  return out;
}

// right-click with a mouse, press and hold with a finger
function holdFor(node, fn) {
  let t = 0, held = false; const stop = () => clearTimeout(t);
  node.addEventListener("contextmenu", e => { if (e.target.closest("a, input, textarea")) return; e.preventDefault(); stop(); if (!held) { held = true; fn(node); setTimeout(() => held = false, 700); } });
  node.addEventListener("touchstart", () => { held = false; t = setTimeout(() => { held = true; fn(node); }, 550); }, { passive: true });
  for (const e of ["touchmove", "touchcancel"]) node.addEventListener(e, stop, { passive: true });
  node.addEventListener("touchend", e => { stop(); if (held) { e.preventDefault(); setTimeout(() => held = false, 50); } });
}

// ── pinned chats, kept in this browser like the read marks ──
const pins = { all: () => kept("pins") || [], has: id => pins.all().includes(id), flip: id => keep("pins", pins.has(id) ? pins.all().filter(x => x !== id) : [...pins.all(), id]) };

// ── a phone's photo is often bigger than WhatsApp's 5 MB: make it smaller here, as WhatsApp itself does ──
async function fitPicture(f) {
  if (!/^image\//.test(f.type) || f.type === "image/gif" || (/jpeg|png/.test(f.type) && f.size < 4.5e6)) return f;
  try {
    const pic = await createImageBitmap(f), k = Math.min(1, 2000 / Math.max(pic.width, pic.height)), c = h("canvas", { width: Math.round(pic.width * k), height: Math.round(pic.height * k) });
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(pic, 0, 0, c.width, c.height);
    const b = await new Promise(ok => c.toBlob(ok, "image/jpeg", .86));
    return b ? new File([b], (f.name || "photo").replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : f;
  } catch (e) { return f; }                  // WhatsApp's own answer says what is wrong with it
}
function chooseFile(accept, take, camera) {
  const i = h("input", { type: "file", accept, hidden: true }); if (camera) i.setAttribute("capture", "environment");
  i.onchange = () => { if (i.files[0]) take(i.files[0]); i.remove(); }; i.addEventListener("cancel", () => i.remove());
  document.body.append(i); i.click();
}

// ── a voice note: records, turns it into the kind WhatsApp plays (on our side), and gives it to `send`. The bar covers the message box meanwhile ──
let VOICE = null;
const dropVoice = () => { if (VOICE) VOICE.cancel(); };
async function recordVoice(box, send) {
  if (VOICE) return;
  if (!(navigator.mediaDevices && window.MediaRecorder)) return toast("This browser can't record. Attach a sound file instead.", true);
  let stream; const mine = VOICE = { cancel: () => { VOICE = null; if (stream) stream.getTracks().forEach(t => t.stop()); } };
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { VOICE = null; return toast("Prism can't hear you. Allow the microphone for this site in your browser, then try again.", true); }
  if (VOICE !== mine) return stream.getTracks().forEach(t => t.stop());               // the chat was changed while the browser asked
  const rec = new MediaRecorder(stream), parts = [], from = Date.now(), time = h("span", { class: "grow", role: "timer" }, "0:00");
  const over = () => { clearInterval(tick); if (rec.state !== "inactive") rec.stop(); stream.getTracks().forEach(t => t.stop()); bar.remove(); box.hidden = false; if (VOICE === mine) VOICE = null; };
  const done = async () => {
    if (rec.state === "inactive") return;
    const whole = new Promise(ok => rec.onstop = ok); rec.stop(); await whole; const secs = (Date.now() - from) / 1000; over();
    if (secs < 1) return toast("That was too short. Press the microphone, speak, then Send.");
    const blob = new Blob(parts, { type: rec.mimeType });
    try { const r = await api("local/voice", { mime: blob.type, data: await fileB64(blob), _timeout: 90 }), up = await api("media/upload", { filename: "Voice note.ogg", mime: "audio/ogg", data: r.data, _timeout: 120 }); send(up.asset || up); }
    catch (e) { toast("The voice note was not sent: " + e.message, true); }
  };
  const bar = h("div", { class: "composer voicebar" }, btn("Cancel", over, "ghost"), h("span", { class: "recdot", "aria-hidden": "true" }), time, btn("Send", done, "primary plain"));
  const tick = setInterval(() => { const s = Math.floor((Date.now() - from) / 1000); time.textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); if (s >= 300) done(); }, 250);
  mine.cancel = over; rec.ondataavailable = e => { if (e.data.size) parts.push(e.data); };
  box.hidden = true; box.after(bar); rec.start(1000); bar.querySelector("button.primary").focus();
}

// ── pick a chat or a person: to start a chat, or to forward something. -> {chat} or {contact} or null ──
function pickPerson(title, { openOnly = false } = {}) {
  let done; const answer = new Promise(ok => done = ok), rows = h("div", { class: "found" }), q = h("input", { type: "search", class: "search", placeholder: openOnly ? "Search your open chats" : "A name or a number", "aria-label": "Search" });
  const d = h("dialog", { "aria-label": title }, h("div", { class: "head" }, title), h("div", { class: "body" }, q, rows), h("div", { class: "foot" }, btn("Cancel", () => end(null))));
  const end = v => { d.close(); d.remove(); done(v); };
  const line = (name, sub, v) => h("button", { type: "button", onclick: () => end(v) }, avatar(name, 34), h("span", { class: "grow", style: "min-width:0" }, h("b", { class: "ell" }, name), h("small", { class: "ell mute" }, sub)));
  let turn = 0, wait = 0;
  const draw = async () => {
    const mine = ++turn, w = q.value.trim(), chats = await api("inbox/threads", { window: "live", limit: 50, ...(w ? { search: w } : {}) }).then(r => r.conversations || []).catch(() => []);
    const people = openOnly ? [] : await api("contacts/list", { filter: { all: [] }, search: w, limit: 30, offset: 0 }).then(r => r.contacts || []).catch(() => []);
    if (mine !== turn) return;
    const live = chats.filter(c => !openOnly || (c.window_open !== false && !c.opt_out)), has = new Set(live.map(c => String(c.contact_id))), digits = w.replace(/\D/g, "");
    const out = [...live.map(c => line(c.contact_name || phone(c.contact_phone) || "Unknown", phone(c.contact_phone), { chat: c })),
      ...people.filter(c => !has.has(String(c.id)) && !c.opt_out && !c.blocked).map(c => line(c.name || phone(c.phone), phone(c.phone) + " · starts with a template", { contact: c }))];
    if (!openOnly && digits.length >= 10 && !people.some(c => String(c.phone).replace(/\D/g, "").endsWith(digits.slice(-10)))) out.push(line("New number +" + digits, "Add this person, then write to them", { number: digits }));
    rows.replaceChildren(...(out.length ? out : [h("p", { class: "mute" }, openOnly ? "No open chat matches. WhatsApp only lets you send freely within 24 hours of their last message." : "Nobody matches. Type the full number with its country code to write to someone new.")]));
  };
  q.oninput = () => { clearTimeout(wait); wait = setTimeout(draw, 250); };
  d.addEventListener("cancel", e => { e.preventDefault(); end(null); });
  document.body.append(d); d.showModal(); draw(); q.focus();
  return answer;
}
async function forwardMessage(m, words) {
  const to = await pickPerson("Forward to", { openOnly: true }); if (!to) return;
  const who = to.chat.contact_name || phone(to.chat.contact_phone), ref = "web-" + Date.now() + Math.random().toString(36).slice(2, 6);
  if (!await confirmIt("Forward this?", `It goes to ${who} on WhatsApp now.`, "Forward")) return;
  try { m.media && m.media.id ? await api("messages/send_media", { conversation_id: to.chat.id, asset_id: m.media.id, caption: words, client_ref: ref }) : await api("messages/send_text", { conversation_id: to.chat.id, text: words, client_ref: ref }); toast("Forwarded to " + who + "."); }
  catch (e) { toast("Not forwarded: " + e.message, true); }
}

// ── find words in the open chat ──
function findInChat(card) {
  const old = card.querySelector(".chatfind"); if (old) return old.querySelector("input").focus();
  const q = h("input", { type: "search", class: "search", placeholder: "Find in this chat", "aria-label": "Find in this chat" }), n = h("span", { class: "small mute", role: "status" }); let hits = [], at = 0;
  const show = () => { card.querySelectorAll(".bub.hit").forEach(x => x.classList.remove("hit")); n.textContent = !q.value.trim() ? "" : hits.length ? `${at + 1} of ${hits.length}` : "Not found"; if (hits[at]) { hits[at].classList.add("hit"); hits[at].scrollIntoView({ block: "center" }); } };
  const look = () => { const w = q.value.trim().toLowerCase(); hits = w ? [...card.querySelectorAll(".bub")].filter(b => b.innerText.toLowerCase().includes(w)) : []; at = Math.max(0, hits.length - 1); show(); };
  const step = d => { if (hits.length && !hits[0].isConnected) look(); if (hits.length) { at = (at + d + hits.length) % hits.length; show(); } };
  const shut = () => { q.value = ""; look(); bar.remove(); };
  const named = (b, name) => { b.title = name; b.setAttribute("aria-label", name); return b; };
  q.oninput = look; q.onkeydown = e => { if (e.key === "Enter") step(e.shiftKey ? 1 : -1); if (e.key === "Escape") { e.stopPropagation(); shut(); } };
  const bar = h("div", { class: "chatfind" }, q, n, named(btn("↑", () => step(-1), "ghost icon"), "Earlier"), named(btn("↓", () => step(1), "ghost icon"), "Later"), named(btn("✕", shut, "ghost icon"), "Close"));
  card.querySelector("#tbar").after(bar); q.focus();
}

// ── on a phone's home screen, like any other app ──
let INSTALL = null;
window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); INSTALL = e; });
function installCard() {
  if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) return null;
  const how = /iPhone|iPad/.test(navigator.userAgent) ? "Open this page in Safari, press Share, then Add to Home Screen." : "In Chrome, open the ⋮ menu and press Add to Home screen or Install.";
  return card("Put it on your phone", h("p", { class: "mute small" }, "It gets its own icon and opens full screen, like WhatsApp. " + how), btn("Install", async () => { if (!INSTALL) return toast(how); INSTALL.prompt(); INSTALL = null; }, "small"));
}

/* A phone slides the whole page up for its keyboard, and the customer's name goes with it. Fit the chat to what is left of the screen.
   Inside Prism Today only the page around this one is told about the keyboard, so that page is fitted and this one fills it. */
if (window.visualViewport) {
  const outer = EMBEDDED ? parent : window, vv = outer.visualViewport, page = outer.document, body = document.body;
  const fit = () => {
    const box = document.getElementById("tmsgs"), was = body.classList.contains("typing");
    const now = !!document.querySelector(".inbox3.showing") && !!document.activeElement?.closest(".composer") && vv.scale < 1.05 && page.documentElement.clientHeight - vv.height > 120;
    const low = box && box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    if (EMBEDDED) { body.style.setProperty("--vh", "100vh"); body.style.setProperty("--vt", "0px"); }
    page.body.style.setProperty("--vh", vv.height + "px"); page.body.style.setProperty("--vt", vv.offsetTop + "px");
    body.classList.toggle("typing", now); page.body.classList.toggle("typing", now);
    if (now !== was && low) box.scrollTop = box.scrollHeight;          // the last message stays in view
  };
  vv.addEventListener("resize", fit); vv.addEventListener("scroll", fit); body.addEventListener("focusout", () => setTimeout(fit, 50));
}
