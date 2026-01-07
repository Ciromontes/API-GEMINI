from __future__ import annotations

import json
import re
from dataclasses import dataclass


_DASH_SPLIT_RE = re.compile(r"\s*[–-]\s*")
_SAFE_FOLDER_RE = re.compile(r"[^a-z0-9_-]+")


@dataclass(frozen=True)
class PromptItem:
    raw: str
    verb: str
    text: str
    params: dict


def extract_verb(raw_line: str) -> str:
    """Extrae el verbo desde el inicio de una línea tipo: 'Keep – Kept – Kept: ...'."""
    line = (raw_line or "").strip()
    if not line:
        return "_unknown"

    head = _DASH_SPLIT_RE.split(line, maxsplit=1)[0].strip().lower()
    if not head:
        return "_unknown"

    head = _SAFE_FOLDER_RE.sub("_", head).strip("_")
    return head or "_unknown"


def normalize_prompt_text(raw_line: str) -> str:
    return (raw_line or "").strip()


def parse_prompt_line(raw_line: str) -> PromptItem:
    line = (raw_line or "").strip()
    if line.startswith("{"):
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            payload = {}

        prompt = normalize_prompt_text(payload.get("prompt") or line)
        explicit_verb = (payload.get("verb") or "").strip().lower() if isinstance(payload, dict) else ""
        verb = explicit_verb or extract_verb(prompt)
        return PromptItem(raw=raw_line, verb=verb, text=prompt, params=payload if isinstance(payload, dict) else {})

    text = normalize_prompt_text(raw_line)
    verb = extract_verb(text)
    return PromptItem(raw=raw_line, verb=verb, text=text, params={})


def load_prompts_file(path: str) -> list[PromptItem]:
    items: list[PromptItem] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            items.append(parse_prompt_line(line))
    return items
