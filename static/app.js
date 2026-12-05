// DefectLah browser app: Gemini Live (voice + camera) in the browser, with the
// Decisions API gate, Gemini 4 Hydrogen triage and a Managed Agent report via our server.
import { GoogleGenAI, Modality } from 'https://esm.sh/@google/genai@latest';

const $ = (id) => document.getElementById(id);
const video = $('video');
const S = {
  running: false, stopping: false, session: null, model: 'gemini-3.8-live',
  room: '', nextId: 1, defects: [], suggestions: [], ring: [], logging: 0,
  lastLogAt: 0, lastMissAt: 0, scanBusy: false, sampleMode: false, reconnects: 0,
  stats: { framesChecked: 0, framesToHydrogen: 0, gateMs: [], hydrogenMs: [], rowFilledMs: [] },
  events: [], job: null,
};
const canvas = document.createElement('canvas');
let micCtx, outCtx, worklet, outTime = 0, playing = [];

// ---------- helpers ----------
function b64FromBuffer(buf) {
  const bytes = new Uint8Array(buf); let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
function pct(p) { return p == null ? 'n/a' : p.toFixed(2); }
function now() { return performance.now(); }
function nowVideoTime() { return S.sampleMode ? Number(video.currentTime.toFixed(2)) : null; }
function setStatus(text, cls) { const el = $('status'); el.textContent = text; el.className = 'status ' + cls; }
function trace(msg) {
  const d = document.createElement('div');
  d.textContent = new Date().toLocaleTimeString() + '  ' + msg;
  $('trace').prepend(d);
}
function caption(text) { $('caption').textContent = text; }
async function api(path, body) {
  const headers = { 'Content-Type': 'application/json' };
  const pc = $('passcode').value; if (pc) headers['x-demo-passcode'] = pc;
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.error || ('HTTP ' + r.status));
  return data;
}
function known() {
  return S.defects.filter((d) => d.status === 'logged').map((d) => ({ id: d.id, description: d.description || d.note || '', room: d.room || '' }));
}

// ---------- camera frames ----------
function captureFrame() {
  if (!video.videoWidth) return null;
  const w = 768, h = Math.round((video.videoHeight / video.videoWidth) * w);
  canvas.width = w; canvas.height = h;
  canvas.getContext('2d').drawImage(video, 0, 0, w, h);
  return canvas.toDataURL('image/jpeg', 0.72).split(',')[1];
}
function frameLoop() {
  if (!S.running) return;
  const b64 = captureFrame();
  if (b64) {
    S.ring.push({ b64, t: now(), vt: nowVideoTime() });
    if (S.ring.length > 5) S.ring.shift();
    try { S.session?.sendRealtimeInput({ video: { data: b64, mimeType: 'image/jpeg' } }); } catch (e) { /* reconnecting */ }
  }
  setTimeout(frameLoop, 1000);
}

// ---------- audio in (16 kHz PCM) and out (24 kHz PCM) ----------
async function setupAudio(sourceNodeFactory) {
  micCtx = new AudioContext();
  await micCtx.audioWorklet.addModule('/static/pcm-worklet.js');
  worklet = new AudioWorkletNode(micCtx, 'pcm-worklet');
  worklet.port.onmessage = (e) => {
    try { S.session?.sendRealtimeInput({ audio: { data: b64FromBuffer(e.data), mimeType: 'audio/pcm;rate=16000' } }); } catch (err) { /* reconnecting */ }
  };
  const src = sourceNodeFactory(micCtx);
  src.connect(worklet);
  outCtx = new AudioContext({ sampleRate: 24000 });
}
function playPcm(b64) {
  const bin = atob(b64); const n = bin.length / 2;
  const f32 = new Float32Array(n);
  for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v >= 0x8000) v -= 0x10000; f32[i] = v / 0x8000; }
  const buf = outCtx.createBuffer(1, n, 24000); buf.copyToChannel(f32, 0);
  const s = outCtx.createBufferSource(); s.buffer = buf; s.connect(outCtx.destination);
  outTime = Math.max(outTime, outCtx.currentTime + 0.02); s.start(outTime); outTime += buf.duration;
  playing.push(s); s.onended = () => { playing = playing.filter((x) => x !== s); };
}
function stopPlayback() { playing.forEach((s) => { try { s.stop(); } catch (e) {} }); playing = []; outTime = 0; }

