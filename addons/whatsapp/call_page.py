"""The page that carries a WhatsApp call's sound (docs/WHATSAPP_COMPETITOR_GAP.md G2).

Prism opens it in the person's own browser, on a tiny address that only this computer can reach (call_host.py). A browser already knows how to ask for the
microphone and how to speak WebRTC, so the sound goes straight between this computer and WhatsApp; Prism's window only carries the two session descriptions
that let them find each other. Stdlib only: the page is a string.

The page never trusts what it is told to show: names are written with textContent, never as markup.
"""
from __future__ import annotations

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WhatsApp call · Prism</title>
<style>
 body{margin:0;font-family:system-ui,Segoe UI,sans-serif;background:#0f1a14;color:#f2f5f3;display:flex;min-height:100vh;align-items:center;justify-content:center}
 main{width:min(26rem,92vw);text-align:center;padding:2rem 1.5rem}
 h1{font-size:1.5rem;margin:.25rem 0}
 .sub{color:#9bb3a6;margin:0 0 1.5rem}
 #state{font-size:1.1rem;min-height:1.6rem;margin:1rem 0}
 #state.bad{color:#ff9d9d}
 #timer{font-size:2rem;font-variant-numeric:tabular-nums;min-height:2.4rem}
 button{font:inherit;border:0;border-radius:999px;padding:.8rem 1.4rem;margin:.3rem;cursor:pointer;background:#2b3d33;color:#fff}
 button.end{background:#d93636}
 button:disabled{opacity:.45;cursor:default}
</style></head>
<body><main>
 <p class="sub">WhatsApp call</p>
 <h1 id="who">…</h1>
 <p id="state">Getting ready…</p>
 <p id="timer"></p>
 <p><button id="mute" disabled>Mute</button><button id="end" class="end" disabled>End call</button></p>
 <audio id="audio" autoplay></audio>
</main>
<script>
"use strict";
const Q = new URLSearchParams(location.search);
const TOKEN = Q.get("t") || "", DIR = Q.get("dir") || "in", CONV = Q.get("conv") || "";
let callId = Q.get("call") || "", pc = null, local = null, gotAnswer = false, over = false, since = null, tick = null, ringTimer = null;
const $ = id => document.getElementById(id);

function say(text, bad) { const s = $("state"); s.textContent = text; s.className = bad ? "bad" : ""; }

async function api(path, body) {
  const url = "/api/" + path + "?t=" + encodeURIComponent(TOKEN) + (callId ? "&call=" + encodeURIComponent(callId) : "");
  const r = await fetch(url, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  let j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(j.message || ("Something went wrong (" + r.status + ")"));
  return j;
}

function waitForIce(conn, ms) {          // WhatsApp needs every candidate inside the description, so wait for gathering to finish (or give up after ms)
  return new Promise(done => {
    if (conn.iceGatheringState === "complete") return done();
    const finish = () => { conn.removeEventListener("icegatheringstatechange", on); done(); };
    const on = () => { if (conn.iceGatheringState === "complete") finish(); };
    conn.addEventListener("icegatheringstatechange", on);
    setTimeout(finish, ms);
  });
}

async function openSound() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error("This browser cannot use the microphone here. Try Chrome, Edge or Firefox.");
  try { local = await navigator.mediaDevices.getUserMedia({audio: true}); }
  catch (e) {
    if (e && (e.name === "NotAllowedError" || e.name === "SecurityError")) throw new Error("The microphone is blocked. Click the lock next to the address, allow the microphone, then reload this page.");
    if (e && (e.name === "NotFoundError" || e.name === "OverconstrainedError")) throw new Error("No microphone was found on this computer. Plug in a headset and reload this page.");
    throw e;
  }
  pc = new RTCPeerConnection({iceServers: [{urls: "stun:stun.cloudflare.com:3478"}]});
  local.getTracks().forEach(t => pc.addTrack(t, local));
  pc.ontrack = e => { $("audio").srcObject = e.streams[0]; };
  pc.onconnectionstatechange = () => { if (pc.connectionState === "failed") finish("The sound could not connect. Check your network and try again.", true); };
}

function connected() {
  if (since) return;
  since = Date.now(); say("On the call");
  $("end").disabled = false; $("mute").disabled = false;
  tick = setInterval(() => { const s = Math.floor((Date.now() - since) / 1000); $("timer").textContent = String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); }, 500);
}

function finish(text, bad) {
  if (over) return; over = true;
  clearInterval(tick); clearInterval(ringTimer);
  if (local) local.getTracks().forEach(t => t.stop());
  if (pc) try { pc.close(); } catch (e) {}
  say(text, bad); $("end").disabled = true; $("mute").disabled = true;
}

async function watch() {                    // the call's state as the service knows it: the customer hanging up, or answering our ring
  ringTimer = setInterval(async () => {
    if (over) return;
    try {
      const c = (await api("poll")).call || {};
      if (DIR === "out" && c.answer_sdp && !gotAnswer && pc) { gotAnswer = true; await pc.setRemoteDescription({type: "answer", sdp: c.answer_sdp}); }
      if (c.status === "answered") connected();
      else if (["completed", "missed", "rejected", "failed", "cancelled"].includes(c.status))
        finish(c.status === "rejected" ? "They declined the call." : c.status === "cancelled" || c.status === "missed" ? "The call was not answered." : c.status === "failed" ? (c.error || "The call could not connect.") : "The call ended.", c.status === "failed");
    } catch (e) { /* a single missed look is fine */ }
  }, 1000);
}

async function inbound() {
  say("Opening the microphone…");
  const {sdp} = await api("offer");
  await openSound();
  await pc.setRemoteDescription({type: "offer", sdp});
  await pc.setLocalDescription(await pc.createAnswer());
  say("Connecting…");
  await waitForIce(pc, 4000);
  await api("answer", {sdp: pc.localDescription.sdp});
  connected(); watch();
}

async function outbound() {
  say("Opening the microphone…");
  await openSound();
  await pc.setLocalDescription(await pc.createOffer());
  await waitForIce(pc, 4000);
  say("Ringing…");
  callId = (await api("start", {conversation_id: CONV, sdp: pc.localDescription.sdp})).id;
  watch();
}

$("end").onclick = async () => { $("end").disabled = true; try { await api("hangup", {}); } catch (e) {} finish("The call ended."); };
$("mute").onclick = () => { const on = local.getAudioTracks().some(t => t.enabled); local.getAudioTracks().forEach(t => t.enabled = !on); $("mute").textContent = on ? "Unmute" : "Mute"; };
window.addEventListener("beforeunload", () => { if (!over && callId) navigator.sendBeacon("/api/hangup?t=" + encodeURIComponent(TOKEN) + "&call=" + encodeURIComponent(callId), "{}"); });

(async () => {
  try { const i = await api("info"); $("who").textContent = i.who || "Customer"; } catch (e) { $("who").textContent = "Customer"; }
  try { await (DIR === "out" ? outbound() : inbound()); }
  catch (e) { finish(e && e.message ? e.message : "The call could not be set up.", true); }
})();
</script></body></html>
"""
