from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class VideoOptimizeError(RuntimeError):
    pass


@dataclass(frozen=True)
class OptimizeOptions:
    ffmpeg: str
    preset: str
    crf: int
    audio_bitrate: str
    faststart: bool
    make_720p: bool
    overwrite: bool


def _find_ffmpeg(explicit: str | None) -> str:
    if explicit:
        return explicit
    exe = shutil.which("ffmpeg")
    return exe or ""


def _run_ffmpeg(args: list[str]) -> None:
    try:
        subprocess.run(args, check=True)
    except FileNotFoundError as e:
        raise VideoOptimizeError("No se encontró ffmpeg. Instálalo y asegúrate de que esté en PATH.") from e
    except subprocess.CalledProcessError as e:
        raise VideoOptimizeError(f"ffmpeg falló con exit code {e.returncode}") from e


def _build_out_path(out_dir: Path, in_path: Path, *, suffix: str = "") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = in_path.stem
    ext = in_path.suffix or ".mp4"
    name = f"{stem}{suffix}{ext}"
    return out_dir / name


def optimize_one(
    in_path: Path,
    out_path: Path,
    *,
    opts: OptimizeOptions,
) -> None:
    if out_path.exists() and not opts.overwrite:
        return

    cmd = [
        opts.ffmpeg,
        "-y" if opts.overwrite else "-n",
        "-i",
        str(in_path),
        # Video: H.264 with CRF quality control
        "-c:v",
        "libx264",
        "-preset",
        opts.preset,
        "-crf",
        str(opts.crf),
        # Audio: AAC at a compact bitrate
        "-c:a",
        "aac",
        "-b:a",
        opts.audio_bitrate,
    ]

    if opts.faststart:
        cmd += ["-movflags", "+faststart"]

    cmd += [str(out_path)]

    _run_ffmpeg(cmd)


def optimize_one_720p(
    in_path: Path,
    out_path: Path,
    *,
    opts: OptimizeOptions,
) -> None:
    if out_path.exists() and not opts.overwrite:
        return

    # Scale to 720x1280-ish (keep aspect ratio). For vertical 9:16 videos, height=1280 is typical.
    # We set height to 1280 and width auto (-2) to keep aspect ratio and divisible by 2.
    vf = "scale=-2:1280"

    cmd = [
        opts.ffmpeg,
        "-y" if opts.overwrite else "-n",
        "-i",
        str(in_path),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        opts.preset,
        "-crf",
        str(opts.crf),
        "-c:a",
        "aac",
        "-b:a",
        opts.audio_bitrate,
    ]

    if opts.faststart:
        cmd += ["-movflags", "+faststart"]

    cmd += [str(out_path)]

    _run_ffmpeg(cmd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optimize MP4 videos using ffmpeg (H.264 + AAC)")
    parser.add_argument("--input", default="videos", help="Input folder with .mp4 files")
    parser.add_argument("--output", default="VidTerminados", help="Output folder for optimized videos")
    parser.add_argument(
        "--ffmpeg",
        default="",
        help="Path to ffmpeg executable (optional). If omitted, uses PATH.",
    )
    parser.add_argument("--preset", default="medium", help="x264 preset: ultrafast..veryslow")
    parser.add_argument("--crf", type=int, default=28, help="x264 CRF (lower=better quality, bigger file)")
    parser.add_argument("--audio-bitrate", default="96k", help="AAC audio bitrate (e.g. 64k, 96k, 128k)")
    parser.add_argument("--no-faststart", action="store_true", help="Disable mp4 faststart")
    parser.add_argument("--make-720p", action="store_true", help="Also generate a 720p version under <output>/720p")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing outputs")

    args = parser.parse_args(argv)

    ffmpeg = _find_ffmpeg(args.ffmpeg)
    if not ffmpeg:
        print(
            "No se encontró ffmpeg en PATH.\n"
            "Instálalo (recomendado) o pasa la ruta con --ffmpeg.\n"
            "En Windows con winget: winget install --id Gyan.FFmpeg -e\n"
        )
        return 2

    in_dir = Path(args.input)
    out_dir = Path(args.output)

    if not in_dir.exists() or not in_dir.is_dir():
        print(f"Input folder not found: {in_dir}")
        return 2

    mp4s = sorted([p for p in in_dir.iterdir() if p.is_file() and p.suffix.lower() == ".mp4"] )
    if not mp4s:
        print(f"No .mp4 files found in: {in_dir}")
        return 2

    opts = OptimizeOptions(
        ffmpeg=ffmpeg,
        preset=str(args.preset),
        crf=int(args.crf),
        audio_bitrate=str(args.audio_bitrate),
        faststart=not bool(args.no_faststart),
        make_720p=bool(args.make_720p),
        overwrite=bool(args.overwrite),
    )

    ok = 0
    skipped = 0
    failed = 0

    for p in mp4s:
        try:
            out_path = _build_out_path(out_dir, p)
            if out_path.exists() and not opts.overwrite:
                skipped += 1
            else:
                optimize_one(p, out_path, opts=opts)
                ok += 1

            if opts.make_720p:
                out_720 = _build_out_path(out_dir / "720p", p, suffix="_720p")
                if out_720.exists() and not opts.overwrite:
                    skipped += 1
                else:
                    optimize_one_720p(p, out_720, opts=opts)
                    ok += 1

            print(f"OK: {p.name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL: {p.name}: {e}")

    print(f"Done. ok={ok} skipped={skipped} failed={failed}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
