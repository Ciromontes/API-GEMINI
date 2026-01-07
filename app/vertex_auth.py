from __future__ import annotations

from dataclasses import dataclass
import importlib
from typing import Iterable


class VertexAuthError(RuntimeError):
    pass


@dataclass(frozen=True)
class VertexAccessToken:
    token: str


def get_vertex_access_token(
    *, scopes: Iterable[str] | None = None
) -> VertexAccessToken:
    """Get a Bearer token using Application Default Credentials (ADC).

    This supports:
    - GOOGLE_APPLICATION_CREDENTIALS pointing to a service account JSON
    - `gcloud auth application-default login`

    We keep this in a separate module so the image flow (API key) stays untouched.
    """

    try:
        google_auth = importlib.import_module("google.auth")
        google_auth_transport_requests = importlib.import_module("google.auth.transport.requests")
        Request = getattr(google_auth_transport_requests, "Request")
    except Exception as e:  # noqa: BLE001
        raise VertexAuthError(
            "Missing dependency 'google-auth'. Install requirements.txt first."
        ) from e

    requested_scopes = list(scopes or ["https://www.googleapis.com/auth/cloud-platform"])

    try:
        credentials, _ = google_auth.default(scopes=requested_scopes)
    except Exception as e:  # noqa: BLE001
        raise VertexAuthError(
            "No se pudieron obtener credenciales ADC para Vertex AI.\n"
            "Opciones típicas:\n"
            "- Define GOOGLE_APPLICATION_CREDENTIALS apuntando a un service account JSON\n"
            "- O ejecuta: gcloud auth application-default login\n"
        ) from e

    if not credentials:
        raise VertexAuthError("ADC devolvió credenciales vacías.")

    if not getattr(credentials, "valid", False):
        try:
            credentials.refresh(Request())
        except Exception as e:  # noqa: BLE001
            raise VertexAuthError(
                "No se pudo refrescar el token ADC. Verifica permisos/billing/roles."
            ) from e

    token = getattr(credentials, "token", None)
    if not token:
        raise VertexAuthError(
            "No se pudo obtener token Bearer desde ADC. Verifica que tu credencial soporte access tokens."
        )

    return VertexAccessToken(token=token)
