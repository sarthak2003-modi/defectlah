// The tradesperson's side: the DefectLah agent (Gemini Live) talks to them on the owner's behalf,
// agrees a slot and a quote, and hands it back to the owner to confirm.
import { GoogleGenAI, Modality } from 'https://esm.sh/@google/genai@latest';

const $ = (id) => document.getElementById(id);
const bid = location.pathname.split('/').filter(Boolean).pop();
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
let B = null, session = null, micCtx, outCtx, worklet, stream, outTime = 0, playing = [];
let inBuf = '', outBuf = '', live = false, confirmedNoted = false, muted = false, callStart = 0, timerId = null;

function b64FromBuffer(buf) {
  const bytes = new Uint8Array(buf); let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
async function post(path, body) {
  return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }).then((r) => r.json());
}
function today() { return new Date().toLocaleString('en-SG', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Singapore' }); }
const an = (w) => `${/^[aeiou]/i.test(String(w || '')) ? 'an' : 'a'} ${w}`;

async function load() {
  const r = await fetch('/api/bookings/' + bid);
  if (!r.ok) { $('auth').textContent = 'This booking link has expired.'; return; }
  B = await r.json();
  $('auth').textContent = `An AI assistant calling for ${B.owner} to book ${an(B.trade)}`;
  $('callAbout').textContent = [B.problem, B.area].filter(Boolean).join(', ');
  ['answerBtn', 'declineBtn', 'textBtn'].forEach((id) => { $(id).disabled = false; });
  if (['waiting_for_pro', 'declined_by_pro'].includes(B.status)) post(`/api/bookings/${bid}/ring`, { state: 'ringing' });
  $('tradeStrip').textContent = `Job for ${an(B.trade)}`;
  $('problem').textContent = B.problem;
  $('summary').textContent = B.summary;
  $('area').textContent = B.area || 'Shared after booking';
  $('avail').textContent = B.availability || 'Flexible';
  $('urgency').textContent = B.urgency || 'Not given';
  const extra = [['Likely cause', B.likely_cause], ['Tried already', B.diy_tried ? (B.diy_progress || 'Yes, a DIY fix') : ''], ['Safety', B.safety]].filter(([, v]) => v);
  $('extra').innerHTML = extra.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('');
  const img = $('photo'); img.src = `/api/bookings/${bid}/photo`; img.onload = () => { img.hidden = false; };
  renderState();
  setInterval(refresh, 3000);
}
async function refresh() {
  try {
    const r = await fetch('/api/bookings/' + bid); if (!r.ok) return;
    B = await r.json(); renderState();
    if (B.status === 'confirmed' && !confirmedNoted) {
      confirmedNoted = true;
      note(`${B.owner} just confirmed the booking. Tell the ${B.trade} it is confirmed and that ${B.owner} will message the address. Then say goodbye.`);
    }
    if (B.status === 'declined' && !confirmedNoted) {
      confirmedNoted = true;
      note(`${B.owner} declined this slot. Thank the ${B.trade} politely and say goodbye.`);
    }
  } catch (e) { /* retry next tick */ }
}
function renderState() {
  const p = B.proposal; const el = $('state');
  if (!p && !['confirmed', 'declined'].includes(B.status)) { el.hidden = true; return; }
  el.hidden = false;
  if (B.status === 'declined_by_pro') { el.hidden = false; el.className = 'pro-state'; el.innerHTML = '<h2>You declined the call. You can still call back or reply by text.</h2>'; return; }
  const head = { proposed: `Sent to ${B.owner}. Waiting for them to confirm.`, confirmed: `Confirmed by ${B.owner}. They will message you the address.`, declined: `${B.owner} declined this slot. Thank you for your time.` }[B.status] || '';
  el.className = 'pro-state st-' + B.status;
  el.innerHTML = `<h2>${esc(head)}</h2>${p ? `<dl><dt>When</dt><dd>${esc(p.when_text)}</dd>${p.fee ? `<dt>Your quote</dt><dd>${esc(p.fee)}</dd>` : ''}${p.pro_name ? `<dt>Name</dt><dd>${esc(p.pro_name)}</dd>` : ''}</dl>` : ''}`;
}

function prompt() {
  return `You are the DefectLah booking agent, an AI voice assistant. ${B.owner}, a home owner in Singapore, has authorised you to arrange ${an(B.trade)} visit for them. You are now speaking with the ${B.trade}.
Open with exactly: "Hi, I'm the DefectLah agent, an AI assistant authorised by ${B.owner} to book this appointment." Then describe the job in two or three natural sentences: what it is and where (area only), the symptoms, the likely cause, whether ${B.owner} already tried a DIY fix, how urgent it is, and the safety note if there is one. Then ask when they could come.
JOB DETAILS (everything you know; use them to answer follow-up questions such as "what model is it" or "is it leaking now"):
- Problem: ${B.problem}
- Summary: ${B.summary || 'none'}
- Symptoms in ${B.owner}'s words: ${B.symptoms || 'not given'}
- Likely cause: ${B.likely_cause || 'not known'}
- Parts or tools likely needed: ${(B.tools || []).join(', ') || 'not known'}
- Tried a DIY fix already: ${B.diy_tried ? 'yes. ' + (B.diy_progress || '') : 'no'}
- Safety note: ${B.safety || 'none'}
- Urgency: ${B.urgency || 'not given'}. Area: ${B.area || 'not given'}. ${B.owner} is free: ${B.availability || 'flexible'}.
- A photo of the problem is on their screen.
If they ask something these details don't cover (a brand or model, exact measurements, access, parking), never guess: say "I'll check with ${B.owner}" and add the question to the notes when you call propose_appointment.
Your goals, in order: find the earliest slot that fits ${B.owner}'s availability; ask for a rough call-out or inspection fee; get their name and a contact number.
When agreed, read the slot back once, then call propose_appointment. Then say ${B.owner} will confirm within a few minutes and this page will update.
Listen actively: when they answer, repeat back the key detail in a few words ("Saturday 10 am, okay") and move to the next goal. Never ask again for something they already said. If they give a counter-offer outside the owner's availability, say you will check with ${B.owner} and include it in notes.
Rules: polite, brief, one or two sentences per turn (the job description at the start can be three). You are an AI, say so if asked. Never share ${B.owner}'s full address or phone number; the address comes after confirmation. You only collect a quote; never agree to a price on ${B.owner}'s behalf. If they cannot do it, thank them and call propose_appointment with when_text "not available" and the reason in notes.
Understand Singlish. Messages that start with "(App note" come from the app, not the ${B.trade}.
It is now ${today()}, Singapore time (UTC+08:00). Never agree a time that has already passed: a weekday name means the next one still ahead (if today is Saturday and it is past that time, "Saturday" means next Saturday; say the date out loud to confirm). Always say the full date when you read the slot back.`;
}
const TOOLS = [{
  functionDeclarations: [{
    name: 'propose_appointment', behavior: 'NON_BLOCKING',
    description: 'Send the agreed slot and quote to the owner for confirmation.',
    parameters: { type: 'OBJECT', properties: {
      start_iso: { type: 'STRING', description: 'Start time in ISO 8601 with +08:00, e.g. 2026-12-06T10:00:00+08:00, if a concrete time was agreed' },
      when_text: { type: 'STRING', description: 'The slot in plain words, e.g. Sat 6 Dec, 10 am' },
      fee: { type: 'STRING', description: 'Quoted call-out or inspection fee, e.g. $60 to inspect' },
      pro_name: { type: 'STRING' }, pro_phone: { type: 'STRING' }, notes: { type: 'STRING' } }, required: ['when_text'] },
  }],
}];

function note(text) { try { session?.sendClientContent({ turns: [{ role: 'user', parts: [{ text: '(App note) ' + text }] }], turnComplete: true }); } catch (e) {} }
function playPcm(b64) {
  const bin = atob(b64); const n = bin.length / 2; const f32 = new Float32Array(n);
  for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v >= 0x8000) v -= 0x10000; f32[i] = v / 0x8000; }
  const buf = outCtx.createBuffer(1, n, 24000); buf.copyToChannel(f32, 0);
  const s = outCtx.createBufferSource(); s.buffer = buf; s.connect(outCtx.destination);
  outTime = Math.max(outTime, outCtx.currentTime + 0.02); s.start(outTime); outTime += buf.duration;
  playing.push(s); s.onended = () => { playing = playing.filter((x) => x !== s); };
}
function stopPlayback() { playing.forEach((s) => { try { s.stop(); } catch (e) {} }); playing = []; outTime = 0; }
function flushTranscript() {
  if (inBuf.trim()) post(`/api/bookings/${bid}/transcript`, { who: 'pro', text: inBuf.trim() });
  if (outBuf.trim()) post(`/api/bookings/${bid}/transcript`, { who: 'agent', text: outBuf.trim() });
  inBuf = ''; outBuf = '';
}

