"""LLM via OpenRouter (chat completions)."""

from pathlib import Path
from typing import Any

from ...config import Config, Secretos
from ...costes import anotar_consumo, coste_openrouter
from ...errores import ProviderError
from ...http import Http
from ..base import Completado

URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterLLM:
    nombre = "openrouter"

    def __init__(self, *, cfg: Config, secretos: Secretos, http: Http, **_: Any) -> None:
        self.cfg, self.secretos, self.http = cfg, secretos, http

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        clave = self.secretos.exigir("OPENROUTER_API_KEY")
        contenido: str | list[dict[str, Any]] = usuario
        if imagen is not None:
            from ..images.openrouter import data_url

            contenido = [{"type": "image_url", "image_url": {"url": data_url(imagen)}},
                         {"type": "text", "text": usuario}]  # fmt: skip
        cuerpo = {
            "model": self.cfg.guion.modelo_openrouter,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": contenido},
            ],
        }
        r = self.http.post(URL, headers={"Authorization": f"Bearer {clave}"}, json=cuerpo)
        try:
            datos = r.json()
            if not isinstance(datos, dict):
                raise TypeError("se esperaba un objeto JSON")
            p = self.cfg.precios
            coste = anotar_consumo(coste_openrouter(
                datos, self.cfg.guion.modelo_openrouter, precio_tokens=(
                    p.llm_openrouter_usd_por_mtok_entrada, p.llm_openrouter_usd_por_mtok_salida,
                ),
            ))  # fmt: skip
            texto = datos["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"Respuesta inesperada de OpenRouter: {r.text[:300]}") from e
        if not isinstance(texto, str) or not texto.strip():
            raise ProviderError("OpenRouter devolvio una respuesta vacia")
        return Completado(texto=texto, coste=coste)
