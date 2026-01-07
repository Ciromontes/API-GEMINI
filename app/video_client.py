from __future__ import annotations

import base64
import json
import os
import re
import time
from dataclasses import dataclass

import requests

from app.vertex_auth import VertexAuthError, get_vertex_access_token


class GeminiVideoGenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeminiVideoRateLimitError(GeminiVideoGenerationError):
    retry_after_seconds: int | None = None


@dataclass(frozen=True)
class VideoConfig:
    auth: str  # 'vertex' | 'api_key'
    endpoint: str
    api_key: str | None = None


def load_video_config_from_env() -> VideoConfig:
    endpoint = (os.getenv("GEMINI_VIDEO_ENDPOINT") or "").strip()
    auth = (os.getenv("GEMINI_VIDEO_AUTH") or "").strip().lower()
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip() or None

    if not endpoint:
        raise GeminiVideoGenerationError(
            "Falta GEMINI_VIDEO_ENDPOINT en el entorno (.env).\n"
            "Este flujo de vídeo es separado del de imágenes: define un endpoint real de vídeo aquí."
        )

    if not auth:
        auth = "api_key" if api_key else "vertex"

    if auth not in {"vertex", "api_key"}:
        raise GeminiVideoGenerationError(
            "GEMINI_VIDEO_AUTH inválido. Usa 'vertex' o 'api_key'."
        )

    if auth == "api_key" and not api_key:
        raise GeminiVideoGenerationError(
            "Para GEMINI_VIDEO_AUTH=api_key necesitas GEMINI_API_KEY en .env"
        )

    return VideoConfig(auth=auth, endpoint=endpoint, api_key=api_key)


def _maybe_extract_retry_after_seconds(error_json: object) -> int | None:
    try:
        if not isinstance(error_json, dict):
            return None
        details = ((error_json.get("error") or {}).get("details") or [])
        if not isinstance(details, list):
            return None
        for d in details:
            if not isinstance(d, dict):
                continue
            if d.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                rd = d.get("retryDelay")
                if isinstance(rd, str):
                    m = re.match(r"^(\d+)s$", rd.strip())
                    if m:
                        return int(m.group(1))
    except Exception:  # noqa: BLE001
        return None
    return None


def _looks_like_base64(value: str) -> bool:
    v = (value or "").strip()
    if len(v) < 200:
        return False
    # Base64 is often padded, but not always.
    if not re.fullmatch(r"[A-Za-z0-9+/=\n\r]+", v):
        return False
    return True


def _extract_base64_video_bytes(video_entry: dict) -> bytes | None:
    # Common key names we try first.
    for k in ("bytesBase64Encoded", "videoBase64", "data", "bytes", "content"):
        v = video_entry.get(k)
        if isinstance(v, str) and _looks_like_base64(v):
            try:
                return base64.b64decode(v)
            except Exception:  # noqa: BLE001
                pass

    # Fallback: scan any string field that looks like base64.
    for v in video_entry.values():
        if isinstance(v, str) and _looks_like_base64(v):
            try:
                return base64.b64decode(v)
            except Exception:  # noqa: BLE001
                continue

    return None


def _is_vertex_veo_long_running_endpoint(url: str) -> bool:
    u = (url or "").lower()
    return "aiplatform.googleapis.com" in u and u.rstrip().endswith(":predictlongrunning")


def _build_veo_fetch_operation_endpoint(predict_long_running_url: str) -> str:
    # Official doc pattern replaces :predictLongRunning with :fetchPredictOperation.
    if not predict_long_running_url:
        return ""
    if predict_long_running_url.endswith(":predictLongRunning"):
        return predict_long_running_url[: -len(":predictLongRunning")] + ":fetchPredictOperation"
    if predict_long_running_url.lower().endswith(":predictlongrunning"):
        return predict_long_running_url[: -len(":predictlongrunning")] + ":fetchPredictOperation"
    return ""