// ---------- Gemini Live session ----------
function systemPrompt() {
  const summary = known().map((d) => `#${d.id} ${d.description} (${d.room})`).join('; ') || 'none yet';
  return `You are DefectLah, a friendly inspection assistant helping a new HDB BTO flat owner in Singapore log defects while they walk around holding an iPad camera.
- Keep every reply to one short sentence. The user's hands are busy.
- When the user points at something and says "this", "log this", "got crack here", or describes a defect, call log_defect right away with the room (if known) and their words as note. Before the result arrives say at most "Checking."
- When a log_defect result arrives, say its "say" field naturally, or follow its "instruction" field.
- When the user names a room ("now kitchen", "this one master bedroom"), call set_room.
- If the user says "log it anyway" after you said something is not a defect, call log_defect with force true.
- When the user says they are done or "send it", call finish_inspection.
- Messages that start with "(App note" come from the app, not the user. Follow them.
- Understand Singlish and code-switching. Reply in the language the user speaks; default to English.
Current room: ${S.room || 'not set'}. Defects logged so far: ${summary}.`;
}
const TOOLS = [{
  functionDeclarations: [
    { name: 'log_defect', behavior: 'NON_BLOCKING',
      description: 'Log the building defect the camera is pointing at right now. Call whenever the user says "this", "log this" or describes a defect.',
      parameters: { type: 'OBJECT', properties: {
        room: { type: 'STRING', description: 'Room name if known, e.g. kitchen, master bedroom, common toilet' },
        note: { type: 'STRING', description: 'What the user said about it, in English' },
        force: { type: 'BOOLEAN', description: 'True only if the user insists on logging something the app said is not a defect' },
        suggestion_id: { type: 'INTEGER', description: 'If the user agreed to log a defect the app suggested, its id' } } } },
    { name: 'set_room', behavior: 'NON_BLOCKING', description: 'Set the current room when the user names it.',
      parameters: { type: 'OBJECT', properties: { room: { type: 'STRING' } }, required: ['room'] } },
    { name: 'finish_inspection', behavior: 'NON_BLOCKING', description: 'The user is done; build the report.' },
  ],
}];

async function connect() {
  setStatus(S.reconnects ? 'Reconnecting…' : 'Connecting…', 'warn');
  const tok = await api('/api/token', {});
  S.model = tok.model;
  const ai = new GoogleGenAI({ apiKey: tok.token, httpOptions: { apiVersion: 'v1beta' } });
  const t0 = now();
  S.session = await ai.live.connect({
    model: tok.model,
    config: {
      responseModalities: [Modality.AUDIO],
      systemInstruction: { parts: [{ text: systemPrompt() }] },
      tools: TOOLS,
      contextWindowCompression: { slidingWindow: {} },
      inputAudioTranscription: {},
      outputAudioTranscription: {},
    },
    callbacks: {
      onopen: () => { setStatus('Live: listening', 'on'); trace(`Live connected (${tok.model}) in ${Math.round(now() - t0)} ms`); },
      onmessage: onMessage,
      onerror: (e) => trace('Live error: ' + (e?.message || e)),
      onclose: (e) => {
        trace('Live closed' + (e?.reason ? ': ' + e.reason : ''));
        S.session = null;
        if (S.running && !S.stopping) { S.reconnects++; setStatus('Reconnecting…', 'warn'); setTimeout(() => connect().catch((err) => trace('Reconnect failed: ' + err.message)), 400); }
        else setStatus('Not connected', 'off');
      },
    },
  });
}

