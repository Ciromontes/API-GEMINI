from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request

from app.gemini_client import GeminiImageGenerationError, generate_image_png_bytes
from app.prompts import extract_verb
from app.storage import build_image_path, write_bytes


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)

    @app.post("/generate")
    def generate():
        payload = request.get_json(silent=True) or {}
        prompt = (payload.get("prompt") or "").strip()
        verb = (payload.get("verb") or "").strip().lower()

        if not prompt:
            return jsonify({"ok": False, "error": "prompt is required"}), 400

        if not verb:
            verb = extract_verb(prompt)

        out_base = (os.getenv("IMAGE_OUTPUT_DIR") or "images").strip() or "images"

        try:
            png = generate_image_png_bytes(prompt, payload=payload)
            out_path = build_image_path(out_base, verb, prompt, ext=".png")
            write_bytes(out_path, png)
            return jsonify({"ok": True, "verb": verb, "imagePath": out_path})
        except GeminiImageGenerationError as e:
            return jsonify({"ok": False, "error": str(e)}), 502

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="127.0.0.1", port=5000, debug=True)
