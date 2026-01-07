from __future__ import annotations

import base64
import os
from dataclasses import dataclass
import json
import re

import requests


class GeminiImageGenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeminiRateLimitError(GeminiImageGenerationError):
    retry_after_seconds: int | None = None


@dataclass(frozen=True)
class GeminiConfig:
    api_key: str
    image_endpoint: str


def _build_default_generate_content_endpoint(model: str) -> str:
    model = (model or "").strip()
    if not model:
        return ""
    # Gemini API (AI Studio) base endpoint.
    # NOTE: This is intentionally kept as a simple default. If your org uses a different base,
    # set GEMINI_IMAGE_ENDPOINT explicitly.
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def load_gemini_config_from_env() -> GeminiConfig:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    image_endpoint = (os.getenv("GEMINI_IMAGE_ENDPOINT") or "").strip()
    image_model = (os.getenv("GEMINI_IMAGE_MODEL") or "").strip()

    if not image_endpoint and image_model:
        image_endpoint = _build_default_generate_content_endpoint(image_model)

    if not api_key:
        raise GeminiImageGenerationError(
            "Falta GEMINI_API_KEY en el entorno. Configura .env (no lo subas al repo)."
        )

    if not image_endpoint:
        raise GeminiImageGenerationError(
            "Falta configuración del modelo/endpoint.\n"
            "Configura UNA de estas opciones en .env:\n"
            "  - GEMINI_IMAGE_MODEL=<MODEL_ID>  (recomendado)\n"
            "  - GEMINI_IMAGE_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent\n"
            "Tip: ejecuta 'python -m app.list_models' para ver modelos disponibles."
        )

    return GeminiConfig(api_key=api_key, image_endpoint=image_endpoint)


def generate_image_png_bytes(prompt: str, *, payload: dict | None = None, timeout_seconds: int = 120) -> bytes:
    """Genera una imagen (PNG) a partir de un prompt.

    Importante:
    - Dejamos el endpoint configurable porque en Enterprise/AI Studio puede variar por modelo.
    - Este método espera que el endpoint retorne una imagen o un campo base64.

    Para adaptarlo a tu endpoint real, solo ajusta el parseo de respuesta aquí.
    """

    cfg = load_gemini_config_from_env()

    # Patrón común: key en query string.
    url = cfg.image_endpoint
    if "key=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}key={cfg.api_key}"

    # Payload:
    # - Para Gemini API (generativelanguage ... :generateContent) suele ser contents/parts.
    # - Incluimos responseModalities para pedir salida de IMAGEN.
    # - Si el caller envía 'payload' (por ejemplo tu JSON), lo usamos como fuente de extras,
    #   pero siempre garantizamos que el texto del prompt se envíe.
    extra = payload if isinstance(payload, dict) else {}
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]},
        ],
        "generationConfig": {
            # En Gemini API, esto indica que queremos imagen en la respuesta.
            "responseModalities": ["IMAGE"],
        },
    }

    # Pasamos algunos campos opcionales si existieran (sin garantizar compatibilidad).
    # Si tu endpoint final requiere un schema distinto, ajusta aquí.
    if "generationConfig" in extra and isinstance(extra["generationConfig"], dict):
        payload["generationConfig"].update(extra["generationConfig"])

    resp = requests.post(url, json=payload, timeout=timeout_seconds)
    if resp.status_code >= 400:
        if resp.status_code == 429:
            retry_after = None
            billing_hint = ""
            try:
                data = resp.json()
                # Extract retryDelay like "50s" from error.details.
                details = ((data.get("error") or {}).get("details") or []) if isinstance(data, dict) else []
                if isinstance(details, list):
                    for d in details:
                        if not isinstance(d, dict):
                            continue
                        if d.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                            rd = d.get("retryDelay")
                            if isinstance(rd, str):
                                m = re.match(r"^(\d+)s$", rd.strip())
                                if m:
                                    retry_after = int(m.group(1))

                msg = ((data.get("error") or {}).get("message") or "") if isinstance(data, dict) else ""
                # If free tier limit is 0, retries won't help until billing/quota is configured.
                if "limit: 0" in msg or "limit: 0," in msg:
                    billing_hint = (
                        "\nPista: tu proyecto tiene cuota en 0 para este modelo (free tier). "
                        "En Google AI Studio ve a 'Uso y facturación' → 'Configurar la facturación' "
                        "y vincula un billing account, o ajusta cuotas en la consola."
                    )
                pretty = json.dumps(data, ensure_ascii=False, indent=2)
            except Exception:  # noqa: BLE001
                pretty = resp.text

            raise GeminiRateLimitError(
                f"Error 429 (rate limit / quota): {pretty}{billing_hint}",
                retry_after_seconds=retry_after,
            )

        raise GeminiImageGenerationError(f"Error {resp.status_code}: {resp.text}")

    content_type = (resp.headers.get("content-type") or "").lower()

    # Caso 1: endpoint devuelve directamente image/png
    if "image/png" in content_type:
        return resp.content

    data = resp.json()

    # Caso 2 (Gemini API / generateContent): busca parts[].inlineData / inline_data.
    candidates = data.get("candidates")
    if isinstance(candidates, list) and candidates:
        content = (candidates[0] or {}).get("content") or {}
        parts = content.get("parts")
        if isinstance(parts, list):
            for part in parts:
                if not isinstance(part, dict):
                    continue

                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict):
                    mime = (inline.get("mimeType") or inline.get("mime_type") or "").lower()
                    b64 = inline.get("data")
                    if isinstance(b64, str) and b64.strip():
                        try:
                            raw = base64.b64decode(b64)
                        except Exception as e:  # noqa: BLE001
                            raise GeminiImageGenerationError(f"No se pudo decodificar base64: {e}") from e
                        if "png" in mime or not mime:
                            return raw

    # Caso 3 (genérico): devuelve base64 en algún campo. Intentamos varias formas.
    b64_candidates = [
        data.get("image"),
        data.get("imageBase64"),
        (data.get("data") or {}).get("image"),
        (data.get("result") or {}).get("image"),
    ]

    for cand in b64_candidates:
        if isinstance(cand, str) and cand.strip():
            try:
                return base64.b64decode(cand)
            except Exception as e:  # noqa: BLE001
                raise GeminiImageGenerationError(f"No se pudo decodificar base64: {e}") from e

    raise GeminiImageGenerationError(
        "Respuesta OK pero no encontré bytes de imagen. Ajusta el parseo en app/gemini_client.py según tu endpoint."
    )