def _normalize_veo_parameters(params: dict) -> dict:
    """Normalize/validate Veo parameters.

    Veo video generation uses string enums for some fields:
    - resolution: '720p' (default) or '1080p'
    - aspectRatio: '16:9' (default) or '9:16'

    Users often try passing WxH like '720x1280'. We map that to the closest
    supported values when possible.
    """

    if not isinstance(params, dict):
        return {}

    out = dict(params)

    # Map common WxH strings to supported resolution/aspectRatio.
    res = out.get("resolution")
    if isinstance(res, str):
        s = res.strip().lower().replace(" ", "")
        m = re.match(r"^(\d+)x(\d+)$", s)
        if m:
            w = int(m.group(1))
            h = int(m.group(2))
            dims = {w, h}
            if dims == {720, 1280}:
                out["resolution"] = "720p"
                out.setdefault("aspectRatio", "9:16" if h > w else "16:9")
            elif dims == {1080, 1920}:
                out["resolution"] = "1080p"
                out.setdefault("aspectRatio", "9:16" if h > w else "16:9")

    # Validate enums (fail fast with a friendly message).
    aspect = out.get("aspectRatio")
    if isinstance(aspect, str):
        a = aspect.strip()
        if a not in {"16:9", "9:16"}:
            raise GeminiVideoGenerationError(
                "Invalid aspectRatio. Valores aceptados: '16:9' o '9:16'."
            )

    res2 = out.get("resolution")
    if isinstance(res2, str):
        r = res2.strip().lower()
        if r in {"720", "720p"}:
            out["resolution"] = "720p"
        elif r in {"1080", "1080p"}:
            out["resolution"] = "1080p"
        elif r:
            raise GeminiVideoGenerationError(
                "Invalid resolution. Para Veo 3 usa '720p' o '1080p' (no '720x1280')."
            )

    return out


def _veo_predict_long_running(
    *,
    url: str,
    headers: dict[str, str],
    prompt: str,
    extra_params: dict,
    timeout_seconds: int,
) -> str:
    # Veo uses instances/parameters schema.
    body: dict = {
        "instances": [{"prompt": prompt}],
    }

    if extra_params:
        body["parameters"] = dict(extra_params)

    resp = requests.post(url, json=body, headers=headers, timeout=timeout_seconds)
    if resp.status_code >= 400:
        raise GeminiVideoGenerationError(f"Error {resp.status_code}: {resp.text}")

    data = resp.json()
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise GeminiVideoGenerationError(
            f"Respuesta inesperada en predictLongRunning (faltó 'name'). Respuesta: {json.dumps(data, ensure_ascii=False)}"
        )

    return name.strip()


def _veo_fetch_predict_operation(
    *,
    url: str,
    headers: dict[str, str],
    operation_name: str,
    timeout_seconds: int,
) -> dict:
    body = {"operationName": operation_name}
    resp = requests.post(url, json=body, headers=headers, timeout=timeout_seconds)
    if resp.status_code >= 400:
        raise GeminiVideoGenerationError(f"Error {resp.status_code}: {resp.text}")
    data = resp.json()
    if not isinstance(data, dict):
        raise GeminiVideoGenerationError(f"Respuesta inesperada al consultar operación: {resp.text}")
    return data


