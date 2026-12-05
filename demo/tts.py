"""Gemini TTS (Cloud Text-to-Speech) for the demo: the 60 s architecture voice-over.
Usage: python3 demo/tts.py PROJECT [sg|in]   -> demo/screen/100_arch_vo.wav (and _sg/_in copies)"""
import base64, json, os, subprocess, sys, urllib.request, urllib.error, wave, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SCREEN = os.path.join(HERE, "screen")
MODELS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-tts"]
STYLES = {
    "sg": ("en-US", "Orus", "You are a warm, confident narrator from Singapore. Speak natural Singapore English with a "
           "light, friendly Singaporean accent (not American), clear and upbeat, like a tech demo voice-over. "
           "Brisk pace, about 150 words per minute, short natural pauses between sentences."),
    "in": ("en-IN", "Orus", "You are a warm, confident Indian-English narrator. Clear, upbeat tech demo voice-over, "
           "brisk pace, about 150 words per minute, short natural pauses between sentences."),
}


def spoken_text():
    out, on = [], False
    for line in open(os.path.join(HERE, "arch_script.md"), encoding="utf-8"):
        s = line.strip()
        if s.startswith("## Sources"):
            break
        if s.startswith("**0:"):
            on = True
            continue
        if on and s and not s.startswith(("**", "#")):
            out.append(s)
    return " ".join(out)


def synth(project, model, prompt, text, lang, voice, key):
    print(f"  token... ({model}, {key})", flush=True)
    tok = subprocess.check_output(["gcloud", "auth", "print-access-token"], timeout=30).decode().strip()
    print("  request...", flush=True)
    body = {"input": {"prompt": prompt, "text": text},
            "voice": {"languageCode": lang, "name": voice, key: model},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}}
    req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
                                 data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + tok, "x-goog-user-project": project,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=100) as r:
        return base64.b64decode(json.load(r)["audioContent"])


def ffmpeg():
    f = shutil.which("ffmpeg")
    if f:
        return f
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path):
    with wave.open(path) as w:
        return w.getnframes() / float(w.getframerate())


def main():
    project = sys.argv[1]
    which = sys.argv[2:] or ["sg"]
    text = spoken_text()
    print(f"script: {len(text.split())} words", flush=True)
    os.makedirs(SCREEN, exist_ok=True)
    for v in which:
        lang, voice, prompt = STYLES[v]
        audio, used = None, None
        for model in MODELS:
            for key in ("model_name", "modelName"):
                try:
                    audio = synth(project, model, prompt, text, lang, voice, key)
                    used = f"{model} ({key})"
                    break
                except urllib.error.HTTPError as e:
                    print(f"  {model} {key}: HTTP {e.code} {e.read()[:300]!r}", flush=True)
                except Exception as e:
                    print(f"  {model} {key}: {type(e).__name__} {e}", flush=True)
            if audio:
                break
        if not audio:
            print(f"TTS failed for {v}")
            continue
        raw = os.path.join(SCREEN, f"100_arch_vo_{v}_raw.wav")
        open(raw, "wb").write(audio)
        d = duration(raw)
        out = os.path.join(SCREEN, f"100_arch_vo_{v}.wav")
        tempo = d / 59.0 if d > 59.5 else 1.0
        tempo = min(tempo, 1.25)
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", raw, "-af",
                        f"atempo={tempo:.3f},loudnorm=I=-16:TP=-1.5", "-ar", "48000", out], check=True)
        os.remove(raw)
        print(f"{v}: {used}, raw {d:.1f}s, tempo {tempo:.2f} -> {out}")
        if v == which[0]:
            shutil.copy(out, os.path.join(SCREEN, "100_arch_vo.wav"))


if __name__ == "__main__":
    main()