let outText = '';
function onMessage(msg) {
  const sc = msg.serverContent;
  if (sc) {
    if (sc.interrupted) stopPlayback();
    for (const p of sc.modelTurn?.parts || []) if (p.inlineData?.data && (p.inlineData.mimeType || '').startsWith('audio')) playPcm(p.inlineData.data);
    if (sc.outputTranscription?.text) { outText += sc.outputTranscription.text; caption(outText.slice(-140)); }
    if (sc.inputTranscription?.text) S.lastHeard = sc.inputTranscription.text;
    if (sc.turnComplete) outText = '';
  }
  if (msg.toolCall?.functionCalls) for (const fc of msg.toolCall.functionCalls) handleTool(fc);
  if (msg.goAway) trace('Live session ending soon (' + (msg.goAway.timeLeft || '?') + '); will reconnect');
}
function respond(fc, response, scheduling = 'WHEN_IDLE') {
  try { S.session?.sendToolResponse({ functionResponses: [{ id: fc.id, name: fc.name, response: { ...response, scheduling } }] }); }
  catch (e) { trace('Tool response failed: ' + e.message); }
}
function appNote(text) {
  try { S.session?.sendClientContent({ turns: [{ role: 'user', parts: [{ text: '(App note, not the user) ' + text }] }], turnComplete: true }); } catch (e) {}
}
async function handleTool(fc) {
  const args = fc.args || {};
  trace(`Live called ${fc.name}(${JSON.stringify(args)})`);
  if (fc.name === 'set_room') { setRoom(args.room); respond(fc, { result: 'ok', room: S.room }, 'SILENT'); return; }
  if (fc.name === 'finish_inspection') { respond(fc, { result: 'Building the report now in the background.' }); startReport(); return; }
  if (fc.name === 'log_defect') { const res = await logDefect(args, 'voice'); respond(fc, res); }
}
function setRoom(room) { if (!room) return; S.room = room; $('roomTag').textContent = room.charAt(0).toUpperCase() + room.slice(1); }

// ---------- the cascade for one logged defect ----------
async function logDefect(args, source) {
  if (args.suggestion_id) return promoteSuggestion(Number(args.suggestion_id));
  const t0 = now(); S.logging++; S.lastLogAt = Date.now();
  const id = S.nextId++;
  const fresh = captureFrame();
  const frames = [...S.ring.slice(-2).map((f) => f.b64), fresh].filter(Boolean);
  const d = { id, status: 'checking', photo: fresh, room: args.room || S.room, note: args.note || '', sightings: 1, source, vt: nowVideoTime(), t: Date.now() };
  if (args.room) setRoom(args.room);
  S.defects.push(d); render();
  const ev = { type: 'log', id, source, vt: d.vt, note: d.note, force: !!args.force };
  S.events.push(ev);
  try {
    let gate = null;
    try {
      gate = await api('/api/check', { image: fresh, known: known() });
      S.stats.gateMs.push(gate.ms); S.stats.framesChecked++;
      ev.gate = gate;
      trace(`#${id} Decision 1: defect ${pct(gate.defect)}, usable ${pct(gate.usable)}${gate.which ? ', match ' + gate.which + ' ' + pct(gate.whichProb) : ''} (${gate.ms} ms)`);
    } catch (e) { trace(`#${id} gate skipped: ${e.message}`); }

    if (gate?.usable != null && gate.usable < 0.35) {
      reject(d, `Photo too blurry (usable ${pct(gate.usable)})`);
      ev.outcome = 'retake';
      return { result: 'photo_unclear', instruction: 'Tell the user the photo is too blurry or too far; ask them to hold steady, move closer and say "this" again.' };
    }
    if (gate?.defect != null && gate.defect < 0.2 && !args.force) {
      reject(d, `Not a defect (p ${pct(gate.defect)})`);
      ev.outcome = 'not_defect';
      return { result: 'not_a_defect', probability: gate.defect, instruction: 'Tell the user briefly that this does not look like a defect (for example a mark or shadow), and that they can say "log it anyway".' };
    }
    if (gate?.which && gate.which !== 'new' && (gate.whichProb ?? 0) > 0.7) {
      const dup = Number(gate.which.slice(1));
      return mergeInto(d, dup, ev, 'Decision 1');
    }

    S.stats.framesToHydrogen++;
    const tr = await api('/api/triage', { frames, note: d.note, room: d.room, known: known() });
    S.stats.hydrogenMs.push(tr.ms); ev.triage = tr;
    trace(`#${id} Gemini 4 Hydrogen: "${tr.description}" [${tr.trade}, ${tr.severity}] (${tr.ms} ms)`);
    if (tr.duplicate_of && S.defects.some((x) => x.id === tr.duplicate_of && x.status === 'logged')) return mergeInto(d, tr.duplicate_of, ev, 'Hydrogen');
    if (tr.is_defect === false && !args.force) {
      reject(d, 'Not a defect: ' + (tr.description || ''));
      ev.outcome = 'not_defect';
      return { result: 'not_a_defect', instruction: 'Tell the user briefly that this does not look like a defect, and that they can say "log it anyway".' };
    }
    Object.assign(d, {
      status: 'logged', photo: frames[tr.frame] || fresh, box_2d: tr.box_2d, defect_type: tr.defect_type, element: tr.element,
      room: tr.room || d.room, trade: tr.trade, severity: tr.severity, description: tr.description,
      gate: gate?.defect, gateMs: gate?.ms, hMs: tr.ms, ms: Math.round(now() - t0),
    });
    flash();
    if (!S.room && d.room) setRoom(d.room);
    S.stats.rowFilledMs.push(d.ms); ev.outcome = 'logged';
    trace(`#${id} row filled in ${d.ms} ms total`);
    render();
    return { result: 'logged', id, description: d.description, room: d.room, trade: d.trade, severity: d.severity, say: tr.say || `Logged number ${id}: ${d.description}.` };
  } catch (e) {
    Object.assign(d, { status: 'logged', description: d.note || 'Defect (details pending)', trade: 'other' });
    ev.outcome = 'logged_no_details'; trace(`#${id} triage failed: ${e.message}`); render();
    return { result: 'logged', id, say: `Logged number ${id}.` };
  } finally { S.logging--; }
}
function reject(d, why) { d.status = 'rejected'; d.why = why; render(); trace(`#${d.id} ${why}`); setTimeout(() => { S.defects = S.defects.filter((x) => x !== d); render(); }, 5000); }
function mergeInto(d, dupId, ev, by) {
  const target = S.defects.find((x) => x.id === dupId);
  if (target) target.sightings = (target.sightings || 1) + 1;
  S.defects = S.defects.filter((x) => x !== d); S.nextId = Math.max(S.nextId - 1, d.id);
  ev.outcome = 'duplicate'; ev.duplicate_of = dupId;
  trace(`#${d.id} merged into #${dupId} (${by})`); render();
  return { result: 'duplicate', duplicate_of: dupId, say: `That's number ${dupId} again.` };
}