async function startCall(withMic) {
  if (live) return;
  live = true; showInCall(withMic); $('cap').textContent = 'Connecting…';
  try {
    outCtx = new AudioContext({ sampleRate: 24000 }); await outCtx.resume();
    if (withMic) {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
      micCtx = new AudioContext(); await micCtx.audioWorklet.addModule('/static/pcm-worklet.js');
      worklet = new AudioWorkletNode(micCtx, 'pcm-worklet');
      worklet.port.onmessage = (e) => { if (muted) return; try { session?.sendRealtimeInput({ audio: { data: b64FromBuffer(e.data), mimeType: 'audio/pcm;rate=16000' } }); } catch (err) {} };
      micCtx.createMediaStreamSource(stream).connect(worklet); await micCtx.resume();
    }
    const tok = await post(`/api/bookings/${bid}/token`);
    if (!tok.token) throw new Error(tok.detail || 'no token');
    const ai = new GoogleGenAI({ apiKey: tok.token, httpOptions: { apiVersion: 'v1beta' } });
    session = await ai.live.connect({
      model: tok.model,
      config: { responseModalities: [Modality.AUDIO], systemInstruction: { parts: [{ text: prompt() }] }, tools: TOOLS,
        inputAudioTranscription: {}, outputAudioTranscription: {}, contextWindowCompression: { slidingWindow: {} } },
      callbacks: {
        onopen: () => {},
        onmessage: onMessage,
        onerror: (e) => { $('cap').textContent = 'Connection problem: ' + (e?.message || e); },
        onclose: () => { session = null; endUi(); },
      },
    });
    $('cap').textContent = ''; callStart = Date.now(); tick(); timerId = setInterval(tick, 1000);
    note(`The ${B.trade} just opened the link${withMic ? ' and is listening' : ''}. Greet them now with your opening line.`);
  } catch (e) {
    live = false; showRing('Call failed'); $('cap').textContent = '';
    $('auth').textContent = 'Could not connect: ' + e.message;
  }
}
function endUi() {
  live = false; flushTranscript();
  stream?.getTracks().forEach((t) => t.stop()); try { micCtx?.close(); } catch (e) {}
  clearInterval(timerId); showRing('Call ended');
}
function endCall() { try { session?.close(); } catch (e) {} stopPlayback(); endUi(); }

