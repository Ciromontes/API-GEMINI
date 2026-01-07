from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
import requests


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        print("Falta GEMINI_API_KEY en .env (no lo pegues en el chat).")
        return 2

    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    resp = requests.get(url, timeout=60)
    if resp.status_code >= 400:
        print(f"Error {resp.status_code}: {resp.text}")
        return 2

    data = resp.json()
    models = data.get("models")
    if not isinstance(models, list) or not models:
        print("No se encontraron modelos en la respuesta.")
        return 0

    print("Model IDs disponibles (copia el string después de 'models/'):")
    for m in models:
        if not isinstance(m, dict):
            continue
        name = m.get("name")  # ej: 'models/gemini-2.0-flash'
        display_name = m.get("displayName")
        supported_methods = m.get("supportedGenerationMethods")
        if isinstance(name, str) and name.startswith("models/"):
            model_id = name.split("/", 1)[1]
        else:
            model_id = name

        print("-")
        print(f"  id: {model_id}")
        if display_name:
            print(f"  display: {display_name}")
        if supported_methods:
            print(f"  methods: {supported_methods}")

    print("\nLuego pon uno en .env como GEMINI_IMAGE_MODEL=<id> y corre: python -m app.batch --limit 70")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
