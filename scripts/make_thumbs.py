#!/usr/bin/env python3
"""Make small WebP copies of the photos for the cards, the featured cake and the photo strip.

The cards show a photo about 260 px wide, but the photos are 1200-1440 px JPEGs (about 10 MB for the
front page). This writes images/thumbs/<folder>/<name>.webp, at most 640 px wide (sharp on 2x screens),
for every picture in images/recipes, images/instagram and images/videos, plus a 320 px copy of the
banner portrait. The page uses a thumb when there is one and falls back to the full photo when there
isn't, so a missing thumb never breaks anything. The recipe page's big photo stays full size.

Run it after adding or changing pictures (the importer's new photos, a new Instagram shot):
    python3 scripts/make_thumbs.py          # only new or changed pictures
    python3 scripts/make_thumbs.py --all    # redo every thumb
The deploy runs it too, so a picture pushed without its thumb still gets one online.
Needs Pillow (pip install pillow).
"""
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "images"
THUMBS = IMAGES / "thumbs"
FOLDERS = ["recipes", "instagram", "videos"]
WIDTH = 640
EXTRA = {IMAGES / "baker-portrait.webp": (THUMBS / "baker-portrait.webp", 320)}  # banner (164 px) and footer (72 px)


def make(src: Path, dst: Path, width: int, redo: bool) -> bool:
    if not redo and dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return False
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "WEBP", quality=80, method=6)
    return True


def main() -> None:
    redo = "--all" in sys.argv
    jobs = dict(EXTRA)
    for folder in FOLDERS:
        for src in sorted((IMAGES / folder).glob("*")):
            if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                jobs[src] = (THUMBS / folder / (src.stem + ".webp"), WIDTH)
    made = sum(make(src, dst, w, redo) for src, (dst, w) in jobs.items() if src.exists())
    # drop thumbs whose picture is gone
    wanted = {dst for dst, _ in jobs.values()}
    gone = [p for p in THUMBS.rglob("*.webp") if p not in wanted]
    for p in gone:
        p.unlink()
    before = sum(s.stat().st_size for s in jobs if s.exists())
    after = sum(d.stat().st_size for d, _ in jobs.values() if d.exists())
    print(f"{made} thumb(s) written, {len(gone)} removed; {len(jobs)} pictures: {before / 1e6:.1f} MB full size, {after / 1e6:.1f} MB as thumbs")


if __name__ == "__main__":
    main()
