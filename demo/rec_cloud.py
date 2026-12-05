"""Record voiced DefectLah demo clips headlessly in Cloud Shell.

Gemini TTS lines are played into the app's microphone, so Gemini 4 Live really hears them and answers;
its voice and the injected lines are recorded together with the screen. The camera shows stills taken
from the Omni story clips, so the app shows the same crack the viewer has just seen.

Usage: python3 demo/rec_cloud.py [clip ...]     clips: 025_start 035_log 055_scan 080_fix (default: all, run in parallel)
"""
import base64, glob, json, logging, os, subprocess, sys, tempfile, time
from multiprocessing import Process
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
SCREEN = ROOT / "screen"
OUT = ROOT / "out" / "rec"
APP = os.environ.get("APP_URL", "https://defectlah-iut24lonza-as.a.run.app")
VIEW = {"width": 430, "height": 932}
REC_SIZE = {"width": 860, "height": 1864}
ARGS = ["--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream", "--no-sandbox"]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(processName)s %(message)s",
                    handlers=[logging.StreamHandler(sys.stdout)])
log = logging.getLogger("rec")

INIT = r"""
(() => {
  if (window.__recInit) return; window.__recInit = true;
  const recCtx = new AudioContext({ sampleRate: 48000 });
  const recDest = recCtx.createMediaStreamDestination();
  const bus = recCtx.createGain(); bus.connect(recDest);
  window.__recCtx = recCtx;
  // camera canvas
  const cv = document.createElement('canvas'); cv.width = 960; cv.height = 1280;
  const g = cv.getContext('2d'); let img = null;
  function draw() {
    g.fillStyle = '#555'; g.fillRect(0, 0, cv.width, cv.height);
    if (img) { const r = Math.max(cv.width / img.width, cv.height / img.height); const w = img.width * r, h = img.height * r;
      g.drawImage(img, (cv.width - w) / 2, (cv.height - h) / 2, w, h); }
  }
  setInterval(draw, 200); draw();
  window.__setFrame = (url) => new Promise((res) => { const i = new Image(); i.onload = () => { img = i; draw(); res(true); }; i.onerror = () => res(false); i.src = url; });
  // mic: whatever __speak plays goes into the current mic destination (and into the recording)
  let micDest = recCtx.createMediaStreamDestination();
  const md = navigator.mediaDevices || (navigator.mediaDevices = {});
  md.getUserMedia = async (c) => {
    micDest = recCtx.createMediaStreamDestination();
    const tracks = [...micDest.stream.getAudioTracks()];
    if (c && c.video) tracks.unshift(...cv.captureStream(10).getVideoTracks());
    try { await recCtx.resume(); } catch (e) {}
    return new MediaStream(tracks);
  };
  // bubble
  function bubble(text) {
    let b = document.getElementById('__youBubble');
    if (!b) {
      b = document.createElement('div'); b.id = '__youBubble';
      b.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:170px;z-index:99999;max-width:86%;' +
        'background:rgba(16,24,40,.92);color:#fff;border:2px solid #4f9dff;border-radius:18px;padding:10px 16px;' +
        'font:600 17px/1.3 Archivo,system-ui,sans-serif;box-shadow:0 6px 18px rgba(0,0,0,.35);transition:opacity .4s;opacity:0;pointer-events:none';
      document.body.appendChild(b);
    }
    b.innerHTML = '<span style="display:inline-block;background:#4f9dff;color:#0b1730;border-radius:8px;padding:1px 8px;margin-right:8px;font-weight:800">You</span>' +
      String(text).replace(/[&<>]/g, (x) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[x]));
    b.style.opacity = '1'; clearTimeout(window.__bt); window.__bt = setTimeout(() => { b.style.opacity = '0'; }, 4000);
  }
  window.__bubble = bubble;
  window.__speak = async (b64, text, showBubble = true) => {
    try { await recCtx.resume(); } catch (e) {}
    const bin = atob(b64); const u8 = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    const buf = await recCtx.decodeAudioData(u8.buffer);
    const src = recCtx.createBufferSource(); src.buffer = buf;
    src.connect(micDest); src.connect(bus);
    if (text && showBubble) bubble(text);
    return new Promise((res) => { src.onended = () => res(buf.duration); src.start(); });
  };
  // record everything played to any AudioContext destination (Gemini's voice)
  const orig = AudioNode.prototype.connect;
  const tapped = new Map();
  AudioNode.prototype.connect = function (target, ...rest) {
    const r = orig.call(this, target, ...rest);
    try {
      if (target && target === this.context.destination && this.context !== recCtx) {
        let tap = tapped.get(this.context);
        if (!tap) {
          tap = this.context.createMediaStreamDestination(); tapped.set(this.context, tap);
          const s = recCtx.createMediaStreamSource(tap.stream); orig.call(s, bus);
        }
        orig.call(this, tap);
      }
    } catch (e) {}
    return r;
  };
  const chunks = []; let rec = null;
  window.__startRec = () => { rec = new MediaRecorder(recDest.stream, { mimeType: 'audio/webm;codecs=opus' });
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); }; rec.start(500); window.__recStart = Date.now(); return window.__recStart; };
  window.__stopRec = () => new Promise((res) => {
    if (!rec) return res('');
    rec.onstop = async () => { const b = new Blob(chunks, { type: 'audio/webm' }); const ab = await b.arrayBuffer();
      const u8 = new Uint8Array(ab); let s = ''; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
      res(btoa(s)); };
    rec.stop();
  });
})();
"""


