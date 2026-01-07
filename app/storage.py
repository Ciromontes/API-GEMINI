from __future__ import annotations

import hashlib
import os
from datetime import datetime


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _safe_filename_piece(value: str) -> str:
    value = "".join(ch.lower() for ch in (value or "") if ch.isalnum() or ch in ("_", "-"))
    return value or "item"


def build_image_path(base_dir: str, verb: str, prompt_text: str, ext: str = ".png") -> str:
    # Guardar todo en una sola carpeta (base_dir) para simplificar.
    out_dir = base_dir
    ensure_dir(out_dir)

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    h = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:8]
    verb_tag = _safe_filename_piece(verb)
    filename = f"{verb_tag}_{ts}_{h}{ext}"
    return os.path.join(out_dir, filename)


def write_bytes(path: str, content: bytes) -> None:
    ensure_dir(os.path.dirname(path))
    with open(path, "wb") as f:
        f.write(content)
