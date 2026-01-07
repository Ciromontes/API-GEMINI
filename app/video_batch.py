from __future__ import annotations

import argparse
import os
import sys
import time

from dotenv import load_dotenv

from app.prompts import load_prompts_file
from app.storage import build_image_path, write_bytes
from app.video_client import (
    GeminiVideoGenerationError,
    GeminiVideoRateLimitError,
    generate_video_bytes,
)


def _append_lines(path: str, lines: list[str]) -> None:
    if not path or not lines:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line.rstrip("\n") + "\n")


def _load_done_set(path: str) -> set[str]:
    if not path or not os.path.exists(path):
        return set()
    done: set[str] = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            done.add(line)
    return done


def _ext_for_mime(mime: str) -> str:
    m = (mime or "").lower().strip()
    if m == "video/webm":
        return ".webm"
    if m == "video/mp4":
        return ".mp4"
    if m.startswith("video/"):
        # Default to mp4 if we don't recognize.
        return ".mp4"
    return ".bin"


def run_batch(
    input_path: str,
    *,
    limit: int,
    retries: int,
    output_dir: str,
    done_file: str,
    skip_done: bool,
    timeout_seconds: int,
) -> int:
    if not os.path.exists(input_path):
        print(f"Input file not found: {input_path}")
        return 2

    try:
        if os.path.getsize(input_path) == 0:
            print(
                "Input file is empty (0 bytes). If you edited it in VS Code, make sure you saved the file (Ctrl+S) before running the batch."
            )
            return 2
    except OSError:
        pass

    all_items = load_prompts_file(input_path)
    if not all_items:
        print(f"No prompts found in input file: {input_path}")
        return 2

    done_set = _load_done_set(done_file) if skip_done else set()

    candidates = all_items
    skipped = 0
    if done_set:
        filtered = []
        for it in all_items:
            if it.raw.strip() in done_set:
                skipped += 1
                continue
            filtered.append(it)
        candidates = filtered

    to_process = candidates
    if limit > 0:
        to_process = candidates[:limit]

    ok = 0
    failed = 0
    done_lines: list[str] = []

    total = len(to_process)

    for idx, item in enumerate(to_process, start=1):
        attempt = 0
        while True:
            attempt += 1
            try:
                video_bytes, mime = generate_video_bytes(
                    item.text,
                    payload=item.params,
                    timeout_seconds=timeout_seconds,
                )
                ext = _ext_for_mime(mime)
                out_path = build_image_path(output_dir, item.verb, item.text, ext=ext)
                write_bytes(out_path, video_bytes)
                ok += 1
                print(f"[{idx}/{total}] OK ({mime}) -> {out_path}")
                done_lines.append(item.raw)
                break
            except GeminiVideoGenerationError as e:
                if isinstance(e, GeminiVideoRateLimitError) and attempt <= retries:
                    wait = e.retry_after_seconds or min(2 ** attempt, 10)
                    print(f"[{idx}/{total}] retry {attempt}/{retries} ({wait}s): {e}")
                    time.sleep(wait)
                    continue

                if attempt <= retries:
                    wait = min(2 ** attempt, 10)
                    print(f"[{idx}/{total}] retry {attempt}/{retries} ({wait}s): {e}")
                    time.sleep(wait)
                    continue

                failed += 1
                print(f"[{idx}/{total}] FAIL: {e}")
                break

    if done_file:
        _append_lines(done_file, done_lines)

    if skipped:
        print(f"Skipped already done: {skipped}")

    print(f"Done. ok={ok} failed={failed}")
    return 0 if failed == 0 else 2


def main(argv: list[str] | None = None) -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Generate videos from prompts file")
    parser.add_argument("--input", default=os.getenv("VIDEO_PROMPTS_FILE") or "data\\video_prompts.jsonl")
    parser.add_argument("--limit", type=int, default=int(os.getenv("VIDEO_BATCH_LIMIT") or "10"))
    parser.add_argument("--retries", type=int, default=int(os.getenv("VIDEO_BATCH_RETRIES") or "1"))
    parser.add_argument("--output", default=os.getenv("VIDEO_OUTPUT_DIR") or "videos")
    parser.add_argument("--done-file", default=os.getenv("VIDEO_DONE_FILE") or "data\\realizados_video.txt")
    parser.add_argument(
        "--no-skip-done",
        action="store_true",
        help="Do not skip prompts even if present in done-file.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(os.getenv("VIDEO_TIMEOUT_SECONDS") or "600"),
        help="HTTP timeout in seconds (video can be slower).",
    )

    args = parser.parse_args(argv)

    return run_batch(
        args.input,
        limit=args.limit,
        retries=args.retries,
        output_dir=args.output,
        done_file=args.done_file,
        skip_done=not bool(args.no_skip_done),
        timeout_seconds=int(args.timeout),
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