// ---------- catches what you missed ----------
async function scanLoop() {
  if (!S.running) return;
  setTimeout(scanLoop, 2000);
  if (!$('scanToggle').checked || S.scanBusy || S.logging || !S.ring.length) return;
  if (Date.now() - S.lastLogAt < 8000 || Date.now() - S.lastMissAt < 20000) return;
  S.scanBusy = true;
  const f = S.ring[S.ring.length - 1];
  try {
    const g = await api('/api/check', { image: f.b64, known: known() });
    S.stats.framesChecked++; S.stats.gateMs.push(g.ms); render();
    const isNew = !g.which || g.which === 'new' || (g.whichProb ?? 0) < 0.5;
    if (g.defect > 0.85 && (g.usable ?? 1) > 0.5 && isNew) {
      S.stats.framesToHydrogen++;
      const tr = await api('/api/triage', { frames: [f.b64], note: '(no comment from the user; background scan)', room: S.room, known: known() });
      S.stats.hydrogenMs.push(tr.ms);
      if (tr.is_defect && !tr.duplicate_of) {
        const sid = S.suggestions.length + 1;
        const s = { sid, status: 'suggested', source: 'scan', photo: f.b64, box_2d: tr.box_2d, description: tr.description, room: tr.room || S.room, trade: tr.trade, severity: tr.severity, defect_type: tr.defect_type, element: tr.element, gate: g.defect, gateMs: g.ms, hMs: tr.ms, vt: f.vt };
        S.suggestions.push(s); S.lastMissAt = Date.now();
        S.events.push({ type: 'suggestion', sid, vt: f.vt, gate: g, triage: tr });
        trace(`Scan: possible miss "${tr.description}" (defect ${pct(g.defect)}, ${g.ms} ms + ${tr.ms} ms)`);
        render();
        appNote(`The background scan spotted a possible defect the user did not mention: ${tr.description} (${s.room}). At the next natural pause, tell the user in one short sentence and ask if they want it logged. If yes, call log_defect with suggestion_id ${sid}.`);
      }
    }
  } catch (e) { /* scan is best effort */ } finally { S.scanBusy = false; }
}
function promoteSuggestion(sid) {
  const s = S.suggestions.find((x) => x.sid === sid);
  if (!s) return { result: 'error', instruction: 'Say you could not find that suggestion.' };
  const id = S.nextId++;
  S.defects.push({ id, status: 'logged', photo: s.photo, box_2d: s.box_2d, description: s.description, room: s.room, trade: s.trade, severity: s.severity, defect_type: s.defect_type, element: s.element, gate: s.gate, gateMs: s.gateMs, hMs: s.hMs, sightings: 1, source: 'scan', vt: s.vt });
  flash();
  S.suggestions = S.suggestions.filter((x) => x !== s);
  S.events.push({ type: 'promote', sid, id });
  render();
  return { result: 'logged', id, say: `Added number ${id}: ${s.description}.` };
}

