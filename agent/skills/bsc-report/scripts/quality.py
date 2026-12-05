"""Score each defect photo: sharpness, brightness and an average hash."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

LAPLACE = ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128)


def ahash(img: Image.Image) -> str:
    small = img.convert("L").resize((8, 8))
    px = list(small.getdata())
    avg = sum(px) / len(px)
    return "".join("1" if p > avg else "0" for p in px)


def main(in_dir: str, out_path: str) -> None:
    defects = json.loads((Path(in_dir) / "defects.json").read_text())["defects"]
    scores = {}
    for d in defects:
        p = Path(in_dir) / "photos" / f"{d['id']}.jpg"
        if not p.exists():
            scores[str(d["id"])] = {"missing": True}
            continue
        img = Image.open(p).convert("L")
        img.thumbnail((768, 768))
        sharp = ImageStat.Stat(img.filter(LAPLACE)).var[0]
        bright = ImageStat.Stat(img).mean[0]
        scores[str(d["id"])] = {"sharpness": round(sharp, 1), "brightness": round(bright, 1), "hash": ahash(img)}
    Path(out_path).write_text(json.dumps(scores, indent=2))
    print(json.dumps(scores))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
