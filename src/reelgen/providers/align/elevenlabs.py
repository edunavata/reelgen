"""Tiempos de una voz manual con el forced alignment de ElevenLabs."""

from pathlib import Path
from typing import Any

from ...config import Config, Secretos
from ...costes import Coste
from ...errores import ConfigError, ProviderError
from ...http import ErrorHTTP, Http
from ...modelos import Palabra
from ..base import Alineacion

URL = "https://api.elevenlabs.io/v1/forced-alignment"


class SinPermisoForcedAlignment(ConfigError):
    """La clave de ElevenLabs no tiene el permiso forced_alignment."""


class ElevenLabsAlineador:
    nombre = "elevenlabs"

    def __init__(self, *, cfg: Config, secretos: Secretos, http: Http, **_: Any) -> None:
        self.cfg, self.secretos, self.http = cfg, secretos, http

    def alinear(self, audio: Path, texto: str) -> Alineacion:
        clave = self.secretos.exigir("ELEVENLABS_API_KEY")
        try:
            r = self.http.post(URL, headers={"xi-api-key": clave},
                               files={"file": (audio.name, audio.read_bytes(), "audio/mpeg")},
                               data={"text": texto})  # fmt: skip
        except ErrorHTTP as e:
            if e.respuesta.status_code != 401:
                raise
            try:
                cuerpo = e.respuesta.json()
            except ValueError:
                raise e from None
            detalle = cuerpo.get("detail") if isinstance(cuerpo, dict) else None
            if (
                isinstance(detalle, dict)
                and detalle.get("status") == "missing_permissions"
                and "forced_alignment" in str(detalle.get("message", "")).split()
            ):
                raise SinPermisoForcedAlignment(
                    "Tu clave de ElevenLabs no tiene el permiso forced_alignment (lo necesita una "
                    "voz manual). Activalo en la clave o usa [subtitulos] proveedor = "
                    '"proporcional" (local, aproximado)'
                ) from e
            raise
        try:
            palabras = [Palabra(w=w["text"], ini=w["start"], fin=w["end"])
                        for w in r.json()["words"] if w["text"].strip()]  # fmt: skip
        except (ValueError, KeyError, TypeError) as e:
            raise ProviderError(f"Respuesta inesperada del alineador: {r.text[:300]}") from e
        return Alineacion(palabras=palabras, coste=Coste(detalle="forced alignment"))
