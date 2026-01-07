# Guía paso a paso — App Flask para generar 70 imágenes desde prompts (Gemini Enterprise / Vertex AI)

## 1) Objetivo
Construir un backend en **Flask** que:
1. Lee prompts (tú los entregas listos) desde archivos en el backend.
2. Por cada prompt, llama a la API de generación de imágenes (tu “Nano Banana”, asumido como **Gemini/Vertex AI**).
3. Recibe la imagen y la guarda en disco en `images/<verbo>/...png`.
4. Clasifica automáticamente por verbo (ej. `keep`, `go`, `eat`).
5. (Opcional) Guarda historial en SQLite: prompt, fecha, ruta, estado.

> Nota sobre “Nano Banana”: no existe un nombre estándar público con ese string. En esta guía dejo el backend preparado para **conectar el modelo de generación de imágenes que tengas habilitado en Gemini Enterprise (Vertex AI)**. Solo tendrás que colocar el nombre del modelo/endpoints exactos que tu organización tenga autorizados.

---

## 2) Requisitos
- Windows 10/11
- Python 3.11+ (recomendado)
- Cuenta **Gemini Enterprise** (normalmente implica uso vía **Google Cloud / Vertex AI**)
- Acceso para:
  - Crear/usar un proyecto de Google Cloud
  - Habilitar Vertex AI
  - Crear credenciales (o usar credenciales corporativas existentes)

---

## 3) Estructura recomendada del proyecto
Crea esta estructura dentro del repo (tu carpeta actual está vacía):

```
API-GEMINI/
  app/
    __init__.py
    server.py
    gemini_client.py
    storage.py
    prompts.py
    batch.py
    db.py              # opcional
  data/
    prompts.txt        # o prompts.csv / prompts.jsonl
  images/
    keep/
    go/
    ...
  .env                 # no se commitea
  .gitignore
  requirements.txt
  GUIA_FLASK_GENERADOR_IMAGENES.md
```

---

## 4) Formato de prompts (archivo en backend)
Tú entregarás prompts así:

- `Keep – Kept – Kept: Una ardilla guarda nueces en una caja fuerte blindada`

### Recomendación simple: `data/prompts.txt`
Un prompt por línea.

### Reglas para extraer el verbo automáticamente
Asumimos que el verbo está al inicio antes del primer separador tipo guion:
- Separadores aceptados: `–` (en dash), `-` (hyphen)

Ejemplos:
- `Keep – Kept – Kept: ...`  → verbo: `keep`
- `Go - Went - Gone: ...`    → verbo: `go`

Si una línea no cumple, puedes:
- Mandar `verb` explícito al endpoint, o
- Guardar en `images/_unknown/`.

---

## 5) Flujo paso a paso (sin frontend)
1. Colocas tus prompts en `data/prompts.txt`.
2. Ejecutas un **batch runner** (script backend) que:
   - Lee el archivo.
   - Por cada prompt, llama a la API.
   - Guarda la imagen en `images/<verbo>/`.
   - Repite hasta completar 70.
3. (Opcional) El runner registra en SQLite el resultado.

> Aunque tendrás un endpoint `/generate`, para tu caso (sin frontend) lo práctico es correr el batch runner y opcionalmente reusar el endpoint internamente.

---

## 6) Cómo obtener credenciales en “Gemini Enterprise” (lo usual: Vertex AI)
En entornos Enterprise, **normalmente NO se usa un API key estilo “AI Studio”**. Se usa **Google Cloud + OAuth/Service Accounts**.

### 6.X ¿Cómo sé si estoy en AI Studio (API key) o en Vertex AI?
En tu repo actual, el endpoint por defecto se construye así:

`https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent`

Eso corresponde al flujo de **Gemini API con API key (AI Studio / Generative Language API)**.

Regla práctica:
- Si tu URL base es `generativelanguage.googleapis.com` y autenticas con `?key=...` ⇒ **API key / AI Studio**.
- Si tu URL base es `*-aiplatform.googleapis.com` y autenticas con `Authorization: Bearer ...` ⇒ **Vertex AI (Google Cloud)**.

Esto es importante porque **vídeo** normalmente se ofrece como modelos/servicios distintos (y suele ir por Vertex), no por el mismo endpoint de imágenes.

---

## 6.4 Vídeo: cómo agregarlo SIN romper el flujo de imágenes
Sí es posible agregar generación de vídeo, pero no es “cambiar `responseModalities`” y listo: normalmente necesitas **otro endpoint** (y a menudo otra autenticación).

