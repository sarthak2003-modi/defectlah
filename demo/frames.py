"""Extract the Omni story stills that act as the app's camera in the voiced recordings.

demo/screen/frames/{wall,crack,chip,sealant,tap}.jpg, 1280 px wide. crack/chip/sealant/tap use the frame
the highlight step picked (demo/out/highlight/<id>.json "t"); wall is a frame from 020_living.
Copies (plus wall candidates) also go to demo/out/frames/ so they can be eyeballed on the web preview.
"""
import json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_video import CLIPS, HERE, HL, OUT, ffmpeg_bin, info  # noqa: E402

ff = ffmpeg_bin()
DST = os.path.join(HERE, "screen", "frames")
VIEW = os.path.join(OUT, "frames")
os.makedirs(DST, exist_ok=True)
os.makedirs(VIEW, exist_ok=True)


def grab(clip, t, dst, crop=""):
    subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", clip, "-frames:v", "1",
                    "-vf", crop + "scale=1280:-2", "-q:v", "2", dst], check=True)


# 020_living always has the couple in it; the clean-wall decoy is the empty sunlit wall to their right.
WALL_AT = float(os.environ.get("WALL_AT", "0.1"))
WALL_CROP = "crop=iw*0.42:ih:iw*0.44:0,"
TAP_AT = os.environ.get("TAP_AT")
for name, sid in [("wall", "020_living"), ("crack", "030_crack"), ("chip", "050_bathroom"),
                  ("sealant", "060_window"), ("tap", "075_tap")]:
    clip = os.path.join(CLIPS, sid + ".mp4")
    if not os.path.exists(clip):
        print(f"{name}: missing {clip}")
        continue
    dur = info(ff, clip)["duration"]
    hl = os.path.join(HL, sid + ".json")
    if name in ("wall", "tap"):
        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            grab(clip, dur * f, os.path.join(VIEW, f"{name}_{int(f * 100)}.jpg"))
    if name == "wall":
        t = dur * WALL_AT
    elif name == "tap" and TAP_AT:
        t = dur * float(TAP_AT)
    else:
        t = json.load(open(hl))["t"] if os.path.exists(hl) else dur * 0.8
    out = os.path.join(DST, name + ".jpg")
    grab(clip, t, out, WALL_CROP if name == "wall" else "")
    shutil.copy(out, os.path.join(VIEW, name + ".jpg"))
    print(f"{name}: {sid} t={t:.2f}s of {dur:.1f}s -> {out}")
print("FRAMES-DONE")