SUFFIX = os.environ.get("SUFFIX", "")  # e.g. SUFFIX=_v2 to re-record next to an existing clip


def find_line(*keys):
    files = [f for f in glob.glob(str(SCREEN / "lines" / "*.wav")) if not f.endswith("_16k.wav")]
    files += glob.glob(str(SCREEN / "lines" / "*_16k.wav"))
    for k in keys:
        for f in files:
            if k in Path(f).stem.lower():
                return f
    return None


def b64file(p):
    return base64.b64encode(Path(p).read_bytes()).decode()


def frame_url(name):
    for ext in ("jpg", "jpeg", "png"):
        p = SCREEN / "frames" / f"{name}.{ext}"
        if p.exists():
            mime = "image/png" if ext == "png" else "image/jpeg"
            return f"data:{mime};base64,{b64file(p)}"
    log.warning("frame %s missing", name)
    return None


class Phone:
    """One recorded browser context (a phone)."""

    def __init__(self, pw, tag):
        self.tag = tag
        self.dir = Path(tempfile.mkdtemp(prefix=f"rec_{tag}_"))
        self.browser = pw.chromium.launch(headless=True, args=ARGS)
        self.ctx = self.browser.new_context(viewport=VIEW, device_scale_factor=2, record_video_dir=str(self.dir),
                                            record_video_size=REC_SIZE, permissions=["microphone", "camera"])
        self.ctx.add_init_script(INIT)
        self.t_video = time.time() * 1000
        self.page = self.ctx.new_page()
        self.marks = {}
        self.tools = []
        self.page.on("console", lambda m: None)

    def open(self, url):
        self.page.goto(url, wait_until="domcontentloaded")
        self.page.wait_for_timeout(1500)
        self.t_rec = self.page.evaluate("window.__startRec()")

    def mark(self, name):
        self.marks[name] = (time.time() * 1000 - self.t_video) / 1000
        log.info("[%s] mark %s at %.1fs", self.tag, name, self.marks[name])

    def frame(self, name):
        url = frame_url(name)
        if url:
            self.page.evaluate("(u) => window.__setFrame(u)", url)

    def say(self, path, text):
        if not path:
            log.warning("[%s] no audio for %r; showing bubble only", self.tag, text)
            self.page.evaluate("(t) => window.__bubble(t)", text)
            self.page.wait_for_timeout(2500)
            return
        d = self.page.evaluate("([b, t]) => window.__speak(b, t)", [b64file(path), text])
        log.info("[%s] said %r (%.1fs)", self.tag, text, d or 0)

    def js(self, expr, arg=None):
        return self.page.evaluate(expr, arg) if arg is not None else self.page.evaluate(expr)

    def wait(self, expr, timeout_s, every=0.5):
        end = time.time() + timeout_s
        while time.time() < end:
            try:
                if self.page.evaluate(expr):
                    return True
            except Exception:
                pass
            self.page.wait_for_timeout(int(every * 1000))
        return False

    def caption(self, sel="#caption"):
        try:
            return self.page.inner_text(sel)
        except Exception:
            return ""

    def wait_caption_change(self, before, timeout_s, sel="#caption"):
        end = time.time() + timeout_s
        while time.time() < end:
            c = self.caption(sel)
            if c and c != before:
                self.page.wait_for_timeout(2500)
                return True
            self.page.wait_for_timeout(400)
        return False

    def trace(self):
        try:
            return self.page.evaluate("[...document.querySelectorAll('#trace div')].map(d => d.textContent)")
        except Exception:
            return []

    def finish(self, out_name):
        audio_b64 = ""
        try:
            audio_b64 = self.page.evaluate("window.__stopRec()")
        except Exception as e:
            log.warning("[%s] stopRec failed: %s", self.tag, e)
        try:
            self.tools = [t for t in self.trace() if "Live called" in t]
        except Exception:
            pass
        video = self.page.video.path() if self.page.video else None
        self.ctx.close()
        self.browser.close()
        vfile = Path(video) if video else None
        afile = self.dir / "audio.webm"
        if audio_b64:
            afile.write_bytes(base64.b64decode(audio_b64))
        offset = max(0.0, (self.t_rec - self.t_video) / 1000) if audio_b64 else 0
        out = OUT / f"{out_name}_full.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(vfile)]
        if audio_b64:
            cmd += ["-itsoffset", f"{offset:.3f}", "-i", str(afile), "-map", "0:v", "-map", "1:a",
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "128k"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30", str(out)]
        subprocess.run(cmd, check=True)
        log.info("[%s] full recording %s (audio offset %.2fs)", self.tag, out, offset)
        return out


def cut(src, dst, start, end):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, start):.2f}", "-to", f"{end:.2f}", "-i", str(src),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    str(dst)], check=True)


