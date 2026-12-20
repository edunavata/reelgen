"""Cliente HTTP compartido: timeouts, reintentos con backoff y jitter, sin filtrar claves."""

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import httpx

from .costes import anotar_reintento
from .errores import ProviderError

log = logging.getLogger("reelgen.http")
REINTENTABLES = {429, 500, 502, 503, 504}


class ErrorHTTP(ProviderError):
    def __init__(self, metodo: str, url: str, respuesta: httpx.Response) -> None:
        self.respuesta = respuesta
        super().__init__(
            f"{metodo} {url} devolvio HTTP {respuesta.status_code}: {respuesta.text[:300]}"
        )


class Http:
    def __init__(
        self,
        *,
        timeout: float = 180.0,
        reintentos: int = 4,
        base_s: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(timeout=timeout, transport=transport)
        self.reintentos = reintentos
        self.base_s = base_s
        self._dormir = dormir

    def post(self, url: str, **kw: Any) -> httpx.Response:
        return self.peticion("POST", url, **kw)

    def peticion(self, metodo: str, url: str, **kw: Any) -> httpx.Response:
        # Nunca se registran cabeceras ni cuerpo: llevan claves y prompts.
        ultimo = ""
        for intento in range(self.reintentos + 1):
            espera = self.base_s * 2**intento * random.uniform(0.5, 1.5)
            try:
                r = self._client.request(metodo, url, **kw)
            except httpx.TransportError as e:
                ultimo = f"{type(e).__name__}"
            else:
                if r.status_code not in REINTENTABLES:
                    if r.is_error:
                        raise ErrorHTTP(metodo, url, r)
                    return r
                ultimo = f"HTTP {r.status_code}"
                retry = r.headers.get("retry-after", "")
                if retry.isdigit():
                    espera = max(espera, float(retry))
            if intento < self.reintentos:
                log.warning(
                    "%s %s fallo (%s), reintento %d en %.1fs",
                    metodo,
                    url,
                    ultimo,
                    intento + 1,
                    espera,
                )
                self._dormir(espera)
                anotar_reintento()
        raise ProviderError(f"{metodo} {url} fallo tras {self.reintentos + 1} intentos ({ultimo})")

    def close(self) -> None:
        self._client.close()