### ¿Necesito crear un proyecto nuevo?
Normalmente **NO**.
- Si ya tienes **Billing** activo (y crédito disponible) en tu cuenta/proyecto, puedes usar el **mismo proyecto** y solo habilitar lo que falte (Vertex AI API / permisos / cuotas).
- Crear un proyecto nuevo solo tiene sentido si quieres separar costos, cuotas o permisos por ambiente.

### Qué debes habilitar/revisar en Google Cloud (típico para vídeo)
1) Billing activo en el proyecto
2) API habilitada: **Vertex AI API** (si vas por Vertex)
3) Región soportada por el modelo que vayas a usar
4) Permisos/roles para invocar el modelo
5) Cuotas del modelo (vídeo suele tener cuotas más estrictas)

### Cómo integramos vídeo en este repo (flujo paralelo)
Se añadió un pipeline separado para vídeo:
- `app/video_client.py` (cliente HTTP para vídeo; endpoint configurable)
- `app/vertex_auth.py` (Bearer token vía ADC para Vertex)
- `app/video_batch.py` (batch runner de vídeo)

Y se añadieron variables nuevas en `.env.example` para vídeo, sin tocar las de imágenes.

### Configuración mínima en `.env` (vídeo)
1) Copia `.env.example` a `.env` si no lo tienes.
2) Define al menos:
- `GEMINI_VIDEO_ENDPOINT=...`  (endpoint real de vídeo)
- `GEMINI_VIDEO_AUTH=vertex`  (recomendado si el endpoint es de Vertex)

Si usas Vertex:
- Define `GOOGLE_APPLICATION_CREDENTIALS=C:\\ruta\\a\\tu-sa.json` (si tu org permite key JSON)
  o usa ADC con `gcloud auth application-default login`.

### Ejecutar el batch de vídeo
Ejemplo:

```powershell
python -m app.video_batch --input "data\video_prompts.jsonl" --limit 2 --output "videos" --timeout 600
```

Notas:
- El batch guarda los vídeos en `videos/` (por defecto) con nombre `verb_timestamp_hash.mp4` (o `.webm` según `content-type`).
- Usa `data/realizados_video.txt` para no repetir (puedes forzar regeneración con `--no-skip-done`).

### Importante sobre endpoints de vídeo
Este repo **no adivina** el endpoint/modelo de vídeo porque depende de tu cuenta, región y disponibilidad.
Cuando tengas el endpoint real, pégalo en `GEMINI_VIDEO_ENDPOINT`.
Si al probar recibes JSON sin `video/*` ni `inlineData`, lo más probable es que el endpoint sea de “jobs/operaciones” y habría que adaptar el cliente para polling.

---

## 6.5 (Opcional) Optimizar vídeos localmente (ffmpeg)
Si quieres reducir el peso de los `.mp4` generados (para embebidos en app Android/PC), este repo incluye un optimizador basado en **ffmpeg**.

### Instalar ffmpeg (Windows)
Recomendado con `winget`:

```powershell
winget install --id Gyan.FFmpeg -e
```

Luego abre una terminal nueva y verifica:

```powershell
ffmpeg -version
```

### Ejecutar el optimizador
Optimiza todos los `.mp4` dentro de `videos/` hacia `VidTerminados/` (H.264 + AAC, CRF 28, `faststart`):

```powershell
python -m app.optimize_videos --input "videos" --output "VidTerminados"
```

Opcional: también genera una versión 720p en `VidTerminados/720p/`:

```powershell
python -m app.optimize_videos --input "videos" --output "VidTerminados" --make-720p
```

Notas:
- Si no tienes `ffmpeg` en `PATH`, puedes pasar la ruta con `--ffmpeg "C:\\ruta\\a\\ffmpeg.exe"`.
- Para regenerar salidas existentes, usa `--overwrite`.

#### Caso concreto: Veo 3 (Vertex AI) — URLs que debes usar
En la página de Model Garden (como `.../model-garden/veo-3.0-generate-preview`) Google muestra el patrón oficial (API privada) para Veo 3.

Datos que necesitas:
- `PROJECT_ID`: tu proyecto de Google Cloud (en tu URL del navegador suele aparecer como `project=...`).
- `LOCATION`: región (en el ejemplo del doc: `us-central1`).
- `MODEL_ID`: el resource id del modelo (en tu caso: `veo-3.0-generate-preview`).

