"""Imagen a video con OpenRouter (`/api/v1/videos`): la imagen es el primer fotograma."""

import time
from pathlib import Path
from typing import Any

from ...artefactos import escribir_atomico
from ...config import Config, Secretos
from ...costes import Coste, anotar_consumo, coste_openrouter
from ...errores import ProviderError
from ...http import Http
from ..images.openrouter import data_url

BASE = "https://openrouter.ai/api/v1/videos"
ESPERA_S, MAX_ESPERA_S = 8, 900


class OpenRouterVideo:
    nombre = "openrouter"

    def __init__(self, *, cfg: Config, secretos: Secretos, http: Http, **_: Any) -> None:
        self.cfg, self.secretos, self.http = cfg, secretos, http

    def animar(self, imagen: Path, prompt: str, segundos: int, destino: Path) -> Coste:
        a = self.cfg.animacion
        h = {"Authorization": f"Bearer {self.secretos.exigir('OPENROUTER_API_KEY')}"}
        cuerpo = {
            "model": a.modelo,
            "prompt": f"{prompt}. Keep the same characters, style, lighting and framing. No text.",
            "frame_images": [
                {
                    "type": "image_url",
                    "image_url": {"url": data_url(imagen)},
                    "frame_type": "first_frame",
                }
            ],  # fmt: skip
            "duration": segundos,
            "resolution": a.resolucion,
            "aspect_ratio": self.cfg.imagenes.aspect_ratio,
            "generate_audio": False,
        }
        trabajo = self.http.post(BASE, headers=h, json=cuerpo).json()
        url = str(trabajo.get("polling_url") or f"{BASE}/{trabajo.get('id')}")
        if not url.startswith(BASE + "/"):  # la clave solo viaja a OpenRouter
            raise ProviderError(f"URL de sondeo inesperada: {url[:120]}")
        t0 = time.monotonic()
        while True:
            time.sleep(ESPERA_S)
            e = self.http.peticion("GET", url, headers=h).json()
            if e.get("status") == "completed":
                break
            if e.get("status") in ("failed", "cancelled", "expired"):
                coste = coste_openrouter(e, a.modelo)
                if coste.real_usd is not None:
                    anotar_consumo(coste)
                raise ProviderError(f"el video acabo en {e['status']}: {e.get('error')}")
            if time.monotonic() - t0 > MAX_ESPERA_S:
                raise ProviderError(f"el video no termino en {MAX_ESPERA_S} s")
        coste = anotar_consumo(
            coste_openrouter(e, a.modelo, segundos * self.cfg.precios.video_usd_por_s)
        )
        contenido = str(e["unsigned_urls"][0])
        if not contenido.startswith(BASE + "/"):
            raise ProviderError(f"URL del video inesperada: {contenido[:120]}")
        escribir_atomico(destino, self.http.peticion("GET", contenido, headers=h).content)
        return coste
