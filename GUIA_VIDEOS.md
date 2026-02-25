# Guía: Generar vídeos con esta app (Veo 3 / Vertex AI)

**Ruta de trabajo:** `D:\CopiaF\IDIOMAS\INGLES\AppLearning\API-GEMINI`

---

## PASO 1 — Autenticación ADC (Vertex AI)

Veo 3 usa Vertex AI (no API key). Necesitas un token activo antes de generar vídeos:

```powershell
gcloud auth application-default login
```

> Solo se hace una vez, o cuando expire el token (~24 h).

---

## PASO 2 — Verificar `.env`

Abre `.env` y asegúrate de tener estas variables configuradas:

```
GEMINI_VIDEO_ENDPOINT=https://us-central1-aiplatform.googleapis.com/v1/projects/gen-lang-client-0869147020/locations/us-central1/publishers/google/models/veo-3.0-generate-preview:predictLongRunning
GEMINI_VIDEO_AUTH=vertex
VIDEO_PROMPTS_FILE=data\video_prompts.jsonl
VIDEO_OUTPUT_DIR=videos
```

Sin esos valores el batch falla.

---

## PASO 3 — Agregar prompts

Edita `data\video_prompts.jsonl`. **Un prompt por línea.** Formato correcto:

```json
{"prompt": "Tu descripción del video aquí.", "parameters": {"sampleCount": 1, "generateAudio": true, "durationSeconds": 8, "aspectRatio": "9:16", "resolution": "720p"}}
```

### Valores válidos de parámetros (Veo 3)

| Campo             | Opciones válidas                     |
|-------------------|--------------------------------------|
| `resolution`      | `"720p"` (default) o `"1080p"`       |
| `aspectRatio`     | `"16:9"` (default) o `"9:16"`        |
| `durationSeconds` | `4`, `6`, o `8`                      |
| `sampleCount`     | `1` a `4`                            |
| `generateAudio`   | `true` / `false`                     |

> **IMPORTANTE:** No uses `"720x1280"` para resolution — solo acepta `"720p"` o `"1080p"`.
> Para vídeo vertical (móvil), usa `"aspectRatio": "9:16"`.

---

## PASO 4 — Generar vídeos

### Generar 1 vídeo (recomendado para probar primero)
```powershell
python -m app.video_batch --limit 1 --timeout 900
```

### Generar N vídeos
```powershell
python -m app.video_batch --limit 3 --timeout 900
```

### Regenerar prompts ya generados (forzar sin saltar los ya hechos)
```powershell
python -m app.video_batch --limit 1 --timeout 900 --no-skip-done
```

Los vídeos se guardan en `videos\` con nombre `verbo_fecha_hash.mp4`.

---

## PASO 5 (opcional) — Optimizar peso del vídeo con ffmpeg

Una vez generados, reduce el tamaño de los archivos (H.264 + AAC, CRF 28, faststart):

```powershell
python -m app.optimize_videos --input "videos" --output "VidTerminados"
```

### También generar versión 720p adicional
```powershell
python -m app.optimize_videos --input "videos" --output "VidTerminados" --make-720p
```

> **Requiere ffmpeg instalado.** Si no lo tienes:
> ```powershell
> winget install --id Gyan.FFmpeg -e
> ```
> Luego abre una terminal nueva y verifica: `ffmpeg -version`

---

## Flujo completo (resumen rápido)

```
1. gcloud auth application-default login
2. Editar data\video_prompts.jsonl   ← agrega tus prompts (uno por línea)
3. python -m app.video_batch --limit N --timeout 900
4. Videos generados en: videos\
5. (Opcional) python -m app.optimize_videos --input videos --output VidTerminados
```

---

## Ver formatos soportados por Veo

En cualquier momento puedes consultar los valores válidos:

```powershell
python -m app.veo_reference
```

---

## Notas adicionales

- El skip automático evita regenerar prompts ya procesados. El log de "ya hechos" es `data\realizados_video.txt`.
- Si quieres borrar ese log para regenerar todo desde cero, elimina o vacía ese archivo.
- El timeout de 900 s (15 min) es el recomendado para Veo 3. Si tu red es lenta, puedes subir a `--timeout 1200`.
- El campo `scene` en el JSONL es opcional (no lo usa la API, es solo para tu referencia).