Endpoint para iniciar generación (long-running):

`POST https://us-central1-aiplatform.googleapis.com/v1/projects/PROJECT_ID/locations/us-central1/publishers/google/models/veo-3.0-generate-preview:predictLongRunning`

Endpoint para consultar la operación:

`POST https://us-central1-aiplatform.googleapis.com/v1/projects/PROJECT_ID/locations/us-central1/publishers/google/models/veo-3.0-generate-preview:fetchPredictOperation`

Notas importantes:
- Requiere `Authorization: Bearer ...` (Vertex/ADC). No funciona con `?key=...`.
- La petición usa schema `instances` + `parameters` (no `contents/parts`).
- Si pasas `storageUri` en parameters, la respuesta trae `gcsUri` (video en Cloud Storage). Si NO pasas `storageUri`, el doc indica que devuelve bytes base64 en la respuesta.

### 6.0 Nota sobre “Project ID”
Si ves algo como `gen-lang-client-0748501111` en “Detalles del proyecto”, eso es el **ID del proyecto de Google Cloud**. Sirve para organización/recursos y para habilitar APIs, pero **NO es la API key**.

### 6.1 Opción A (típica Enterprise): Vertex AI con Service Account
**Paso 1 — Crear/seleccionar proyecto de Google Cloud**
- Entra a Google Cloud Console.
- Crea o selecciona un proyecto.
- Verifica que **Billing** esté activo (sin billing, Vertex AI no suele funcionar).

**Paso 2 — Habilitar Vertex AI**
- En APIs & Services habilita:
  - `Vertex AI API` (a veces aparece como “aiplatform”).

**Paso 3 — Crear Service Account**
- IAM & Admin → Service Accounts → Create.
- Asigna roles mínimos recomendados (pueden variar por políticas):
  - `Vertex AI User` (`roles/aiplatform.user`)
  - Si tu org lo exige para consumir APIs: `Service Usage Consumer` (`roles/serviceusage.serviceUsageConsumer`)

**Paso 4 — Crear clave JSON (si tu política lo permite)**
- Dentro del service account → Keys → Add Key → JSON.
- Guarda ese archivo en un lugar seguro (ej. `C:\secrets\vertex-sa.json`).

**Paso 5 — Variables de entorno (recomendado usar .env)**
Define:
- `GOOGLE_APPLICATION_CREDENTIALS=C:\secrets\vertex-sa.json`
- `GOOGLE_CLOUD_PROJECT=<tu_project_id>`
- `GOOGLE_CLOUD_LOCATION=<region>` (ej. `us-central1`)

**Paso 6 — Prueba rápida de credenciales (desarrollo)**
Si tienes `gcloud` instalado, una alternativa para dev local es:
- `gcloud auth application-default login`

Eso crea credenciales locales (ADC) sin manejar JSON keys, pero depende de si tu cuenta tiene permisos.

### 6.2 Opción B (NO Enterprise, pero común en proyectos personales): API key en Google AI Studio
Si tu organización NO usa Vertex y te dieron acceso a “Gemini API (AI Studio)”, entonces:
- En Google AI Studio → API Keys → Create key.
- Guardas en `.env` como `GEMINI_API_KEY=...`

Para este repo, si estás usando API key, normalmente el endpoint base será algo como:

`https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent`

El `<MODEL_ID>` depende del modelo habilitado para imágenes en tu cuenta.

**Importante:** Gemini Enterprise casi siempre se gestiona por políticas/roles, no por API keys. Si tu admin te dijo “usa Gemini Enterprise”, empieza por la Opción A.

### 6.3 Qué pedirle a tu admin (si no tienes permisos)
Pídele estos datos/acciones:
- `project_id` de GCP donde está habilitado Vertex AI
- Región aprobada (`us-central1`, `europe-west4`, etc.)
- Permisos mínimos (roles) para tu usuario o para un service account
- Si está permitido (o no) generar JSON keys
- Qué “modelo de imágenes” está aprobado (nombre exacto)

---

## 7) Paso a paso para crear la app Flask

### 7.1 Crear entorno virtual
En PowerShell, dentro de tu carpeta `API-GEMINI`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

### 7.2 Dependencias recomendadas
Crea `requirements.txt` con algo como:

