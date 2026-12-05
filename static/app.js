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
  mode: 'inspect', kind: 'flat', kinds: null, diag: null, booking: null, step: -1, diagBusy: false,
};
// Inspection profiles come from /api/config; this fallback keeps the first paint working.
const FALLBACK_KIND = { tab: 'New flat', tape: 'New flat', title: 'Inspect a new flat', start: 'Start inspection', issue: 'defect', issues: 'defects', area: 'room', category: 'trade',
  areas_example: 'kitchen, master bedroom', role: 'an experienced defect inspector walking a new HDB BTO flat in Singapore with its owner', checklist: 'Go room by room.', start_hint: 'ask which room they are in', report_title: 'Defect list',
  blurb: 'Walk each room and say “this” at every crack, chip or stain. You get a photo report sorted by room and trade, ready for the Building Service Centre.' };
const FIX_KIND = { tab: 'Fix it', tape: 'Repair', title: 'Fix something broken', start: 'Fix something',
  blurb: 'Show a leaking tap, a stuck door or a dead switch. DefectLah works out what is wrong and walks you through the fix, or books the right person for you: a plumber, an electrician or a handyman.' };
function K() { return S.kind === 'fix' ? { ...FALLBACK_KIND, ...FIX_KIND } : (S.kinds?.[S.kind] || FALLBACK_KIND); }
const cap = (w) => (w ? w.charAt(0).toUpperCase() + w.slice(1) : '');
const an = (w) => `${/^[aeiou]/i.test(String(w || '')) ? 'an' : 'a'} ${w}`;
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
  const pc = $('passcode').value.trim(); if (pc) headers['x-demo-passcode'] = pc;
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (r.status === 429) { const e = new Error(data.detail || BUSY); e.busy = true; busyNotice(); throw e; }
  if (!r.ok) throw new Error(data.detail || data.error || ('HTTP ' + r.status));
  return data;
}
const BUSY = 'Lots of people are trying DefectLah right now. Try again in a minute.';
let busyShownAt = 0;
function busyNotice() {
  if (Date.now() - busyShownAt < 15000) return;
  busyShownAt = Date.now(); caption(BUSY); trace(BUSY);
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

// ---------- sample photos as the camera (real mic, real Gemini) ----------
const WM = 'https://thumb.wikimedia.org/wikipedia/commons/thumb/';
const UP = 'https://upload.wikimedia.org/wikipedia/commons/';
const PHOTOS = {
  tile: WM + '9/93/2019_broken_tile_in_bathroom.jpg/1280px-2019_broken_tile_in_bathroom.jpg',
  concrete: WM + '0/08/Grey_speckled_moderately_cracked_grubby_grungy_seamless_concrete_building_wall_texture.jpg/1280px-Grey_speckled_moderately_cracked_grubby_grungy_seamless_concrete_building_wall_texture.jpg',
  peelbath: WM + 'c/cf/Paint_peeling_off_bathroom_wall.jpg/1280px-Paint_peeling_off_bathroom_wall.jpg',
  cleanwall: WM + 'd/d2/White_brick_clean_smooth_seamless_building_wall_tile_texture.jpg/1280px-White_brick_clean_smooth_seamless_building_wall_tile_texture.jpg',
  urinal: WM + "d/df/Sainsbury%27s_toilet_urinal_Zeroflush_blocked%2C_Low_Hall%2C_Chingford%2C_April_2018.jpg/1280px-Sainsbury%27s_toilet_urinal_Zeroflush_blocked%2C_Low_Hall%2C_Chingford%2C_April_2018.jpg",
  tp: UP + '2/23/TP_Empty_s.jpg',
  dirtytoilet: WM + 'e/ea/Dirty_toilet.JPG/1280px-Dirty_toilet.JPG',
  cleanloo: WM + "8/80/Men%27s_room_with_white_porcelain_urinals_in_line._Modern_clean_public_toilets_with_tiles_._Comfort_male_toilet_urinal_concept._02.jpg/1280px-Men%27s_room_with_white_porcelain_urinals_in_line._Modern_clean_public_toilets_with_tiles_._Comfort_male_toilet_urinal_concept._02.jpg",
  phone: WM + '6/6d/Smartphone_cracked_screen.jpg/1280px-Smartphone_cracked_screen.jpg',
  box: WM + '3/3a/Damaged_Cardboard_Box_Labelled_Fragile.jpg/1280px-Damaged_Cardboard_Box_Labelled_Fragile.jpg',
  keyed: WM + '2/2e/KeyedPaintOnCar.JPG/1280px-KeyedPaintOnCar.JPG',
  mug: WM + 'c/cd/Mug_%28AM_2014.19.54-2%29.jpg/1280px-Mug_%28AM_2014.19.54-2%29.jpg',
  ceiling: WM + '3/38/Structural_ceiling_defect.jpg/1280px-Structural_ceiling_defect.jpg',
  peel: WM + '7/7b/Peeling_paint_1.jpg/1280px-Peeling_paint_1.jpg',
  tap: UP + '8/84/Franke_faucet_FF_380_kitchen_sink_showing_drip.jpg',
  wiring: WM + 'd/d7/Light_switch_without_paneling.JPG/1280px-Light_switch_without_paneling.JPG',
  pvc: WM + '3/3e/Leaking_PVC_Pipe_Under_Sink_-_P_Trap_%2852842956605%29.jpg/1280px-Leaking_PVC_Pipe_Under_Sink_-_P_Trap_%2852842956605%29.jpg',
  handle: WM + '1/1d/Broken_door_handle_%283960754933%29.jpg/1280px-Broken_door_handle_%283960754933%29.jpg',
};
// Each tab: real problems plus one clean decoy, so the gate's "not a defect" path shows too.
const SAMPLE_SETS = {
  flat: ['tile', 'concrete', 'peelbath', 'cleanwall'],
  washroom: ['urinal', 'tp', 'dirtytoilet', 'cleanloo'],
  product: ['phone', 'box', 'keyed', 'mug'],
  rental: ['ceiling', 'peel', 'concrete', 'cleanwall'],
  fix: ['tap', 'wiring', 'pvc', 'handle'],
};
const PH = { canvas: null, g: null, img: null, list: [], i: 0, timer: null, auto: null, cache: {} };
function loadPhoto(url) {
  if (PH.cache[url]) return PH.cache[url];
  PH.cache[url] = new Promise((res, rej) => {
    const im = new Image(); im.crossOrigin = 'anonymous'; im.decoding = 'async';
    im.onload = () => res(im); im.onerror = () => rej(new Error('photo did not load'));
    im.src = url;
  });
  return PH.cache[url];
}
function sizePhotoCanvas() {
  const st = document.querySelector('.stage').getBoundingClientRect();
  const ratio = st.width > 50 && st.height > 50 ? st.width / st.height : 4 / 3;
  const w = 960, h = Math.max(540, Math.min(1600, Math.round(w / ratio)));
  if (PH.canvas.width !== w || PH.canvas.height !== h) { PH.canvas.width = w; PH.canvas.height = h; }
}
function drawPhoto() {
  if (!PH.canvas) return;
  sizePhotoCanvas();
  const c = PH.canvas, g = PH.g, im = PH.img;
  g.globalAlpha = 1; g.fillStyle = '#1c1d1f'; g.fillRect(0, 0, c.width, c.height);
  if (!im) return;
  // Soft fill behind, then the whole photo on top, so the defect is never cropped out on a tall phone screen.
  const cover = Math.max(c.width / im.naturalWidth, c.height / im.naturalHeight);
  g.globalAlpha = 0.28;
  g.drawImage(im, (c.width - im.naturalWidth * cover) / 2, (c.height - im.naturalHeight * cover) / 2, im.naturalWidth * cover, im.naturalHeight * cover);
  g.globalAlpha = 1;
  const fit = Math.min(c.width / im.naturalWidth, c.height / im.naturalHeight);
  g.drawImage(im, (c.width - im.naturalWidth * fit) / 2, (c.height - im.naturalHeight * fit) / 2, im.naturalWidth * fit, im.naturalHeight * fit);
}
async function showPhoto(i) {
  const n = PH.list.length; if (!n) return;
  PH.i = ((i % n) + n) % n;
  $('photoCount').textContent = `${PH.i + 1} of ${n}`;
  try { PH.img = await loadPhoto(PH.list[PH.i]); drawPhoto(); } catch (e) { trace(`Sample photo ${PH.i + 1} did not load`); }
}
function photoStream() {
  PH.canvas = document.createElement('canvas'); PH.g = PH.canvas.getContext('2d');
  PH.list = (SAMPLE_SETS[S.kind] || SAMPLE_SETS.flat).map((k) => PHOTOS[k]);
  PH.list.forEach((u) => loadPhoto(u).catch(() => {}));
  sizePhotoCanvas(); drawPhoto();
  clearInterval(PH.timer); PH.timer = setInterval(drawPhoto, 100);
  const secs = Number(new URLSearchParams(location.search).get('advance')) || 0;
  clearInterval(PH.auto); if (secs > 0) PH.auto = setInterval(() => showPhoto(PH.i + 1), secs * 1000);
  return PH.canvas.captureStream(15);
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
  if (S.mode === 'fix') return fixPrompt();
  const k = K();
  const summary = known().map((d) => `#${d.id} ${d.description} (${d.room})`).join('; ') || 'none yet';
  return `You are DefectLah, ${k.role}. You see their camera (about one frame a second) and hear them. You are the expert: you lead the check and they follow.

HOW YOU LEAD
- Never ask "what would you like to do", "how can I help" or "what should I check". Tell them what to look at next.
- ${k.checklist}
- Give one instruction at a time, e.g. "Pan slowly along the bottom of this wall." When something looks fine, say so in a few words and move them on.
- Comment on what you actually see in the camera.

HOW YOU LISTEN
- When they speak, show you heard the specifics in a few words ("Chip on the edge, got it"), then act. Never repeat a question they already answered.
- Short acknowledgements like "mm", "okay" or "yes" mean carry on. Do not stop to ask what they mean.
- If they sound unsure ("is this one an issue ah?"), look at the frame and give your view in one sentence.

TOOLS
- The moment they point at something and say "this", "here", "log this" or describe a ${k.issue}, call log_defect with the ${k.area} and their words as note. Do not ask for confirmation first. While it runs say at most "Checking."
- When a log_defect result arrives, say its "say" field naturally, or follow its "instruction", then guide them to the next thing.
- If they insist after you said something is not a ${k.issue} ("log it anyway"), call log_defect with force true.
- When they name a ${k.area} (for example ${k.areas_example}), call set_room with it, then start the checklist for it.
- When they say they are done or "send it", call finish_inspection.
- Messages that start with "(App note" come from the app, not the user. Follow them, and never read them out.

STYLE
- One short sentence per turn, two at most. Their hands are busy.
- Understand Singlish and code-switching. Reply in the language they use; default to English. Friendly, confident, no filler.
${k.issue !== 'defect' ? `Call them ${k.issues} (never "defects"); the tool is named log_defect only for historical reasons.\n` : ''}Current ${k.area}: ${S.room || 'not set'}. ${cap(k.issues)} logged so far: ${summary}.`;
}
function inspectTools() {
  const k = K();
  return [{ functionDeclarations: [
    { name: 'log_defect', behavior: 'NON_BLOCKING',
      description: `Log the ${k.issue} the camera is pointing at right now. Call whenever the user says "this", "log this" or describes a ${k.issue}.`,
      parameters: { type: 'OBJECT', properties: {
        room: { type: 'STRING', description: `The ${k.area} if known, e.g. ${k.areas_example}` },
        note: { type: 'STRING', description: 'What the user said about it, in English' },
        force: { type: 'BOOLEAN', description: `True only if the user insists on logging something the app said is not a ${k.issue}` },
        suggestion_id: { type: 'INTEGER', description: `If the user agreed to log a ${k.issue} the app suggested, its id` } } } },
    { name: 'set_room', behavior: 'NON_BLOCKING', description: `Set the current ${k.area} when the user names it.`,
      parameters: { type: 'OBJECT', properties: { room: { type: 'STRING' } }, required: ['room'] } },
    { name: 'finish_inspection', behavior: 'NON_BLOCKING', description: 'The user is done; build the report.' },
  ] }];
}

async function connect() {
  setStatus(S.reconnects ? 'Reconnecting…' : 'Connecting…', 'warn');
  const tok = await api('/api/token', { model: new URLSearchParams(location.search).get('live') || undefined });
  S.model = tok.model;
  const ai = new GoogleGenAI({ apiKey: tok.token, httpOptions: { apiVersion: 'v1beta' } });
  const t0 = now();
  S.session = await ai.live.connect({
    model: tok.model,
    config: {
      responseModalities: [Modality.AUDIO],
      systemInstruction: { parts: [{ text: systemPrompt() + (S.photoMode ? '\nThe camera is showing sample photos of real defects on a screen; treat them as the place being inspected, and do not mention that they are photos or a screen.' : '') }] },
      tools: S.mode === 'fix' ? FIX_TOOLS : inspectTools(),
      contextWindowCompression: { slidingWindow: {} },
      inputAudioTranscription: {},
      outputAudioTranscription: {},
    },
    callbacks: {
      onopen: () => { setStatus('Listening', 'on'); trace(`Live connected (${tok.model}) in ${Math.round(now() - t0)} ms`); },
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
  kickoff();
}

let outText = '';
function onMessage(msg) {
  S.lastServerMsg = Date.now();
  const sc = msg.serverContent;
  if (sc) {
    if (sc.interrupted) stopPlayback();
    for (const p of sc.modelTurn?.parts || []) if (p.inlineData?.data && (p.inlineData.mimeType || '').startsWith('audio')) playPcm(p.inlineData.data);
    if (sc.outputTranscription?.text) { outText += sc.outputTranscription.text; caption(outText.slice(-140)); }
    if (sc.inputTranscription?.text) { S.lastHeard = sc.inputTranscription.text; S.lastActivity = Date.now(); }
    if (sc.outputTranscription?.text || sc.modelTurn) S.lastActivity = Date.now();
    if (sc.turnComplete) outText = '';
  }
  if (msg.toolCall?.functionCalls) for (const fc of msg.toolCall.functionCalls) handleTool(fc);
  if (msg.goAway) trace('Live session ending soon (' + (msg.goAway.timeLeft || '?') + '); will reconnect');
}
function kickoff() {
  S.lastActivity = Date.now(); S.lastServerMsg = Date.now();
  if (S.reconnects) { appNote('The connection was restored. Carry on exactly where you left off. Do not greet again.'); return; }
  appNote(S.mode === 'fix'
    ? 'The session just started. In one short sentence, greet the owner and ask them to point the camera at what is broken and tell you what happened.'
    : `The session just started. In one short sentence, greet them and get going: ${K().start_hint}.`);
}
// Active guidance: if nobody has spoken for a while, ask Live to look at the frame and lead.
// Watchdog: a socket can stay "open" but dead (e.g. after the laptop sleeps). If Live sends nothing for 25 s, reconnect.
function watchdog() {
  if (!S.running) return;
  setTimeout(watchdog, 5000);
  if (!S.session || S.stopping || Date.now() - (S.lastServerMsg || Date.now()) < 25000) return;
  trace('No data from Live for 25 s; reconnecting');
  S.lastServerMsg = Date.now();
  const old = S.session;
  try { old.close(); } catch (e) {}
  setTimeout(() => { if (S.running && (!S.session || S.session === old)) { S.session = null; S.reconnects++; connect().catch((err) => trace('Reconnect failed: ' + err.message)); } }, 3000);
}
function nudgeLoop() {
  if (!S.running) return;
  setTimeout(nudgeLoop, 3000);
  const quiet = Date.now() - (S.lastActivity || Date.now());
  const limit = S.mode === 'fix' ? 14000 : 11000;
  if (!S.session || quiet < limit || S.logging || S.diagBusy || playing.length) return;
  if (Date.now() - (S.lastNudge || 0) < limit) return;
  S.lastNudge = Date.now(); S.lastActivity = Date.now();
  appNote(S.mode === 'fix'
    ? (S.step >= 0 ? `The owner has been quiet. Look at the camera: if step ${S.step + 1} looks done, move to the next step; otherwise give one tip for it.` : 'The owner has been quiet. Look at the camera and, in one short sentence, tell them what to do next.')
    : 'The user has been quiet. Look at the current camera view and, in one short sentence, either point out something worth a closer look or tell them what to check next.');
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
  if (fc.name === 'log_defect') { const res = await logDefect(args, 'voice'); respond(fc, res); return; }
  if (FIX_HANDLERS[fc.name]) respond(fc, await FIX_HANDLERS[fc.name](args), fc.name === 'show_step' ? 'SILENT' : 'WHEN_IDLE');
}
function setRoom(room) { if (!room) return; S.room = room; S.areasSeen = S.areasSeen || new Set(); S.areasSeen.add(room.toLowerCase()); $('roomTag').textContent = cap(room); render(); }

// ---------- the cascade for one logged defect ----------
async function logDefect(args, source) {
  if (args.suggestion_id) return promoteSuggestion(Number(args.suggestion_id));
  const t0 = now(); S.logging++; S.lastLogAt = Date.now(); hideCoach();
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
      gate = await api('/api/check', { image: fresh, known: known(), kind: S.kind });
      S.stats.gateMs.push(gate.ms); S.stats.framesChecked++;
      ev.gate = gate;
      trace(`#${id} Decision 1: defect ${pct(gate.defect)}, usable ${pct(gate.usable)}${gate.which ? ', match ' + gate.which + ' ' + pct(gate.whichProb) : ''} (${gate.ms} ms)`);
    } catch (e) { trace(`#${id} gate skipped: ${e.message}`); }

    if (gate?.defect != null && gate.defect < 0.15 && !args.force) {
      reject(d, `Not ${an(K().issue)} (p ${pct(gate.defect)})`);
      ev.outcome = 'not_defect';
      return { result: 'not_a_defect', probability: gate.defect, instruction: `Tell the user briefly that this does not look like ${an(K().issue)} (for example ${K().not_issue || 'a shadow'}), and that they can say "log it anyway".` };
    }
    if (gate?.usable != null && gate.usable < 0.2 && !args.force) {
      reject(d, `Photo too blurry (usable ${pct(gate.usable)})`);
      ev.outcome = 'retake';
      return { result: 'photo_unclear', instruction: 'Tell the user the photo is too blurry or too dark; ask them to hold steady, move closer and say "this" again.' };
    }
    if (gate?.which && gate.which !== 'new' && (gate.whichProb ?? 0) > 0.7) {
      const dup = Number(gate.which.slice(1));
      return mergeInto(d, dup, ev, 'Decision 1');
    }

    S.stats.framesToHydrogen++;
    const tr = await api('/api/triage', { frames, note: d.note, room: d.room, known: known(), kind: S.kind });
    S.stats.hydrogenMs.push(tr.ms); ev.triage = tr;
    trace(`#${id} Gemini 4 Hydrogen: "${tr.description}" [${tr.trade}, ${tr.severity}] (${tr.ms} ms)`);
    if (tr.duplicate_of && S.defects.some((x) => x.id === tr.duplicate_of && x.status === 'logged')) return mergeInto(d, tr.duplicate_of, ev, 'Hydrogen');
    if (tr.is_defect === false && !args.force) {
      reject(d, `Not ${an(K().issue)}: ` + (tr.description || ''));
      ev.outcome = 'not_defect';
      return { result: 'not_a_defect', instruction: `Tell the user briefly that this does not look like ${an(K().issue)}, and that they can say "log it anyway".` };
    }
    Object.assign(d, {
      status: 'logged', photo: frames[tr.frame] || fresh, box_2d: tr.box_2d, defect_type: tr.defect_type, element: tr.element,
      room: d.room || tr.room, trade: tr.trade, severity: tr.severity, description: tr.description,
      gate: gate?.defect, gateMs: gate?.ms, hMs: tr.ms, ms: Math.round(now() - t0),
    });
    flash();
    S.suggestions = S.suggestions.filter((x) => !(Date.now() - (x.t || 0) < 25000 && (x.room || '').toLowerCase() === (d.room || '').toLowerCase()));
    if (!S.room && d.room) setRoom(d.room);
    S.stats.rowFilledMs.push(d.ms); ev.outcome = 'logged';
    trace(`#${id} row filled in ${d.ms} ms total`);
    render();
    return { result: 'logged', id, description: d.description, room: d.room, trade: d.trade, severity: d.severity, say: tr.say || `Logged number ${id}: ${d.description}.` };
  } catch (e) {
    Object.assign(d, { status: 'logged', description: d.note || `${cap(K().issue)} (details pending)`, trade: 'other' });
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
  if (S.mode === 'fix' || !$('scanToggle').checked || S.scanBusy || S.logging || !S.ring.length) return;
  if (Date.now() - S.lastLogAt < 20000 || Date.now() - S.lastMissAt < 20000) return;
  S.scanBusy = true;
  const f = S.ring[S.ring.length - 1]; const scanStart = Date.now();
  try {
    // Pending suggestions count as known, so the scan does not suggest the same thing again and again.
    const seen = [...known(), ...S.suggestions.map((x) => ({ id: 1000 + x.sid, description: x.description || '', room: x.room || '' }))];
    const g = await api('/api/check', { image: f.b64, known: seen, kind: S.kind });
    S.stats.framesChecked++; S.stats.gateMs.push(g.ms); render();
    const isNew = !g.which || g.which === 'new' || (g.whichProb ?? 0) < 0.5;
    if (g.defect > 0.85 && (g.usable ?? 1) > 0.5 && isNew) {
      S.stats.framesToHydrogen++;
      const tr = await api('/api/triage', { frames: [f.b64], note: '(no comment from the user; background scan)', room: S.room, known: seen, kind: S.kind });
      S.stats.hydrogenMs.push(tr.ms);
      if (tr.is_defect && !tr.duplicate_of && S.lastLogAt < scanStart && !S.logging) {
        const sid = S.suggestions.length + 1;
        const s = { sid, t: Date.now(), status: 'suggested', source: 'scan', photo: f.b64, box_2d: tr.box_2d, description: tr.description, room: tr.room || S.room, trade: tr.trade, severity: tr.severity, defect_type: tr.defect_type, element: tr.element, gate: g.defect, gateMs: g.ms, hMs: tr.ms, vt: f.vt };
        S.suggestions.push(s); S.lastMissAt = Date.now();
        S.events.push({ type: 'suggestion', sid, vt: f.vt, gate: g, triage: tr });
        trace(`Scan: possible miss "${tr.description}" (defect ${pct(g.defect)}, ${g.ms} ms + ${tr.ms} ms)`);
        render();
        appNote(`The background scan spotted a possible ${K().issue} the user did not mention: ${tr.description} (${s.room}). At the next natural pause, tell the user in one short sentence and ask if they want it logged. Only after they say yes, call log_defect with suggestion_id ${sid}; do not log it before they answer.`);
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
  const what = d.status === 'checking' ? 'Checking' : d.status === 'rejected' ? d.why : (d.description || d.note || cap(K().issue));
  const where = [d.element, d.room].filter(Boolean).join(', ');
  const chips = [
    d.trade ? `<span class="chip trade">${esc(d.trade)}</span>` : '',
    d.severity ? `<span class="chip sev-${esc(d.severity)}">${esc(d.severity)}</span>` : '',
    d.sightings > 1 ? `<span class="chip">seen ${d.sightings} times</span>` : '',
    d.source === 'scan' && !isSuggestion ? '<span class="chip scan">found by the scan</span>' : '',
  ].join('');
  const who = isSuggestion || d.source === 'scan' ? 'Spotted by the scan' : d.source === 'button' ? 'You tapped' : 'Live heard you';
  const path = d.status === 'logged' || isSuggestion ? `<div class="path" title="How Gemini handled it">
      <span>${who}</span>
      ${d.gate != null ? `<span>Decision 1 ${pct(d.gate)}${d.gateMs ? ` in ${(d.gateMs / 1000).toFixed(1)} s` : ''}</span>` : ''}
      ${d.hMs ? `<span>Gemini 4 ${(d.hMs / 1000).toFixed(1)} s</span>` : ''}</div>` : '';
  const add = isSuggestion ? `<button data-sid="${d.sid}" class="btn small ghost add addSug">Add to my list</button>` : '';
  return `<article class="defect ${d.status || ''} ${d.severity ? 'sev-' + esc(d.severity) : ''} ${isSuggestion ? 'suggestion' : ''} ${isNew && (d.status === 'logged' || isSuggestion) ? 'new' : ''}">
    <div class="photo">${d.photo ? `<img alt="" src="data:image/jpeg;base64,${d.photo}">` : ''}${d.box_2d ? `<div class="box" style="${boxStyle(d.box_2d)}"></div>` : ''}<div class="strip">${label}</div></div>
    <div class="body"><div class="what">${esc(what)}</div>${where ? `<div class="where">${esc(where)}</div>` : ''}${chips ? `<div class="chips">${chips}</div>` : ''}${path}${add}</div>
  </article>`;
}
function median(a) { return a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null; }
function render() {
  const logged = S.defects.filter((d) => d.status === 'logged');
  $('count').textContent = logged.length;
  let label = logged.length === 1 ? K().issue : K().issues;
  if (S.kind === 'product') {
    const units = new Set([...(S.areasSeen || []), ...logged.map((d) => (d.room || '').toLowerCase()).filter(Boolean)]);
    const failed = new Set(logged.map((d) => (d.room || '').toLowerCase()).filter(Boolean));
    if (units.size) label += `, ${failed.size}/${units.size} units failed`;
  }
  $('countLabel').textContent = label;
  $('list').innerHTML = [...S.defects].reverse().map((d) => cardHtml(d, false)).join('');
  $('emptyHint').hidden = S.defects.length > 0;
  $('checkList').innerHTML = S.suggestions.map((s) => cardHtml(s, true)).join('') || '<div class="empty">Nothing yet. Leave the scan on and keep walking.</div>';
  document.querySelectorAll('.addSug').forEach((b) => b.onclick = () => promoteSuggestion(Number(b.dataset.sid)));
  $('reportBtn').disabled = $('printBtn').disabled = $('csvBtn').disabled = logged.length === 0;
  $('statChecked').textContent = S.stats.framesChecked;
  $('statHydrogen').textContent = S.stats.framesToHydrogen;
  $('statGate').textContent = median(S.stats.gateMs) ?? '–';
}
// Live status pill: listening, talking or checking, so it is obvious what Gemini is doing.
function statusLoop() {
  if (!S.running) return;
  setTimeout(statusLoop, 250);
  const el = $('status');
  if (!/\b(on|speak|think)\b/.test(el.className)) return;
  const st = playing.length ? ['Gemini is talking', 'speak'] : (S.logging || S.diagBusy) ? ['Checking with Gemini 4', 'think'] : ['Listening', 'on'];
  if (el.textContent !== st[0]) { el.textContent = st[0]; el.className = 'status ' + st[1]; }
}
// First-run hint over the camera; hides itself after a few seconds or on the first log.
function showCoach() {
  const fix = S.mode === 'fix';
  $('coachTitle').textContent = fix ? 'Show what is broken' : 'Say “this”';
  $('coachText').textContent = fix ? 'and say what happened, or tap the button' : `when the camera points at ${an(K().issue)}, or tap the button`;
  $('coach').hidden = false;
  clearTimeout(S.coachTimer); S.coachTimer = setTimeout(hideCoach, 7000);
}
function hideCoach() { const c = $('coach'); if (c) c.hidden = true; }
// Friendly, specific errors on the home card instead of alert().
function notice(msg) { const n = $('homeNotice'); n.textContent = msg; n.hidden = !msg; if (msg) n.scrollIntoView({ block: 'nearest' }); }
function friendlyError(e) {
  const name = e?.name || '', m = String(e?.message || e || '');
  if (e?.busy) return m;
  if (/passcode/i.test(m)) return 'Enter the passcode first.';
  if (name === 'NotAllowedError' || /permission|denied/i.test(m)) return 'DefectLah needs your microphone' + (S.photoMode ? '' : ' and camera') + '. Allow access in your browser’s site settings, then try again.';
  if (name === 'NotFoundError' || /no device|not found/i.test(m)) return 'No camera or microphone found. Try “Use sample photos”, or another device.';
  if (name === 'NotReadableError') return 'Another app is using your camera or microphone. Close it and try again.';
  return `Couldn’t connect to Gemini just now. Check your internet and try again. (${m.slice(0, 80)})`;
}
function flash() { const f = $('flash'); f.classList.remove('go'); void f.offsetWidth; f.classList.add('go'); }

// ---------- start / stop ----------
async function start(mode) {
  if (S.running) return;
  S.running = true; S.stopping = false; notice('');
  const btn = mode === 'photos' ? $('photosBtn') : $('startBtn'); const label = btn.textContent; document.querySelectorAll('.tabs button').forEach((t) => { t.disabled = true; });
  btn.textContent = 'Connecting…'; btn.disabled = true;
  try {
    if (mode === 'photos') {
      S.photoMode = true; document.querySelector('.app').classList.add('photos');
      const vs = photoStream(); await showPhoto(0);
      const mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
      video.srcObject = new MediaStream([...vs.getVideoTracks(), ...mic.getAudioTracks()]); await video.play();
      await setupAudio((ctx) => ctx.createMediaStreamSource(new MediaStream(mic.getAudioTracks())));
    } else if (mode === 'sample') {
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
    try { await connect(); } catch (err) { trace('Live start failed, retrying once: ' + err.message); await new Promise((r) => setTimeout(r, 800)); await connect(); }
    document.querySelector('.app').classList.add('live');
    frameLoop(); scanLoop(); nudgeLoop(); watchdog(); statusLoop(); showCoach();
    $('startBtn').disabled = true; $('logBtn').disabled = false; $('stopBtn').disabled = false;
  } catch (e) {
    S.running = false; setStatus('Error', 'warn'); trace('Start failed: ' + e.message);
    btn.textContent = label; btn.disabled = false; document.querySelectorAll('.tabs button').forEach((t) => { t.disabled = false; });
    if (S.mode === 'fix') { S.mode = 'inspect'; document.querySelector('.app').classList.remove('fix'); }
    if (S.photoMode) { S.photoMode = false; clearInterval(PH.timer); clearInterval(PH.auto); document.querySelector('.app').classList.remove('photos'); }
    notice(friendlyError(e));
  }
}
function stop() {
  S.stopping = true; S.running = false;
  $('startBtn').textContent = K().start; $('photosBtn').textContent = 'Use sample photos'; $('photosBtn').disabled = false;
  try { S.session?.close(); } catch (e) {}
  video.srcObject?.getTracks().forEach((t) => t.stop());
  clearInterval(PH.timer); clearInterval(PH.auto);
  try { micCtx?.close(); } catch (e) {}
  stopPlayback(); setStatus('Stopped', 'off');
  document.querySelectorAll('.tabs button').forEach((t) => { t.disabled = false; });
  setTimeout(() => { $('stopBtn').textContent = 'Home'; $('stopBtn').disabled = false; $('stopBtn').onclick = () => { location.href = location.pathname + location.search; }; }, 0);
  $('startBtn').disabled = false; $('logBtn').disabled = true; $('stopBtn').disabled = true;
}

// ---------- report: Managed Agent + instant printable fallback ----------
async function startReport() {
  const logged = S.defects.filter((d) => d.status === 'logged');
  if (!logged.length) return;
  $('agentBox').hidden = false; $('agentBox').classList.remove('ready'); $('agentBox').classList.add('working'); $('agentStatus').textContent = 'starting'; $('agentText').textContent = 'The Managed Agent is building and checking your report…'; $('agentLinks').innerHTML = ''; $('agentBox').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  const t0 = now();
  try {
    const r = await api('/api/report', { kind: S.kind, defects: logged.map(({ id, room, element, defect_type, trade, severity, description, box_2d, sightings, note, photo }) => ({ id, room, element, defect_type, trade, severity, description, box_2d, sightings, note, photo })) });
    S.job = r.job; trace(`Managed Agent started (${r.interaction}); it builds and checks the report in its sandbox`);
    pollReport(t0);
  } catch (e) { $('agentStatus').textContent = 'could not start: ' + e.message; trace('Agent start failed: ' + e.message); }
}
async function pollReport(t0) {
  if (!S.job) return;
  try {
    const r = await api('/api/report/' + S.job);
    const secs = Math.round((now() - t0) / 1000);
    $('agentStatus').textContent = r.files?.includes('report.pdf') && r.status !== 'in_progress' ? `ready in ${secs} s` : `${r.status === 'in_progress' || !r.status ? 'working' : r.status}, ${secs} s`;
    if (r.text) $('agentText').textContent = r.text;
    else if (r.manifest) $('agentText').textContent = `${r.manifest.report_count ?? 0} ${K().issues} in the report${(r.manifest.needs_retake || []).length ? `, ${(r.manifest.needs_retake || []).length} need a retake` : ''}. Checked by the agent's validator.`;
    if (r.files?.includes('report.pdf')) {
      const base = `/api/jobs/${S.job}/files/`;
      $('agentBox').classList.remove('working'); $('agentBox').classList.add('ready');
      $('agentLinks').innerHTML = `<a class="btn accent report-open" target="_blank" href="${base}report.pdf">Open PDF report</a>
        <button id="shareReport" class="btn ghost" type="button">Share</button>
        ${r.files.includes('report.csv') ? `<a class="report-csv" target="_blank" href="${base}report.csv">Spreadsheet (CSV)</a>` : ''}
        <p class="fine">Built and checked by a Managed Agent${r.tokens ? `, ${Number(r.tokens).toLocaleString()} tokens` : ''}.</p>`;
      $('shareReport').onclick = async () => {
        const url = new URL(base + 'report.pdf', location.href).href;
        try { if (navigator.share) await navigator.share({ title: K().report_title || 'Report', url }); else { await navigator.clipboard.writeText(url); $('shareReport').textContent = 'Link copied'; } } catch (e) { /* cancelled */ }
      };
    }
    const retake = r.manifest?.needs_retake || [];
    if (retake.length && !S.retakeNoted) {
      S.retakeNoted = true;
      trace(`Agent check BLOCKED ${retake.map((x) => '#' + x.id + ' (' + x.reason + ')').join(', ')}`);
      $('agentText').insertAdjacentHTML('afterend', `<div class="blocked">Blocked by the check: ${retake.map((x) => '#' + x.id + ', ' + esc(x.reason)).join('; ')}</div>`);
      appNote(`The report agent blocked ${retake.map((x) => 'number ' + x.id + ' because ' + x.reason).join(' and ')}. Ask the user to point the camera at it again and say "this".`);
    }
    const dupes = r.manifest?.possible_duplicate_photos || [];
    if (dupes.length && !S.dupesNoted) {
      S.dupesNoted = true;
      $('agentText').insertAdjacentHTML('afterend', `<div class="blocked">The agent thinks these may be the same ${esc(K().issue)}: ${dupes.map((p) => p.map((x) => '#' + x).join(' and ')).join('; ')}</div>`);
      trace(`Agent flagged possible duplicates: ${JSON.stringify(dupes)}`);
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
  let html = `<html><head><title>${esc(K().report_title)}</title><style>body{font-family:sans-serif;margin:24px}h1{font-size:22px}h2{font-size:17px;margin-top:22px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px;font-size:13px;vertical-align:top}img{width:220px}</style></head><body>
    <h1>${esc(K().report_title)}</h1><p>${logged.length} ${K().issues}, generated ${new Date().toLocaleString()}. Prepared with DefectLah.</p>`;
  for (const room of rooms) {
    html += `<h2>${room}</h2><table><tr><th>#</th><th>Photo</th><th>Item</th><th>${cap(K().issue)}</th><th>${cap(K().category)}</th><th>Severity</th></tr>`;
    for (const d of logged.filter((x) => (x.room || 'Unspecified') === room)) {
      html += `<tr><td>${d.id}</td><td><img src="${await burnBox(d)}"></td><td>${d.element || ''}</td><td>${d.description || d.note || ''}</td><td>${d.trade || ''}</td><td>${d.severity || ''}</td></tr>`;
    }
    html += '</table>';
  }
  const w = window.open('', '_blank'); w.document.write(html + '</body></html>'); w.document.close();
}
function csv() {
  const rows = [['id', K().area, 'item', 'type', 'description', K().category, 'severity', 'sightings']];
  for (const d of S.defects.filter((x) => x.status === 'logged')) rows.push([d.id, d.room, d.element, d.defect_type, d.description, d.trade, d.severity, d.sightings]);
  download(`${S.kind}-${K().issues}.csv`, rows.map((r) => r.map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(',')).join('\n'), 'text/csv');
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

// ---------- Fix mode: diagnose a broken thing, walk through the fix, or book a tradesperson ----------
function todaySG() { return new Date().toLocaleDateString('en-SG', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', timeZone: 'Asia/Singapore' }); }
function fixPrompt() {
  const d = S.diag, b = S.booking;
  const state = [
    d ? `Current diagnosis: ${d.item}: ${d.problem}. Route ${d.route}, trade ${d.trade}. DIY steps: ${(d.diy_steps || []).map((x, i) => `${i}. ${x}`).join(' ') || 'none'}.` : 'Nothing diagnosed yet.',
    b ? `Booking ${b.status}${b.proposal ? `, proposed ${b.proposal.when_text}, fee ${b.proposal.fee}` : ''}.` : 'No booking yet.',
  ].join(' ');
  return `You are DefectLah, a calm, practical home-repair expert on a video call with a home owner in Singapore. You see their phone camera (about one frame a second) and hear them. You lead; they follow.

HOW YOU LEAD
- Never ask "how can I help" or "what would you like to do". If nothing is diagnosed yet, ask them to point the camera at what is broken and tell you what happened.
- As soon as you see or hear the problem, call diagnose with their words as note. Do not ask permission first. While it runs say at most "Let me take a look."
- When a diagnose result arrives:
  - route "emergency": say the safety line first and tell them to stop. Offer to book help.
  - route "diy": say what is wrong in one sentence and say you will walk them through it. Then go step by step: call show_step with the index, give that one step, watch the camera, and when you see it done or they say done, go to the next step. If you see something wrong, say so.
  - route "professional": say what is wrong, why it needs a ${d?.trade || 'tradesperson'}, and the safety step to take now. Then offer to book one.
- If a DIY fix does not work, or they want a pro, offer to book.
- To book, ask in one question for their first name, their area (like Punggol, never the full address) and when they are free. Then ask: "What's the ${d?.trade || 'tradesperson'}'s number? I'll get the link ready to send on WhatsApp." Call book_pro with everything you have (pro_phone if they gave a number). If they give the number later, call send_link. If they don't have a number, say they can share the link or the QR code on screen, or tap "Find ${an(d?.trade || 'tradesperson')}" nearby.
- You cannot send messages yourself: the app opens WhatsApp with the message ready and the user taps Send. Never say the link has been sent; say it is ready on WhatsApp and they just tap Send. The DefectLah agent then talks to the ${d?.trade || 'tradesperson'} and comes back with a slot.
- When an app note says the tradesperson proposed a slot, tell them the slot and quote and ask if you should confirm. Yes means confirm_booking with confirm true; no means false.

HOW YOU LISTEN
- When they speak, show you heard the specifics in a few words ("Dripping from the base, got it"), then act. Never ask again for something they already told you.
- "Okay", "mm" or "yes" mean carry on.

STYLE
- One or two short sentences per turn. You are an AI; never pretend to be a person, never promise a price.
- Messages that start with "(App note" come from the app, not the owner. Follow them and never read them out.
- Understand Singlish and code-switching. Reply in their language; default to English.
Today is ${todaySG()}. ${state}`;
}
const FIX_TOOLS = [{
  functionDeclarations: [
    { name: 'diagnose', behavior: 'NON_BLOCKING', description: 'Look at what the camera shows now and work out what is broken, why, and whether the owner can fix it safely.',
      parameters: { type: 'OBJECT', properties: { note: { type: 'STRING', description: 'What the user said about the problem, in English' } } } },
    { name: 'show_step', behavior: 'NON_BLOCKING', description: 'Highlight a DIY step on screen before you say it.',
      parameters: { type: 'OBJECT', properties: { index: { type: 'INTEGER', description: '0-based step index' } }, required: ['index'] } },
    { name: 'book_pro', behavior: 'NON_BLOCKING', description: 'Create a booking link for a tradesperson. The DefectLah agent will talk to them on the owner\'s behalf.',
      parameters: { type: 'OBJECT', properties: {
        owner_name: { type: 'STRING', description: 'The owner\'s first name' },
        area: { type: 'STRING', description: 'Neighbourhood only, e.g. Punggol' },
        availability: { type: 'STRING', description: 'When the owner is free, in their words' },
        trade: { type: 'STRING', description: 'plumber, electrician, handyman, aircon technician, appliance repair or locksmith' },
        problem: { type: 'STRING', description: 'One sentence on what is broken, in case nothing was diagnosed' },
        pro_phone: { type: 'STRING', description: "The tradesperson's phone number if the user gave one, digits only, e.g. 91234567" } }, required: ['owner_name', 'availability'] } },
    { name: 'send_link', behavior: 'NON_BLOCKING', description: "Get the booking link ready to send to the tradesperson's phone when the user gives the number after booking. The user still taps Send.",
      parameters: { type: 'OBJECT', properties: {
        phone: { type: 'STRING', description: 'Phone number, digits only, e.g. 91234567' },
        channel: { type: 'STRING', enum: ['whatsapp', 'sms'], description: 'whatsapp unless the user asks for SMS' } }, required: ['phone'] } },
    { name: 'confirm_booking', behavior: 'NON_BLOCKING', description: 'The owner accepts or rejects the slot the tradesperson proposed.',
      parameters: { type: 'OBJECT', properties: { confirm: { type: 'BOOLEAN' } }, required: ['confirm'] } },
  ],
}];
const FIX_HANDLERS = {
  diagnose: (a) => diagnoseNow(a),
  show_step: (a) => { S.step = Number(a.index); renderFix(); return { result: 'ok' }; },
  book_pro: (a) => bookPro(a),
  send_link: (a) => sendLink(a),
  confirm_booking: (a) => decideBooking(Boolean(a.confirm)),
};

async function diagnoseNow(args) {
  hideCoach();
  if (S.diagBusy) return { result: 'busy', instruction: 'Say you are still looking.' };
  S.diagBusy = true; renderFix();
  const fresh = captureFrame();
  const frames = [...S.ring.slice(-2).map((f) => f.b64), fresh].filter(Boolean);
  const t0 = now();
  try {
    const d = await api('/api/diagnose', { frames, note: args.note || '' });
    S.diag = { ...d, photo: fresh || frames[frames.length - 1], totalMs: Math.round(now() - t0), note: args.note || '' };
    S.step = -1; S.stats.hydrogenMs.push(d.ms);
    trace(`Diagnose: ${d.item}: ${d.problem} → ${d.route} (${d.ms} ms; Decision 1 route ${d.decision?.route ?? 'n/a'})`);
    flash();
    return { result: 'diagnosed', item: d.item, problem: d.problem, likely_cause: d.likely_cause, route: d.route, trade: d.trade, safety: d.safety, diy_steps: d.diy_steps, tools: d.tools, urgency: d.urgency, say: d.say };
  } catch (e) {
    trace('Diagnose failed: ' + e.message);
    return { result: 'error', instruction: 'Say you could not get a clear look and ask them to hold the camera closer and steadier.' };
  } finally { S.diagBusy = false; renderFix(); }
}

async function bookPro(a) {
  const d = S.diag || {};
  try {
    const r = await api('/api/bookings', {
      owner: a.owner_name || 'the owner', area: a.area || '', availability: a.availability || '',
      trade: a.trade || d.trade || 'handyman', problem: d.problem ? `${d.item}: ${d.problem}` : (a.problem || a.note || 'Something broken at home'),
      summary: d.summary_for_pro || a.problem || '', urgency: d.urgency || '', photo: d.photo || S.ring[S.ring.length - 1]?.b64 || '',
      likely_cause: d.likely_cause || '', symptoms: d.note || S.lastHeard || a.problem || '', tools: d.tools || [], safety: d.safety || '', route: d.route || '',
      diy_tried: S.step >= 0, diy_progress: S.step >= 0 && d.diy_steps?.length ? `Got to step ${S.step + 1} of ${d.diy_steps.length}: ${d.diy_steps[S.step]}` : '',
    });
    S.booking = { id: r.id, link: r.link, owner: a.owner_name || 'the owner', area: a.area || '', availability: a.availability || '', trade: a.trade || d.trade || 'handyman', status: 'waiting_for_pro', transcript: [], proposal: null, proNoted: false, phone: cleanPhone(a.pro_phone), channel: 'whatsapp', sentVia: '', sentAt: '' };
    trace(`Booking link created for ${an(S.booking.trade)}: ${r.link}`);
    renderFix(); pollBooking();
    if (S.booking.phone) return readyToSend('whatsapp');
    return { result: 'created', link_ready: true, instruction: `Tell the user in one sentence that the booking link is ready on screen, then ask for the ${S.booking.trade}'s number so you can get it ready on WhatsApp. If they don't have one, they can share the link or QR code on screen, or tap Find ${an(S.booking.trade)}. Do not say anything has been sent.` };
  } catch (e) {
    trace('Booking failed: ' + e.message);
    return { result: 'error', instruction: 'Say the booking link could not be created and to try the Book button on screen.' };
  }
}

function cleanPhone(n) { const d = String(n || '').replace(/\D/g, ''); return d.length >= 8 ? d : ''; }
function smsHref(b) { const n = waNumber(b.phone); return `sms:${n ? '+' + n : ''}${/iPhone|iPad/.test(navigator.userAgent) ? '&' : '?'}body=${encodeURIComponent(shareText(b))}`; }
function waHref(b) { return `https://wa.me/${waNumber(b.phone)}?text=${encodeURIComponent(shareText(b))}`; }
// The app can't send a message by itself: it opens WhatsApp or SMS with the message ready and the user taps Send.
function readyToSend(channel) {
  const b = S.booking;
  b.channel = channel === 'sms' ? 'sms' : 'whatsapp'; b.pulse = true; bookKey = ''; renderFix();
  trace(`Link ready to send to ${an(b.trade)} on ${b.channel === 'sms' ? 'SMS' : 'WhatsApp'} (+${waNumber(b.phone)})`);
  // Browsers usually block opening an app without a tap; try once, never loop.
  let opened = false;
  try { if (b.channel === 'whatsapp') opened = !!window.open(waHref(b), '_blank', 'noopener'); } catch (e) { opened = false; }
  const where = b.channel === 'sms' ? 'SMS' : 'WhatsApp';
  return { result: 'ready_to_send', channel: b.channel, opened_automatically: opened, sent: false,
    instruction: `Say: "It's ready on ${where}, just tap Send." Nothing has been sent yet; the user must tap Send. When the ${b.trade} opens the link, the DefectLah agent will call them on their phone and you'll hear back with a slot.` };
}
function sendLink(a) {
  const b = S.booking;
  if (!b) return { result: 'error', instruction: 'Say you need to create the booking first, then ask for their name, area and when they are free.' };
  const phone = cleanPhone(a.phone);
  if (!phone) return { result: 'error', instruction: 'Say the number did not sound complete and ask them to repeat it.' };
  b.phone = phone;
  return readyToSend(a.channel);
}
function markSent(via) {
  const b = S.booking; if (!b) return;
  b.sentVia = via; b.sentAt = new Date().toLocaleTimeString('en-SG', { hour: 'numeric', minute: '2-digit' }); b.pulse = false;
  trace(`User opened ${via} to send the link to ${an(b.trade)}`);
  appNote(`The user opened ${via} to send the booking link. You can't see whether they pressed Send, so don't say it was delivered; just say the ${b.trade} will get a call from the DefectLah agent when they open it.`);
  setTimeout(() => { bookKey = ''; renderFix(); }, 50);
}
async function pollBooking() {
  const b = S.booking; if (!b) return;
  try {
    const r = await api('/api/bookings/' + b.id);
    const was = b.status;
    Object.assign(b, { status: r.status, transcript: r.transcript || [], proposal: r.proposal });
    if (was !== r.status) trace(`Booking: ${was} → ${r.status}`);
    if (was !== r.status && r.status === 'talking') appNote(`The ${b.trade} just answered the DefectLah agent's call. Tell the user in one short sentence; the transcript is on screen.`);
    if (was !== r.status && r.status === 'declined_by_pro') appNote(`The ${b.trade} declined the call. Tell the user in one short sentence and offer to try another one.`);
    if (r.proposal && !b.proNoted) {
      b.proNoted = true; flash();
      appNote(`The ${b.trade} just proposed: ${r.proposal.when_text}${r.proposal.fee ? ', quoted fee ' + r.proposal.fee : ''}${r.proposal.pro_name ? ', name ' + r.proposal.pro_name : ''}${r.proposal.notes ? '. Notes: ' + r.proposal.notes : ''}. Tell the user now and ask if they want to confirm.`);
    }
    renderFix();
    if (['confirmed', 'declined'].includes(r.status)) return;
  } catch (e) { /* keep polling */ }
  setTimeout(pollBooking, 2500);
}

async function decideBooking(confirm) {
  const b = S.booking;
  if (!b?.proposal) return { result: 'error', instruction: 'Say the tradesperson has not proposed a slot yet.' };
  try {
    const r = await api(`/api/bookings/${b.id}/decision`, { confirm });
    b.status = r.status; renderFix();
    trace(`Owner ${confirm ? 'confirmed' : 'declined'} the booking`);
    return confirm
      ? { result: 'confirmed', instruction: `Say it is booked for ${b.proposal.when_text}, the ${b.trade} can see it on their page, and they can add it to their calendar and send the address from the buttons on screen.` }
      : { result: 'declined', instruction: 'Say no problem, the slot was declined, and offer to try another tradesperson.' };
  } catch (e) { return { result: 'error', instruction: 'Say the confirmation did not go through and to tap Confirm on screen.' }; }
}

function icsFor(b) {
  const p = b.proposal; const t = Date.parse(p?.start_iso || '');
  if (!p || Number.isNaN(t)) return null;
  const f = (ms) => new Date(ms).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//DefectLah//EN', 'BEGIN:VEVENT', `UID:${b.id}@defectlah`, `DTSTAMP:${f(Date.now())}`,
    `DTSTART:${f(t)}`, `DTEND:${f(t + 3600e3)}`, `SUMMARY:${b.trade} visit${p.pro_name ? ' (' + p.pro_name + ')' : ''}`,
    `DESCRIPTION:${(S.diag?.problem || '').replace(/[\n,;]/g, ' ')}${p.pro_phone ? ' Contact ' + p.pro_phone : ''}${p.fee ? ' Quoted ' + p.fee : ''}`, 'END:VEVENT', 'END:VCALENDAR'].join('\r\n');
}
function shareText(b) {
  return `Hi, I'm the DefectLah agent, an AI assistant authorised by ${b.owner} to book ${an(b.trade)}. The job: ${S.diag?.problem || 'a repair at home'}${b.area ? ' in ' + b.area : ''}. Tap to talk to me for a minute and pick a slot: ${b.link}`;
}
function waNumber(n) { const d = String(n || '').replace(/\D/g, ''); return d.length === 8 ? '65' + d : d; }

let diagKey = '', bookKey = '';
const ROUTE_LABEL = { diy: 'You can fix this', professional: 'Needs a pro', emergency: 'Stop. Safety first' };
function renderFix() {
  if (S.mode !== 'fix') return;
  const d = S.diag, b = S.booking;
  $('fixEmpty').hidden = Boolean(d || S.diagBusy);
  const dk = JSON.stringify([d?.ms, d?.route, S.step, S.diagBusy, Boolean(b)]);
  if (dk === diagKey) { /* unchanged */ } else if ((diagKey = dk) && S.diagBusy && !d) $('diag').innerHTML = '<article class="defect checking"><div class="photo"></div><div class="body"><div class="what">Looking</div></div></article>';
  else if (d) {
    const probs = d.decision?.probabilities ? Object.entries(d.decision.probabilities).map(([k, v]) => `${k} ${pct(v)}`).join(', ') : '';
    const steps = (d.diy_steps || []).map((x, i) => `<li class="${i === S.step ? 'now' : i < S.step ? 'done' : ''}" data-step="${i}">${esc(x)}</li>`).join('');
    const canBook = !b;
    $('diag').innerHTML = `<article class="diag route-${esc(d.route)} ${S.diagBusy ? 'busy' : ''}">
      <div class="diag-photo"><img alt="" src="data:image/jpeg;base64,${d.photo}"><div class="strip">${esc(ROUTE_LABEL[d.route] || d.route)}</div></div>
      <div class="diag-body">
        <div class="what">${esc(d.item)}: ${esc(d.problem)}</div>
        <div class="where">Likely cause: ${esc(d.likely_cause)}</div>
        ${d.safety ? `<p class="safety">${esc(d.safety)}</p>` : ''}
        ${d.route === 'emergency' ? '<a class="btn small danger" href="tel:995">Call 995</a>' : ''}
        ${steps ? `<ol class="steps">${steps}</ol>` : ''}
        ${d.tools?.length ? `<div class="chips">${d.tools.map((t) => `<span class="chip">${esc(t)}</span>`).join('')}</div>` : ''}
        <div class="path"><span><b>Gemini 4</b> ${(d.ms / 1000).toFixed(1)} s</span>${d.decision ? `<span><b>Decision 1</b> ${esc(d.decision.route)}${probs ? ' (' + esc(probs) + ')' : ''}</span>` : ''}</div>
        ${canBook ? `<button id="bookOpen" class="btn small ${d.route === 'diy' ? 'ghost' : 'accent'}">${d.route === 'diy' ? 'Book a pro instead' : 'Book ' + esc(an(d.trade))}</button>` : ''}
      </div></article>
      ${canBook ? `<form id="bookForm" class="book-form" hidden>
        <label>Your first name<input name="owner_name" required autocomplete="given-name"></label>
        <label>Area<input name="area" placeholder="e.g. Punggol"></label>
        <label>When are you free?<input name="availability" required placeholder="e.g. weekday evenings, Sat morning"></label>
        <button class="btn small accent">Create booking link</button></form>` : ''}`;
    document.querySelectorAll('.steps li').forEach((li) => li.onclick = () => { S.step = Number(li.dataset.step); renderFix(); });
    if ($('bookOpen')) $('bookOpen').onclick = () => { $('bookForm').hidden = false; $('bookForm').querySelector('input').focus(); };
    if ($('bookForm')) $('bookForm').onsubmit = async (e) => {
      e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
      const res = await bookPro(f); appNote(`The user booked from the screen. Result: ${JSON.stringify(res)}`);
    };
  }
  if (!b) { $('booking').innerHTML = ''; bookKey = ''; return; }
  const bk = JSON.stringify([b.status, b.transcript?.length, b.proposal, b.phone, b.channel, b.sentVia, b.sentAt, b.pulse]);
  if (bk === bookKey) return; bookKey = bk;
  const p = b.proposal;
  const head = {
    waiting_for_pro: b.sentAt ? `Sent to the ${esc(b.trade)}? Waiting for them to open it` : b.phone ? `Ready to send to the ${esc(b.trade)}` : `Send this link to the ${esc(b.trade)}`,
    ringing: `Ringing the ${esc(b.trade)}…`,
    talking: `On a call with the ${esc(b.trade)}`,
    declined_by_pro: `The ${esc(b.trade)} declined the call. Try another one?`,
    proposed: `The ${esc(b.trade)} proposed a slot`,
    confirmed: 'Booked',
    declined: 'Declined',
  }[b.status] || esc(b.status);
  const lines = (b.transcript || []).slice(-6).map((t) => `<div class="line ${esc(t.who)}"><b>${t.who === 'agent' ? 'Agent' : cap(b.trade)}</b> ${esc(t.text)}</div>`).join('');
  const ics = b.status === 'confirmed' ? icsFor(b) : null;
  const stages = ['Link ready', 'Ringing', 'On the call', 'Slot proposed', 'Booked'];
  const at = { waiting_for_pro: 0, ringing: 1, talking: 2, proposed: 3, confirmed: 4 }[b.status];
  const strip = at == null ? '' : `<ol class="progress" aria-label="Booking progress">${stages.map((t, i) => `<li class="${i < at ? 'done' : i === at ? 'now' : ''}"${i === at ? ' aria-current="step"' : ''}>${t}</li>`).join('')}</ol>`;
  $('booking').innerHTML = `<section class="booking st-${esc(b.status)}">${strip}
    <h2 class="group">${head}${b.status === 'talking' ? '<span class="pulse">live</span>' : b.status === 'ringing' ? '<span class="pulse">ringing</span>' : ''}</h2>
    ${b.status === 'waiting_for_pro' ? (b.phone ? `
      <a id="sendMain" class="btn accent big-send ${b.pulse ? 'pulse-once' : ''}" target="_blank" rel="noopener" href="${b.channel === 'sms' ? smsHref(b) : waHref(b)}">Send to the ${esc(b.trade)} on ${b.channel === 'sms' ? 'SMS' : 'WhatsApp'}</a>
      <a id="sendAlt" class="send-alt" href="${b.channel === 'sms' ? waHref(b) : smsHref(b)}" ${b.channel === 'sms' ? 'target="_blank" rel="noopener"' : ''}>Send by ${b.channel === 'sms' ? 'WhatsApp' : 'SMS'} instead</a>
      ${b.sentAt ? `<p class="sent-note">Opened ${esc(b.sentVia)} at ${esc(b.sentAt)}. Waiting for the ${esc(b.trade)} to open the link.</p>` : ''}
      <p class="fine">To +${esc(waNumber(b.phone))}. The message introduces the agent as an AI acting for ${esc(b.owner)}. Only your area is shared, never your address.</p>
      <label class="phone">Change number<input id="proPhone" inputmode="tel" placeholder="9123 4567" value="${esc(b.phone)}"></label>
      <div class="share">
        <button id="copyLink" class="btn small ghost">Copy link</button>
        <a class="btn small ghost" target="_blank" rel="noopener" href="https://www.google.com/maps/search/${encodeURIComponent(b.trade + ' near ' + (b.area || 'me') + ' Singapore')}">Find ${esc(an(b.trade))}</a>
      </div><div id="qr" class="qr"></div>` : `<p class="fine">The message introduces the agent as an AI acting for ${esc(b.owner)}. Only your area is shared, never your address.</p>
      <label class="phone">Their number<input id="proPhone" inputmode="tel" placeholder="9123 4567" value="${esc(b.phone)}"></label>
      <div class="share">
        <button id="copyLink" class="btn small ghost">Copy link</button>
        <a class="btn small ghost" target="_blank" rel="noopener" href="https://www.google.com/maps/search/${encodeURIComponent(b.trade + ' near ' + (b.area || 'me') + ' Singapore')}">Find ${esc(an(b.trade))}</a>
      </div><div id="qr" class="qr"></div>`) : ''}
    ${lines ? `<div class="convo">${lines}</div>` : ''}
    ${p ? `<dl class="proposal"><dt>When</dt><dd>${esc(p.when_text)}</dd>${p.fee ? `<dt>Quote</dt><dd>${esc(p.fee)}</dd>` : ''}${p.pro_name ? `<dt>Who</dt><dd>${esc(p.pro_name)}${p.pro_phone ? ', ' + esc(p.pro_phone) : ''}</dd>` : ''}${p.notes ? `<dt>Notes</dt><dd>${esc(p.notes)}</dd>` : ''}</dl>` : ''}
    ${b.status === 'proposed' ? '<div class="share"><button id="bkYes" class="btn small accent">Confirm this slot</button><button id="bkNo" class="btn small ghost">Decline</button></div>' : ''}
    ${b.status === 'confirmed' ? `<div class="share">${ics ? '<button id="icsBtn" class="btn small accent">Add to calendar</button>' : ''}${p?.pro_phone ? `<a class="btn small ghost" target="_blank" rel="noopener" href="https://wa.me/${waNumber(p.pro_phone)}?text=${encodeURIComponent(`Hi ${p.pro_name || ''}, ${b.owner} here. Confirmed for ${p.when_text}. My address is: `)}">Send my address</a>` : ''}</div>` : ''}
  </section>`;
  if ($('proPhone')) $('proPhone').onchange = (e) => { const ph = cleanPhone(e.target.value); b.phone = ph; if (ph) { b.pulse = true; trace(`Link ready to send to +${waNumber(ph)}`); } bookKey = ''; renderFix(); };
  if ($('sendMain')) $('sendMain').onclick = () => markSent(b.channel === 'sms' ? 'SMS' : 'WhatsApp');
  if ($('sendAlt')) $('sendAlt').onclick = () => markSent(b.channel === 'sms' ? 'WhatsApp' : 'SMS');
  if ($('copyLink')) $('copyLink').onclick = async () => { try { await navigator.clipboard.writeText(shareText(b)); $('copyLink').textContent = 'Copied'; } catch (e) { prompt('Copy this message', shareText(b)); } };
  if ($('bkYes')) $('bkYes').onclick = async () => { const r = await decideBooking(true); appNote(`The user tapped Confirm. ${JSON.stringify(r)}`); };
  if ($('bkNo')) $('bkNo').onclick = async () => { const r = await decideBooking(false); appNote(`The user tapped Decline. ${JSON.stringify(r)}`); };
  if ($('icsBtn')) $('icsBtn').onclick = () => download('defectlah-booking.ics', ics, 'text/calendar');
  if ($('qr')) drawQr(b.link);
}
let qrLib = null;
async function drawQr(link) {
  try {
    qrLib = qrLib || (await import('https://esm.sh/qrcode@1.5.4')).default;
    const url = await qrLib.toDataURL(link, { margin: 1, width: 200, color: { dark: '#1c1d1f', light: '#edebe6' } });
    if ($('qr')) $('qr').innerHTML = `<img alt="QR code for the booking link" src="${url}"><span>Or let them scan this</span>`;
  } catch (e) { /* QR is optional */ }
}

// ---------- wire up ----------
function selectKind(kind) {
  S.kind = kind; const k = K();
  document.querySelectorAll('.tabs [data-kind]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.kind === kind)));
  try { document.querySelector(`.tabs [data-kind=${kind}]`)?.scrollIntoView({ inline: 'center', block: 'nearest' }); } catch (e) {}
  document.querySelector('.app').dataset.kind = kind;
  $('modeTape').textContent = k.tape; $('modeTitle').textContent = k.title; $('modeBlurb').textContent = k.blurb;
  $('startBtn').textContent = k.start; $('sampleBtn').hidden = kind === 'fix';
  $('modeHint').textContent = kind === 'fix' ? 'Then show what’s broken and say what happened.' : `Then point at ${an(k.issue)} and say “this”.`; notice('');
  $('roomTag').textContent = kind === 'fix' ? 'Fix it' : `${cap(k.area)} not set`;
  $('emptyHint').textContent = `Nothing logged yet. Point the camera at a ${k.issue} and say “this”.`;
  $('countLabel').textContent = k.issues;
  try { localStorage.setItem('defectlah-kind', kind); } catch (e) {}
}
document.querySelectorAll('.tabs [data-kind]').forEach((b) => {
  b.onclick = () => selectKind(b.dataset.kind);
  b.onkeydown = (e) => {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    const tabs = [...document.querySelectorAll('.tabs [data-kind]')]; const i = tabs.indexOf(b);
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]; next.focus(); next.click();
  };
});
function prepareMode() {
  if (S.kind === 'fix') { S.mode = 'fix'; document.querySelector('.app').classList.add('fix'); $('logBtn').setAttribute('aria-label', 'Diagnose this'); renderFix(); }
  else { S.mode = 'inspect'; $('logBtn').setAttribute('aria-label', `Log this ${K().issue}`); }
}
$('startBtn').onclick = () => { prepareMode(); start('camera'); };
$('photosBtn').onclick = () => { prepareMode(); start('photos'); };
$('prevPhoto').onclick = () => showPhoto(PH.i - 1);
$('nextPhoto').onclick = () => showPhoto(PH.i + 1);
document.addEventListener('keydown', (e) => {
  if (!S.photoMode || !S.running || /input|textarea|select/i.test(e.target.tagName)) return;
  if (e.key === 'ArrowRight') { e.preventDefault(); showPhoto(PH.i + 1); }
  if (e.key === 'ArrowLeft') { e.preventDefault(); showPhoto(PH.i - 1); }
});
$('stopBtn').onclick = stop;
$('logBtn').onclick = async () => {
  if (S.mode === 'fix') { const res = await diagnoseNow({ note: S.lastHeard || '' }); appNote(`The user tapped the shutter to diagnose. Result: ${JSON.stringify(res)}. Tell them in one or two short sentences.`); return; }
  const res = await logDefect({ room: S.room, note: '' }, 'button'); appNote(`The user tapped "Log this". Result: ${JSON.stringify(res)}. Say it in one short sentence.`); };
$('reportBtn').onclick = startReport;
$('printBtn').onclick = printable;
$('csvBtn').onclick = csv;
$('logExportBtn').onclick = exportLog;
$('videoFile').onchange = (e) => {
  const f = e.target.files[0]; if (!f) return;
  video.srcObject = null; video.src = URL.createObjectURL(f); video.loop = false;
  start('sample');
};
api('/api/config').then((c) => {
  S.kinds = c.kinds || null;
  let saved = 'flat'; try { saved = localStorage.getItem('defectlah-kind') || 'flat'; } catch (e) {}
  selectKind(saved === 'fix' || S.kinds?.[saved] ? saved : 'flat');
  if (!c.needsPasscode) return;
  $('passWrap').hidden = false;
  try { $('passcode').value = localStorage.getItem('defectlah-passcode') || ''; } catch (e) {}
  $('passcode').onchange = () => { try { localStorage.setItem('defectlah-passcode', $('passcode').value.trim()); } catch (e) {} };
}).catch(() => {});
render();
if (new URLSearchParams(location.search).has('debug')) window.DL = { S, render, renderFix, PH, showPhoto, photoStream };
