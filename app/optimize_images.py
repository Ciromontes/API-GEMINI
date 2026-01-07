from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

SUPPORTED_EXT = (".png", ".jpg", ".jpeg", ".webp")

@dataclass(frozen=True)
class SourceImage:
    verb: str
    path: Path
    mtime: float

def _infer_verb_from_filename(path: Path) -> str:
    # Expected current naming: verb_YYYYMMDD_HHMMSS_hash.png
    stem = path.stem
    head = stem.split("_", 1)[0].strip().lower()
    head = "".join(ch for ch in head if ch.isalpha())
    return head

def _pick_latest_per_verb(input_dir: Path) -> dict[str, SourceImage]:
    latest: dict[str, SourceImage] = {}

    for name in os.listdir(input_dir):
        src = input_dir / name
        if not src.is_file():
            continue
        if src.suffix.lower() not in SUPPORTED_EXT:
            continue

        verb = _infer_verb_from_filename(src)
        if not verb:
            continue

        mtime = src.stat().st_mtime
        current = latest.get(verb)
        if current is None or mtime > current.mtime:
            latest[verb] = SourceImage(verb=verb, path=src, mtime=mtime)

    return latest

def _resize_to_width(img: Image.Image, width: int) -> Image.Image:
    if width <= 0 or img.width == width:
        return img
    height = int(img.height * (width / float(img.width)))
    return img.resize((width, height), Image.LANCZOS)

def optimize_latest_images(
    input_dir: Path,
    output_dir: Path,
    *,
    width: int,
    quality: int,
    overwrite: bool,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    latest = _pick_latest_per_verb(input_dir)

    ok = 0
    for verb, src in sorted(latest.items()):
        out_path = output_dir / f"{verb.upper()}.webp"
        if out_path.exists() and not overwrite:
            print(f"SKIP (exists): {out_path.name}")
            continue

        with Image.open(src.path) as img:
            img = ImageOps.exif_transpose(img)
            img = _resize_to_width(img, width)

            # Keep alpha if present; otherwise ensure RGB.
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

            # Save without metadata (don't pass exif).
            img.save(out_path, "WEBP", quality=quality, method=6)

        ok += 1
        print(f"OK: {src.path.name} -> {out_path.name}")

    print(f"Done. optimized={ok} output_dir={output_dir}")
    return 0

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Optimize images to WebP named by VERB.webp")
    p.add_argument("--input", default="images", help="Input folder with generated images")
    p.add_argument("--output", default="ImgTerminados", help="Output folder")
    p.add_argument("--width", type=int, default=1280, help="Resize target width (px)")
    p.add_argument("--quality", type=int, default=80, help="WebP quality (0-100)")
    p.add_argument("--no-overwrite", action="store_true", help="Do not overwrite existing VERB.webp")
    args = p.parse_args(argv)

    return optimize_latest_images(
        Path(args.input),
        Path(args.output),
        width=args.width,
        quality=args.quality,
        overwrite=not args.no_overwrite,
    )

if __name__ == "__main__":
    raise SystemExit(main())