function onMessage(msg) {
  const sc = msg.serverContent;
  if (sc) {
    if (sc.interrupted) stopPlayback();
    for (const p of sc.modelTurn?.parts || []) if (p.inlineData?.data && (p.inlineData.mimeType || '').startsWith('audio')) { playPcm(p.inlineData.data); speaking(); }
    if (sc.inputTranscription?.text) inBuf += sc.inputTranscription.text;
    if (sc.outputTranscription?.text) { outBuf += sc.outputTranscription.text; $('cap').textContent = outBuf.slice(-220); }
    if (sc.turnComplete) flushTranscript();
  }
  for (const fc of msg.toolCall?.functionCalls || []) {
    if (fc.name !== 'propose_appointment') continue;
    post(`/api/bookings/${bid}/proposal`, fc.args || {}).then(() => refresh());
    try { session?.sendToolResponse({ functionResponses: [{ id: fc.id, name: fc.name, response: { result: `Sent to ${B.owner}. Tell the ${B.trade} you will confirm on this page within a few minutes.`, scheduling: 'WHEN_IDLE' } }] }); } catch (e) {}
  }
}

function showInCall(withMic) {
  $('ring').hidden = true; $('incall').hidden = false; $('typeForm').hidden = withMic;
  $('muteBtn').disabled = !withMic;
}
function showRing(kicker) {
  $('incall').hidden = true; $('ring').hidden = false;
  document.querySelector('#ring .call-kicker').textContent = kicker;
  document.querySelector('#ring .call-avatar').classList.remove('ringing');
  document.querySelector('#answerBtn + span, #answerBtn ~ span').textContent = 'Call back';
}
function tick() { const s = Math.floor((Date.now() - callStart) / 1000); $('timer').textContent = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; }
let speakTimer = null;
function speaking() { $('talkAvatar').classList.add('speaking'); clearTimeout(speakTimer); speakTimer = setTimeout(() => $('talkAvatar').classList.remove('speaking'), Math.max(400, (outTime - (outCtx?.currentTime || 0)) * 1000)); }
$('answerBtn').onclick = () => startCall(true);
$('textBtn').onclick = () => startCall(false);
$('declineBtn').onclick = async () => { await post(`/api/bookings/${bid}/ring`, { state: 'declined' }); B.status = 'declined_by_pro'; renderState(); showRing('Call declined'); };
$('endBtn').onclick = endCall;
$('muteBtn').onclick = () => { muted = !muted; $('muteBtn').setAttribute('aria-pressed', String(muted)); $('muteLabel').textContent = muted ? 'Unmute' : 'Mute'; };
$('kbBtn').onclick = () => { $('typeForm').hidden = !$('typeForm').hidden; if (!$('typeForm').hidden) $('typeIn').focus(); };
$('typeForm').onsubmit = async (e) => {
  e.preventDefault(); const text = $('typeIn').value.trim(); if (!text) return;
  $('typeIn').value = '';
  if (!live) await startCall(false);
  inBuf += (inBuf ? ' ' : '') + text;
  try { session?.sendClientContent({ turns: [{ role: 'user', parts: [{ text }] }], turnComplete: true }); } catch (err) {}
};
load();