- `flask`
- `python-dotenv`
- `requests` (si llamas por HTTP)
- **SDK oficial** (depende del modo):
  - Para Vertex/Gemini moderno suele ser `google-genai` (o SDK equivalente que tu org apruebe)
- (Opcional DB) `sqlalchemy`

Instala:

```powershell
pip install -r requirements.txt
```

### 7.3 Configuración (.env)
Crea un archivo `.env` (no lo subas al repo) con:

**Si usas Vertex (Enterprise):**
```
GOOGLE_APPLICATION_CREDENTIALS=C:\secrets\vertex-sa.json
GOOGLE_CLOUD_PROJECT=tu-project-id
GOOGLE_CLOUD_LOCATION=us-central1
IMAGE_OUTPUT_DIR=images
PROMPTS_FILE=data\prompts.txt
```

**Si usas API key (AI Studio):**
```
GEMINI_API_KEY=... 
GEMINI_IMAGE_MODEL=<MODEL_ID>
IMAGE_OUTPUT_DIR=images
PROMPTS_FILE=data\prompts.txt
```

#### ¿De dónde saco `<MODEL_ID>` si AI Studio no muestra “endpoint”?
En este repo tienes 2 caminos:

1) Vía script (recomendado):
- Pon tu `GEMINI_API_KEY` en `.env`
- Ejecuta: `python -m app.list_models`
- Copia un `id:` y pégalo en `.env` como `GEMINI_IMAGE_MODEL=<id>`

2) Vía documentación/snippet:
- El endpoint base de Gemini API suele ser `https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent`
- Pero aquí ya no necesitas el endpoint si defines `GEMINI_IMAGE_MODEL`.

### 7.4 Endpoint mínimo: `/generate`
Contrato sugerido (JSON):
- Request: `{ "prompt": "...", "verb": "keep" (opcional) }`
- Response: `{ "ok": true, "imagePath": "images/keep/keep_20251229_...png" }`

Comportamiento:
- Si `verb` no viene, se extrae del prompt.
- Se crea carpeta `images/<verb>/` si no existe.
- Se llama al cliente de Gemini/Vertex para generar una imagen.
- Se guarda como PNG.

### 7.5 Batch runner (lo que usarás para tus 70 prompts)
Comportamiento sugerido:
- Lee `data/prompts.txt`
- Procesa secuencialmente
- Para cada prompt:
  - determina `verb`
  - genera
  - guarda
- Soporta reintentos simples (ej. 2 reintentos) y skip si falla.
- Para llegar a “exactamente 70”, corta en 70 (`--limit 70`).

Comandos sugeridos:

```powershell
python -m app.batch --input data\prompts.txt --limit 70
```

---

## 8) Clasificación automática por verbo (regla simple)
Implementación recomendada (lógica):
- Normaliza la línea a texto.
- Extrae el substring antes del primer `–` o `-`.
- Limpia espacios, pasa a minúsculas.
- Sanitiza para nombre de carpeta (solo `a-z`, `0-9`, `_`, `-`).

Salida:
- `images/keep/...
- images/go/...`

---

## 9) Almacenamiento de imágenes (local)
Ruta base sugerida:
- `images/<verb>/` (carpeta por verbo)

Nombre de archivo sugerido:
- `<verb>_<YYYYMMDD_HHMMSS>_<hash8>.png`

Esto evita colisiones y mantiene orden.

---

## 10) Base de datos (opcional)
Si quieres historial:
- SQLite local (archivo `app.db`)
- Tabla `generations`:
  - `id` (int)
  - `prompt` (text)
  - `verb` (text)
  - `image_path` (text)
  - `created_at` (datetime)
  - `status` (`ok`/`error`)
  - `error_message` (text, nullable)

---

## 11) Checklist de éxito
- [ ] Puedes correr `python -m app.batch --limit 70` y te genera 70 PNGs.
- [ ] Las imágenes quedan en `images/<verbo>/`.
- [ ] Si falla una llamada a API, registra el error y continúa.
- [ ] No hay secretos commiteados (`.env` y JSON key fuera del repo).

---

## 12) Preguntas rápidas (para ajustar sin bloquearte)
Responde estas 2 cosas y te dejo el backend 100% listo (código) en el repo:
1) ¿Tu “Gemini Enterprise” lo consumes vía **Vertex AI** (GCP) o te dieron un **API key**?
2) ¿El modelo exacto de imágenes que usarás (nombre/model id) cuál es en tu consola?