// ---------- rendering ----------
function boxStyle(b) {
  if (!Array.isArray(b) || b.length !== 4) return '';
  const [y0, x0, y1, x1] = b.map(Number);
  return `left:${x0 / 10}%;top:${y0 / 10}%;width:${(x1 - x0) / 10}%;height:${(y1 - y0) / 10}%`;
}
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const seen = new Set();
function cardHtml(d, isSuggestion) {
  const key = (isSuggestion ? 's' : 'd') + (isSuggestion ? d.sid : d.id) + d.status;
  const isNew = !seen.has(key); seen.add(key);
  const label = isSuggestion ? `Check ${d.sid}` : `#${d.id}`;
  const what = d.status === 'checking' ? 'Checking' : d.status === 'rejected' ? d.why : (d.description || d.note || 'Defect');
  const where = [d.element, d.room].filter(Boolean).join(', ');
  const chips = [
    d.trade ? `<span class="chip">${esc(d.trade)}</span>` : '',
    d.severity ? `<span class="chip sev-${esc(d.severity)}">${esc(d.severity)}</span>` : '',
    d.sightings > 1 ? `<span class="chip">seen ${d.sightings} times</span>` : '',
    d.source === 'scan' ? '<span class="chip">found by the scan</span>' : '',
  ].join('');
  const path = d.status === 'logged' || isSuggestion ? `<div class="path">
      <span>${isSuggestion || d.source === 'scan' ? 'Scan' : d.source === 'button' ? 'You tapped' : '<b>Live</b> heard you'}</span>
      ${d.gate != null ? `<span><b>Decision 1</b> ${pct(d.gate)}${d.gateMs ? `, ${d.gateMs} ms` : ''}</span>` : ''}
      ${d.hMs ? `<span><b>Gemini 4</b> ${(d.hMs / 1000).toFixed(1)} s</span>` : ''}
      ${d.ms ? `<span>row in ${(d.ms / 1000).toFixed(1)} s</span>` : ''}</div>` : '';
  const add = isSuggestion ? `<button data-sid="${d.sid}" class="btn small ghost add addSug">Add to my list</button>` : '';
  return `<article class="defect ${d.status || ''} ${isSuggestion ? 'suggestion' : ''} ${isNew && (d.status === 'logged' || isSuggestion) ? 'new' : ''}">
    <div class="photo">${d.photo ? `<img alt="" src="data:image/jpeg;base64,${d.photo}">` : ''}${d.box_2d ? `<div class="box" style="${boxStyle(d.box_2d)}"></div>` : ''}<div class="strip">${label}</div></div>
    <div class="body"><div class="what">${esc(what)}</div>${where ? `<div class="where">${esc(where)}</div>` : ''}${chips ? `<div class="chips">${chips}</div>` : ''}${path}${add}</div>
  </article>`;
}
function median(a) { return a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null; }
function render() {
  const logged = S.defects.filter((d) => d.status === 'logged');
  $('count').textContent = logged.length;
  $('list').innerHTML = [...S.defects].reverse().map((d) => cardHtml(d, false)).join('');
  $('emptyHint').hidden = S.defects.length > 0;
  $('checkList').innerHTML = S.suggestions.map((s) => cardHtml(s, true)).join('') || '<div class="empty">Nothing yet. Leave the scan on and keep walking.</div>';
  document.querySelectorAll('.addSug').forEach((b) => b.onclick = () => promoteSuggestion(Number(b.dataset.sid)));
  $('reportBtn').disabled = $('printBtn').disabled = $('csvBtn').disabled = logged.length === 0;
  $('statChecked').textContent = S.stats.framesChecked;
  $('statHydrogen').textContent = S.stats.framesToHydrogen;
  $('statGate').textContent = median(S.stats.gateMs) ?? '–';
}
function flash() { const f = $('flash'); f.classList.remove('go'); void f.offsetWidth; f.classList.add('go'); }

