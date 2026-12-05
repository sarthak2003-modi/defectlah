// Test harness for the deployed app: replaces the camera with a canvas showing chosen photos
// (from Wikimedia Commons, which allows cross-origin use) and the microphone with silence.
// Paste into the page (opened with ?debug) before pressing start. Talk to Live with HARNESS.say("...").
window.HARNESS = (() => {
  const c = document.createElement('canvas'); c.width = 960; c.height = 720;
  const g = c.getContext('2d');
  let img = null;
  function draw() {
    g.fillStyle = '#6b6b6b'; g.fillRect(0, 0, c.width, c.height);
    if (img) {
      const r = Math.max(c.width / img.width, c.height / img.height);
      const w = img.width * r, h = img.height * r;
      g.drawImage(img, (c.width - w) / 2, (c.height - h) / 2, w, h);
    }
  }
  setInterval(draw, 200); draw();
  function show(url) {
    return new Promise((res, rej) => {
      const i = new Image(); i.crossOrigin = 'anonymous';
      i.onload = () => { img = i; draw(); res(`${i.naturalWidth}x${i.naturalHeight}`); };
      i.onerror = () => rej(new Error('could not load ' + url));
      i.src = url;
    });
  }
  async function commons(q, n = 8) {
    const u = 'https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6&prop=imageinfo&iiprop=url|mime&iiurlwidth=1024&format=json&origin=*'
      + `&gsrlimit=${n}&gsrsearch=${encodeURIComponent(q)}`;
    const j = await (await fetch(u)).json();
    return Object.values(j.query?.pages || {})
      .filter((p) => /jpeg|png/.test(p.imageinfo?.[0]?.mime || ''))
      .map((p) => ({ title: p.title.replace('File:', ''), url: p.imageinfo[0].thumburl }));
  }
  const vstream = c.captureStream(10);
  navigator.mediaDevices.getUserMedia = async () => {
    const ac = new AudioContext(); const src = ac.createConstantSource(); src.offset.value = 0;
    const dest = ac.createMediaStreamDestination(); src.connect(dest); src.start();
    return new MediaStream([...vstream.getVideoTracks(), ...dest.stream.getAudioTracks()]);
  };
  function say(text) {
    DL.S.session.sendClientContent({ turns: [{ role: 'user', parts: [{ text }] }], turnComplete: true });
    return 'sent';
  }
  function state() {
    const S = DL.S;
    return {
      kind: S.kind, mode: S.mode, running: S.running, room: S.room, caption: document.getElementById('caption').textContent,
      defects: S.defects.map(({ photo, ...d }) => d), suggestions: S.suggestions.map(({ photo, ...d }) => d),
      diag: S.diag ? (({ photo, ...d }) => d)(S.diag) : null, booking: S.booking,
      stats: { checked: S.stats.framesChecked, toHydrogen: S.stats.framesToHydrogen, gateMs: S.stats.gateMs, hMs: S.stats.hydrogenMs },
      trace: [...document.querySelectorAll('#trace div')].slice(0, 14).map((d) => d.textContent),
    };
  }
  return { show, commons, say, state, canvas: c };
})();
'harness ready';