def duration(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def start_session(ph, kind, frame):
    ph.open(f"{APP}/?debug")
    ph.wait("typeof DL === 'object'", 15)
    ph.page.click(f".tabs [data-kind={kind}]")
    ph.frame(frame)
    ph.page.wait_for_timeout(500)
    ph.page.click("#startBtn")
    ok = ph.wait("DL.S.running && !!DL.S.session", 25)
    log.info("[%s] Live session %s", ph.tag, "up" if ok else "NOT up")
    return ok


def clip_start(pw):
    ph = Phone(pw, "025")
    if not start_session(ph, "flat", "wall"):
        raise RuntimeError("Live did not start")
    ph.mark("s")
    before = ph.caption()
    ph.wait_caption_change(before, 15)
    ph.page.wait_for_timeout(3000)
    ph.mark("e")
    full = ph.finish("025_start")
    cut(full, SCREEN / "025_start.mp4", ph.marks["s"] - 1.0, ph.marks["e"])
    return ph.tools


def clip_log(pw):
    ph = Phone(pw, "035")
    if not start_session(ph, "flat", "crack"):
        raise RuntimeError("Live did not start")
    ph.page.wait_for_timeout(5000)  # let the greeting finish
    ph.mark("s")
    ph.say(find_line("master_bathroom", "bathroom"), "Okay, we're in the master bathroom now.")
    ph.wait("!!DL.S.room", 8)
    ph.page.wait_for_timeout(1500)
    ph.say(find_line("crack"), "This one ah, got crack here.")
    if not ph.wait("DL.S.defects.some(d => d.status === 'checking' || d.status === 'logged')", 12):
        log.info("[035] Live did not call log_defect in 12 s; tapping the shutter")
        ph.page.click("#logBtn")
    ph.wait("DL.S.defects.some(d => d.status === 'logged')", 25)
    before = ph.caption()
    ph.wait_caption_change(before, 10)
    ph.page.wait_for_timeout(2000)
    ph.mark("e")
    full = ph.finish("035_log")
    cut(full, SCREEN / "035_log.mp4", ph.marks["s"] - 0.5, ph.marks["e"])
    return ph.tools


def clip_scan(pw):
    ph = Phone(pw, "055")
    if not start_session(ph, "flat", "chip"):
        raise RuntimeError("Live did not start")
    ph.page.wait_for_timeout(4000)
    ph.mark("s")
    got = ph.wait("DL.S.suggestions.length > 0", 40, every=1)
    if got:
        before = ph.caption()
        ph.wait_caption_change(before, 15)
        ph.say(find_line("log_it", "yes_log"), "Yes, log it.")
        ph.wait("DL.S.defects.some(d => d.status === 'logged')", 15)
    else:
        log.info("[055] no scan suggestion in 40 s; tapping the shutter")
        ph.page.click("#logBtn")
        ph.wait("DL.S.defects.some(d => d.status === 'logged')", 25)
    ph.page.wait_for_timeout(3000)
    ph.mark("e")
    full = ph.finish("055_scan")
    cut(full, SCREEN / "055_scan.mp4", max(ph.marks["s"], ph.marks["e"] - 40), ph.marks["e"])
    return ph.tools


def clip_fix(pw):
    own = Phone(pw, "080o")
    if not start_session(own, "fix", "tap"):
        raise RuntimeError("Live did not start")
    own.page.wait_for_timeout(4500)
    own.mark("s")
    own.say(find_line("tap"), "My kitchen tap keeps dripping leh.")
    if not own.wait("!!DL.S.diag && !DL.S.diagBusy", 20):
        log.info("[080] no diagnose call; tapping the shutter")
        own.page.click("#logBtn")
        own.wait("!!DL.S.diag && !DL.S.diagBusy", 25)
    before = own.caption()
    own.wait_caption_change(before, 12)
    own.say(find_line("book"), "Can book a plumber for me? I'm Sarthak, Punggol, free Saturday morning.")
    asked = own.wait("/number/i.test(document.getElementById('caption').textContent) || !!DL.S.booking", 15)
    own.say(find_line("number"), "His number is 9123 4567.")
    if not own.wait("!!(DL.S.booking && DL.S.booking.link)", 20):
        log.info("[080] no book_pro call; using the booking form")
        try:
            own.page.click("#bookOpen")
            own.page.fill("#bookForm input[name=owner_name]", "Sarthak")
            own.page.fill("#bookForm input[name=area]", "Punggol")
            own.page.fill("#bookForm input[name=availability]", "Saturday morning")
            own.page.click("#bookForm button")
        except Exception as e:
            log.warning("[080] form fallback failed: %s", e)
        own.wait("!!(DL.S.booking && DL.S.booking.link)", 15)
    link = own.js("DL.S.booking && DL.S.booking.link")
    if not link:
        raise RuntimeError("no booking link")
    link = link.replace("http://", "https://")
    own.page.wait_for_timeout(2000)
    pro = Phone(pw, "080p")
    pro.open(link)
    pro.wait("!document.getElementById('answerBtn').disabled", 15)
    pro.page.wait_for_timeout(2500)  # let the ringing screen show
    pro.mark("ring")
    pro.page.click("#answerBtn")
    pro.wait("!!document.getElementById('cap').textContent.trim()", 20)
    # wait for the agent's intro and job description to finish (caption stops changing)
    last, stable = "", 0
    for _ in range(40):
        c = pro.caption("#cap")
        stable = stable + 1 if c == last else 0
        last = c
        if stable >= 5 and c:
            break
        pro.page.wait_for_timeout(500)
    pro.say(find_line("plumber_reply", "plumber_hello", "hello"), "Hello, I can come Saturday 10am, sixty dollars to inspect. I'm Ah Seng, 9123 4567.")
    pro.wait("!document.getElementById('state').hidden", 35, every=1)
    # owner side: Live announces the proposal, owner confirms
    own.wait("DL.S.booking && DL.S.booking.status === 'proposed'", 20)
    before = own.caption()
    own.wait_caption_change(before, 15)
    own.say(find_line("confirm"), "Yes, confirm.")
    if not own.wait("DL.S.booking && DL.S.booking.status === 'confirmed'", 15):
        try:
            own.page.click("#bkYes")
        except Exception:
            pass
        own.wait("DL.S.booking && DL.S.booking.status === 'confirmed'", 10)
    pro.wait("/Confirmed/i.test(document.getElementById('state').textContent)", 12)
    own.page.wait_for_timeout(2500)
    pro.page.wait_for_timeout(500)
    own.mark("e")
    pro.mark("e")
    t_pro_start = (pro.t_video - own.t_video) / 1000  # pro video starts this many s after owner video
    own_full = own.finish(f"080_owner{SUFFIX}")
    pro_full = pro.finish(f"080_plumber{SUFFIX}")
    # side by side: owner left, plumber right (plumber delayed to its real start time), both audios mixed
    s, e = own.marks["s"] - 0.5, own.marks["e"]
    out = SCREEN / f"080_fix{SUFFIX}.mp4"
    fc = (
        f"[0:v]scale=-2:1000,pad=960:1080:(ow-iw)/2:60:color=#101828[l];"
        f"[1:v]tpad=start_duration={t_pro_start:.2f}:start_mode=clone,scale=-2:1000,pad=960:1080:(ow-iw)/2:60:color=#101828[r];"
        f"[l][r]hstack=inputs=2,drawtext=text='Owner':x=440:y=18:fontsize=34:fontcolor=white,"
        f"drawtext=text='Plumber':x=1390:y=18:fontsize=34:fontcolor=white[v];"
        f"[1:a]adelay={int(t_pro_start * 1000)}|{int(t_pro_start * 1000)}[pa];[0:a][pa]amix=inputs=2:duration=longest:normalize=0[a]"
    )
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(own_full), "-i", str(pro_full), "-filter_complex", fc,
                    "-map", "[v]", "-map", "[a]", "-ss", f"{max(0, s):.2f}", "-to", f"{e:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "128k", str(out)], check=True)
    return own.tools + pro.tools


CLIPS = {"025_start": clip_start, "035_log": clip_log, "055_scan": clip_scan, "080_fix": clip_fix}


def run_one(name):
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"clip": name, "ok": False, "tools": [], "duration": 0.0, "tries": 0}
    for attempt in (1, 2):
        result["tries"] = attempt
        try:
            with sync_playwright() as pw:
                result["tools"] = CLIPS[name](pw)
            out = SCREEN / f"{name}{SUFFIX}.mp4"
            result["duration"] = duration(out)
            result["ok"] = result["duration"] > 2
            if result["ok"]:
                break
        except Exception as e:
            log.exception("[%s] attempt %d failed: %s", name, attempt, e)
    (OUT / f"{name}{SUFFIX}.json").write_text(json.dumps(result, indent=2))
    log.info("[%s] %s", name, "OK" if result["ok"] else "FAILED")


def main():
    names = [a for a in sys.argv[1:] if a in CLIPS] or list(CLIPS)
    missing = [n for n in ("crack", "chip", "tap", "wall") if not any((SCREEN / "frames").glob(f"{n}.*"))]
    if missing:
        log.warning("missing camera frames: %s (those clips will show a grey camera)", missing)
    log.info("lines found: %s", sorted(Path(f).name for f in glob.glob(str(SCREEN / "lines" / "*.wav"))))
    procs = [Process(target=run_one, args=(n,), name=n) for n in names]
    for p in procs:
        p.start()
        time.sleep(2)  # stagger Live token requests
    for p in procs:
        p.join()
    print("\nclip        ok    dur(s)  tries  tool calls")
    for n in names:
        try:
            r = json.loads((OUT / f"{n}.json").read_text())
        except Exception:
            r = {"ok": False, "duration": 0, "tries": 0, "tools": []}
        print(f"{n:<11} {str(r['ok']):<5} {r['duration']:>6.1f}  {r['tries']:>5}  {len(r['tools'])}")
        for t in r["tools"][:8]:
            print("            ", t[:110])


if __name__ == "__main__":
    main()