// ---------- start / stop ----------
async function start(mode) {
  if (S.running) return;
  S.running = true; S.stopping = false;
  try {
    if (mode === 'sample') {
      S.sampleMode = true;
      await setupAudio((ctx) => { const src = ctx.createMediaElementSource(video); src.connect(ctx.destination); return src; });
      video.muted = false; await video.play();
    } else {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } },
      });
      video.srcObject = stream; await video.play();
      await setupAudio((ctx) => ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks())));
    }
    await outCtx.resume(); await micCtx.resume();
    await connect();
    document.querySelector('.app').classList.add('live');
    frameLoop(); scanLoop();
    $('startBtn').disabled = true; $('logBtn').disabled = false; $('stopBtn').disabled = false;
  } catch (e) {
    S.running = false; setStatus('Error', 'warn'); trace('Start failed: ' + e.message); alert('Could not start: ' + e.message);
  }
}
function stop() {
  S.stopping = true; S.running = false;
  try { S.session?.close(); } catch (e) {}
  video.srcObject?.getTracks().forEach((t) => t.stop());
  try { micCtx?.close(); } catch (e) {}
  stopPlayback(); setStatus('Stopped', 'off');
  $('startBtn').disabled = false; $('logBtn').disabled = true; $('stopBtn').disabled = true;
}