def generate_video_bytes(
    prompt: str,
    *,
    payload: dict | None = None,
    timeout_seconds: int = 600,
) -> tuple[bytes, str]:
    """Generate a video and return (bytes, mime_type).

    Notes:
    - This is intentionally endpoint-schema-agnostic. You must set GEMINI_VIDEO_ENDPOINT.
    - For Vertex endpoints, we attach Authorization: Bearer <token> via ADC.
    - For API key endpoints, we append ?key=... like the image flow.

    The response parsing supports:
    - direct video/* bytes
    - JSON response with candidates[0].content.parts[].inlineData containing base64 video
    """

    cfg = load_video_config_from_env()

    headers: dict[str, str] = {}
    url = cfg.endpoint

    if cfg.auth == "api_key":
        if "key=" not in url:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}key={cfg.api_key}"
    else:
        try:
            token = get_vertex_access_token().token
        except VertexAuthError as e:
            raise GeminiVideoGenerationError(str(e)) from e
        headers["Authorization"] = f"Bearer {token}"

    extra = payload if isinstance(payload, dict) else {}

    # Vertex Veo is a long-running operation workflow.
    if _is_vertex_veo_long_running_endpoint(cfg.endpoint):
        fetch_url = _build_veo_fetch_operation_endpoint(cfg.endpoint)
        if not fetch_url:
            raise GeminiVideoGenerationError(
                "No pude derivar el endpoint de fetchPredictOperation desde GEMINI_VIDEO_ENDPOINT."
            )

        # Parameters per doc: storageUri (optional), sampleCount (1-2), resolution, generateAudio, etc.
        veo_params = extra.get("parameters") if isinstance(extra.get("parameters"), dict) else {}
        veo_params = _normalize_veo_parameters(veo_params)

        operation_name = _veo_predict_long_running(
            url=cfg.endpoint,
            headers={**headers, "Content-Type": "application/json; charset=utf-8"},
            prompt=prompt,
            extra_params=veo_params,
            timeout_seconds=timeout_seconds,
        )

        # Poll operation until done.
        poll_interval = int(os.getenv("VIDEO_POLL_SECONDS") or "3")
        max_wait = int(os.getenv("VIDEO_MAX_WAIT_SECONDS") or "900")
        started = time.time()

        while True:
            op = _veo_fetch_predict_operation(
                url=fetch_url,
                headers={**headers, "Content-Type": "application/json; charset=utf-8"},
                operation_name=operation_name,
                timeout_seconds=timeout_seconds,
            )

            if op.get("done") is True:
                # If error is present, surface it.
                if isinstance(op.get("error"), dict):
                    raise GeminiVideoGenerationError(
                        f"Operación terminó con error: {json.dumps(op.get('error'), ensure_ascii=False, indent=2)}"
                    )

                response = op.get("response") if isinstance(op.get("response"), dict) else {}
                videos = response.get("videos") if isinstance(response, dict) else None
                if isinstance(videos, list) and videos:
                    first = videos[0] if isinstance(videos[0], dict) else {}
                    mime = (first.get("mimeType") or "video/mp4").lower().strip()

                    # If storageUri was provided, response may contain gcsUri only.
                    if isinstance(first.get("gcsUri"), str) and first.get("gcsUri"):
                        raise GeminiVideoGenerationError(
                            "La respuesta devolvió gcsUri (video en Cloud Storage).\n"
                            "Para descargarlo automáticamente desde Python necesitaríamos integrar Google Cloud Storage,\n"
                            "o puedes omitir 'storageUri' para recibir bytes base64 en la respuesta.\n"
                            f"gcsUri: {first.get('gcsUri')}"
                        )

                    raw = _extract_base64_video_bytes(first)
                    if raw:
                        return raw, (mime or "video/mp4")

                pretty = json.dumps(op, ensure_ascii=False, indent=2)
                raise GeminiVideoGenerationError(
                    "Operación completada pero no encontré bytes del video en la respuesta.\n"
                    "Si estás usando 'storageUri', el resultado vendrá como gcsUri.\n"
                    f"Respuesta: {pretty}"
                )

            if (time.time() - started) > max_wait:
                raise GeminiVideoGenerationError(
                    f"Timeout esperando operación de vídeo (>{max_wait}s). operationName={operation_name}"
                )

            time.sleep(poll_interval)

    # Safe default payload: "contents/parts" like Gemini generateContent.
    # Many endpoints accept different schemas; if yours is different, pass payload via prompts.jsonl params.
    request_payload: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
    }

    if "generationConfig" in extra and isinstance(extra["generationConfig"], dict):
        request_payload["generationConfig"] = dict(extra["generationConfig"])

    # Allow full override if you provide a payload with "contents".
    if "contents" in extra:
        request_payload = dict(extra)

    resp = requests.post(url, json=request_payload, headers=headers, timeout=timeout_seconds)

    if resp.status_code >= 400:
        if resp.status_code == 429:
            retry_after = None
            pretty = resp.text
            try:
                data = resp.json()
                retry_after = _maybe_extract_retry_after_seconds(data)
                pretty = json.dumps(data, ensure_ascii=False, indent=2)
            except Exception:  # noqa: BLE001
                pass
            raise GeminiVideoRateLimitError(
                f"Error 429 (rate limit / quota): {pretty}",
                retry_after_seconds=retry_after,
            )
        raise GeminiVideoGenerationError(f"Error {resp.status_code}: {resp.text}")

    content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()

    # Case 1: direct video bytes.
    if content_type.startswith("video/"):
        return resp.content, content_type

    # Case 2: JSON with inlineData base64
    try:
        data = resp.json()
    except Exception as e:  # noqa: BLE001
        raise GeminiVideoGenerationError(
            f"Respuesta OK pero no es video/* ni JSON parseable. content-type={content_type}. Error: {e}"
        ) from e

    candidates = data.get("candidates") if isinstance(data, dict) else None
    if isinstance(candidates, list) and candidates:
        content = (candidates[0] or {}).get("content") or {}
        parts = content.get("parts")
        if isinstance(parts, list):
            for part in parts:
                if not isinstance(part, dict):
                    continue
                inline = part.get("inlineData") or part.get("inline_data")
                if not isinstance(inline, dict):
                    continue
                mime = (inline.get("mimeType") or inline.get("mime_type") or "").lower().strip()
                b64 = inline.get("data")
                if isinstance(b64, str) and b64.strip() and (not mime or mime.startswith("video/")):
                    try:
                        return base64.b64decode(b64), (mime or "video/mp4")
                    except Exception as e:  # noqa: BLE001
                        raise GeminiVideoGenerationError(f"No se pudo decodificar base64: {e}") from e

    pretty = json.dumps(data, ensure_ascii=False, indent=2) if isinstance(data, dict) else str(data)
    raise GeminiVideoGenerationError(
        "Respuesta OK pero no encontré bytes de video.\n"
        "Esto normalmente significa que tu endpoint de vídeo usa un schema distinto (jobs/operaciones).\n"
        "Configura GEMINI_VIDEO_ENDPOINT con el endpoint correcto o pasa un payload completo por prompt params.\n\n"
        f"Respuesta: {pretty}"
    )
