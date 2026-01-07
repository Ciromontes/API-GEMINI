from __future__ import annotations

import argparse
import os
import sys
import time

from dotenv import load_dotenv

from app.gemini_client import GeminiImageGenerationError, GeminiRateLimitError, generate_image_png_bytes
from app.prompts import load_prompts_file
from app.storage import build_image_path, write_bytes


def _append_lines(path: str, lines: list[str]) -> None:
    if not path or not lines:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line.rstrip("\n") + "\n")


def _rewrite_lines(path: str, lines: list[str]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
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


def run_batch(
    input_path: str,
    *,
    limit: int,
    retries: int,
    output_dir: str,
    done_file: str,
    update_input: bool,
    skip_done: bool,
) -> int:
    if not os.path.exists(input_path):
        print(f"Input file not found: {input_path}")
        return 2

    # Common pitfall: editing in the editor but not saving, so the file on disk is empty.
    try:
        if os.path.getsize(input_path) == 0:
            print(
                "Input file is empty (0 bytes). If you edited it in VS Code, make sure you saved the file (Ctrl+S) before running the batch."
            )
            return 2
    except OSError:
        # If size can't be read, continue and let the open() raise a clearer error.
        pass

    all_items = load_prompts_file(input_path)
    if not all_items:
        print(f"No prompts found in input file: {input_path}")
        return 2

    done_set = _load_done_set(done_file) if skip_done else set()

    candidates = all_items
    skipped = 0
    if done_set:
        filtered: list = []
        for it in all_items:
            if it.raw.strip() in done_set:
                skipped += 1
                continue
            filtered.append(it)
        candidates = filtered

    to_process = candidates
    if limit > 0:
        to_process = candidates[:limit]

    unprocessed_items = candidates[len(to_process):]

    ok = 0
    failed = 0

    done_lines: list[str] = []
    remaining_lines: list[str] = []

    total = len(to_process)

    for idx, item in enumerate(to_process, start=1):
        attempt = 0
        while True:
            attempt += 1
            try:
                png = generate_image_png_bytes(item.text, payload=item.params)
                out_path = build_image_path(output_dir, item.verb, item.text, ext=".png")
                write_bytes(out_path, png)
                ok += 1
                print(f"[{idx}/{total}] OK -> {out_path}")
                done_lines.append(item.raw)
                break
            except GeminiImageGenerationError as e:
                # Rate limit: prefer server-provided retry_after if present.
                if isinstance(e, GeminiRateLimitError) and attempt <= retries:
                    # If quota is 0, waiting won't fix it; fail fast.
                    if "limit" in str(e) and "limit: 0" in str(e):
                        failed += 1
                        print(f"[{idx}/{total}] FAIL (quota 0): {e}")
                        remaining_lines.append(item.raw)
                        break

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
                remaining_lines.append(item.raw)
                break

    # Append successful prompts to done file.
    if done_file:
        _append_lines(done_file, done_lines)

    # Optionally prune the input file: keep failed + not-yet-processed.
    # Default is NOT to rewrite the input file to avoid VS Code save conflicts.
    if update_input:
        remaining_lines.extend([it.raw for it in unprocessed_items])
        _rewrite_lines(input_path, remaining_lines)

    if skipped:
        print(f"Skipped already done: {skipped}")

    print(f"Done. ok={ok} failed={failed}")
    return 0 if failed == 0 else 2


def main(argv: list[str] | None = None) -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Generate images from prompts file")
    parser.add_argument("--input", default=os.getenv("PROMPTS_FILE") or "data\\prompts.txt")
    parser.add_argument("--limit", type=int, default=int(os.getenv("BATCH_LIMIT") or "70"))
    parser.add_argument("--retries", type=int, default=int(os.getenv("BATCH_RETRIES") or "2"))
    parser.add_argument("--output", default=os.getenv("IMAGE_OUTPUT_DIR") or "images")
    parser.add_argument("--done-file", default=os.getenv("DONE_FILE") or "data\\realizados.txt")
    parser.add_argument(
        "--update-input",
        action="store_true",
        help="Rewrite the input file to remove successful prompts (can cause VS Code 'file is newer' save prompts).",
    )
    parser.add_argument(
        "--no-update-input",
        action="store_true",
        help="(Deprecated) No-op; input is not modified by default now.",
    )
    parser.add_argument(
        "--skip-done",
        action="store_true",
        default=True,
        help="Skip prompts that already exist (exact line match) in done-file. Enabled by default.",
    )
    parser.add_argument(
        "--no-skip-done",
        action="store_true",
        help="Do not skip prompts even if present in done-file.",
    )

    args = parser.parse_args(argv)
    return run_batch(
        args.input,
        limit=args.limit,
        retries=args.retries,
        output_dir=args.output,
        done_file=args.done_file,
        update_input=bool(args.update_input),
        skip_done=bool(args.skip_done) and not bool(args.no_skip_done),
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