// ---------- report: Managed Agent + instant printable fallback ----------
async function startReport() {
  const logged = S.defects.filter((d) => d.status === 'logged');
  if (!logged.length) return;
  $('agentBox').hidden = false; $('agentStatus').textContent = 'starting'; $('agentText').textContent = ''; $('agentLinks').innerHTML = '';
  const t0 = now();
  try {
    const r = await api('/api/report', { defects: logged.map(({ id, room, element, defect_type, trade, severity, description, box_2d, sightings, note, photo }) => ({ id, room, element, defect_type, trade, severity, description, box_2d, sightings, note, photo })) });
    S.job = r.job; trace(`Managed Agent started (${r.interaction}); it builds and checks the report in its sandbox`);
    pollReport(t0);
  } catch (e) { $('agentStatus').textContent = 'could not start: ' + e.message; trace('Agent start failed: ' + e.message); }
}
async function pollReport(t0) {
  if (!S.job) return;
  try {
    const r = await api('/api/report/' + S.job);
    const secs = Math.round((now() - t0) / 1000);
    $('agentStatus').textContent = `${r.status || 'running'} · ${secs}s${r.tokens ? ' · ' + r.tokens + ' tokens' : ''}`;
    if (r.text) $('agentText').textContent = r.text;
    if (r.files?.length) $('agentLinks').innerHTML = r.files.filter((f) => f !== 'quality.json').map((f) => `<a target="_blank" href="/api/jobs/${S.job}/files/${f}">${f}</a>`).join('');
    const retake = r.manifest?.needs_retake || [];
    if (retake.length && !S.retakeNoted) {
      S.retakeNoted = true;
      trace(`Agent check BLOCKED ${retake.map((x) => '#' + x.id + ' (' + x.reason + ')').join(', ')}`);
      $('agentText').insertAdjacentHTML('afterend', `<div class="blocked">Blocked by the check: ${retake.map((x) => '#' + x.id + ', ' + esc(x.reason)).join('; ')}</div>`);
      appNote(`The report agent blocked ${retake.map((x) => 'number ' + x.id + ' because ' + x.reason).join(' and ')}. Ask the user to point the camera at it again and say "this".`);
    }
    if (r.files?.includes('report.pdf') && r.status !== 'in_progress') { trace(`Report ready in ${secs}s`); return; }
    if (['failed', 'incomplete', 'cancelled'].includes(r.status)) { trace('Agent ' + r.status + (r.text ? ': ' + r.text : '')); return; }
  } catch (e) { trace('Poll: ' + e.message); }
  setTimeout(() => pollReport(t0), 5000);
}
function burnBox(d) {
  return new Promise((res) => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
      const g = c.getContext('2d'); g.drawImage(img, 0, 0);
      if (Array.isArray(d.box_2d)) { const [y0, x0, y1, x1] = d.box_2d.map(Number); g.strokeStyle = '#e53935'; g.lineWidth = 4; g.strokeRect(x0 / 1000 * c.width, y0 / 1000 * c.height, (x1 - x0) / 1000 * c.width, (y1 - y0) / 1000 * c.height); }
      res(c.toDataURL('image/jpeg', 0.85));
    };
    img.onerror = () => res(''); img.src = 'data:image/jpeg;base64,' + d.photo;
  });
}
async function printable() {
  const logged = S.defects.filter((d) => d.status === 'logged');
  const rooms = [...new Set(logged.map((d) => d.room || 'Unspecified'))];
  let html = `<html><head><title>Defect list</title><style>body{font-family:sans-serif;margin:24px}h1{font-size:22px}h2{font-size:17px;margin-top:22px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px;font-size:13px;vertical-align:top}img{width:220px}</style></head><body>
    <h1>Defect list</h1><p>${logged.length} defects, generated ${new Date().toLocaleString()}. Organised by the fields a defect feedback form asks for. Prepared with DefectLah (not affiliated with HDB).</p>`;
  for (const room of rooms) {
    html += `<h2>${room}</h2><table><tr><th>#</th><th>Photo</th><th>Element</th><th>Defect</th><th>Trade</th><th>Severity</th></tr>`;
    for (const d of logged.filter((x) => (x.room || 'Unspecified') === room)) {
      html += `<tr><td>${d.id}</td><td><img src="${await burnBox(d)}"></td><td>${d.element || ''}</td><td>${d.description || d.note || ''}</td><td>${d.trade || ''}</td><td>${d.severity || ''}</td></tr>`;
    }
    html += '</table>';
  }
  const w = window.open('', '_blank'); w.document.write(html + '</body></html>'); w.document.close();
}
function csv() {
  const rows = [['id', 'room', 'element', 'defect_type', 'description', 'trade', 'severity', 'sightings']];
  for (const d of S.defects.filter((x) => x.status === 'logged')) rows.push([d.id, d.room, d.element, d.defect_type, d.description, d.trade, d.severity, d.sightings]);
  download('defects.csv', rows.map((r) => r.map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(',')).join('\n'), 'text/csv');
}
function download(name, text, type) { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); }
function exportLog() {
  const med = (a) => (a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null);
  const out = {
    exported: new Date().toISOString(), sampleMode: S.sampleMode,
    stats: { ...S.stats, medianGateMs: med(S.stats.gateMs), medianHydrogenMs: med(S.stats.hydrogenMs), medianRowFilledMs: med(S.stats.rowFilledMs) },
    defects: S.defects.filter((d) => d.status === 'logged').map(({ photo, ...rest }) => rest),
    suggestions: S.suggestions.map(({ photo, ...rest }) => rest), events: S.events,
  };
  download('defectlah-eval-log.json', JSON.stringify(out, null, 2), 'application/json');
}

// ---------- wire up ----------
$('startBtn').onclick = () => start('camera');
$('stopBtn').onclick = stop;
$('logBtn').onclick = async () => { const res = await logDefect({ room: S.room, note: '' }, 'button'); appNote(`The user tapped "Log this". Result: ${JSON.stringify(res)}. Say it in one short sentence.`); };
$('reportBtn').onclick = startReport;
$('printBtn').onclick = printable;
$('csvBtn').onclick = csv;
$('logExportBtn').onclick = exportLog;
$('videoFile').onchange = (e) => {
  const f = e.target.files[0]; if (!f) return;
  video.srcObject = null; video.src = URL.createObjectURL(f); video.loop = false;
  start('sample');
};
api('/api/config').then((c) => { if (c.needsPasscode) $('passcode').hidden = false; }).catch(() => {});
render();
