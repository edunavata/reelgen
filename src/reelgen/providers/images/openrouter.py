"""Imagenes verticales con un modelo de imagen de OpenRouter (portado de legacy/imagenes.py)."""

import base64
import binascii
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ...artefactos import escribir_atomico
from ...config import Config, Secretos
from ...costes import anotar_consumo, anotar_reintento, coste_openrouter
from ...errores import ProviderError
from ...http import Http
from ..base import Imagen

URL = "https://openrouter.ai/api/v1/chat/completions"
INTENTOS_SIN_IMAGEN = 3  # el modelo a veces contesta solo texto: se vuelve a pedir
MAX_REFERENCIAS = 3  # retrato del personaje y la imagen anterior del mismo lugar


def data_url(ruta: Path) -> str:
    mime = "image/jpeg" if ruta.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    return f"data:{mime};base64,{base64.b64encode(ruta.read_bytes()).decode()}"


def extraer_imagen(resp: dict[str, Any]) -> tuple[bytes, str]:
    """(bytes, extension) de la respuesta de chat completions con `images`."""
    imagenes = (resp.get("choices") or [{}])[0].get("message", {}).get("images") or []
    if not imagenes:
        raise ProviderError(f"El modelo no devolvio imagen. Respuesta: {str(resp)[:300]}")
    cabecera, _, b64 = imagenes[0]["image_url"]["url"].partition(",")  # data:image/png;base64,...
    try:
        datos = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ProviderError("La imagen devuelta no es base64 valido") from e
    return datos, "jpg" if "jpeg" in cabecera else "png"


class OpenRouterImages:
    nombre = "openrouter"

    def __init__(self, *, cfg: Config, secretos: Secretos, http: Http, **_: Any) -> None:
        self.cfg, self.secretos, self.http = cfg, secretos, http

    def generar(self, prompt: str, destino: Path, referencias: Sequence[Path] = ()) -> Imagen:
        clave = self.secretos.exigir("OPENROUTER_API_KEY")
        c = self.cfg.imagenes
        texto = f"Generate an image: {prompt}"
        # imagenes de entrada: partes image_url con data URL, despues del texto (doc de OpenRouter)
        contenido: str | list[dict[str, Any]] = texto
        if referencias:
            contenido = [{"type": "text", "text": texto}] + [
                {"type": "image_url", "image_url": {"url": data_url(r)}}
                for r in referencias[:MAX_REFERENCIAS]
            ]
        cuerpo = {
            "model": c.modelo,
            "messages": [{"role": "user", "content": contenido}],
            "modalities": ["image", "text"],
            "image_config": {"aspect_ratio": c.aspect_ratio},
            "usage": {"include": True},
        }
        for intento in range(INTENTOS_SIN_IMAGEN):
            if intento:
                anotar_reintento()
            r = self.http.post(URL, headers={"Authorization": f"Bearer {clave}"}, json=cuerpo)
            try:
                respuesta = r.json()
                if not isinstance(respuesta, dict):
                    raise TypeError("se esperaba un objeto JSON")
                coste = anotar_consumo(
                    coste_openrouter(respuesta, c.modelo, self.cfg.precios.imagen_usd)
                )
                datos, ext = extraer_imagen(respuesta)
                break
            except (ProviderError, ValueError, KeyError, TypeError) as e:
                if intento == INTENTOS_SIN_IMAGEN - 1:
                    if isinstance(e, ProviderError):
                        raise
                    raise ProviderError(
                        f"Respuesta inesperada de OpenRouter: {r.text[:300]}"
                    ) from e
        ruta = destino.with_suffix(f".{ext}")
        escribir_atomico(ruta, datos)
        return Imagen(ruta=ruta, coste=coste)
