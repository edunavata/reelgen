import json

import httpx
import pytest

from reelgen.config import Config, Secretos
from reelgen.errores import ConfigError, ProviderError
from reelgen.http import Http
from reelgen.providers.llm.openrouter import OpenRouterLLM


def llm(manejador, clave: str = "sk-test") -> OpenRouterLLM:  # type: ignore[no-untyped-def]
    http = Http(transport=httpx.MockTransport(manejador), reintentos=0)
    return OpenRouterLLM(cfg=Config(), secretos=Secretos(openrouter_api_key=clave), http=http)


def test_peticion_y_coste() -> None:
    vistas: list[httpx.Request] = []

    def manejador(req: httpx.Request) -> httpx.Response:
        vistas.append(req)
        cuerpo = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500},
        }
        return httpx.Response(200, json=cuerpo)

    r = llm(manejador).completar("SIS", "USR")
    cuerpo = json.loads(vistas[0].content)
    assert cuerpo["model"] == "anthropic/claude-sonnet-4.5"
    assert [m["role"] for m in cuerpo["messages"]] == ["system", "user"]
    assert vistas[0].headers["authorization"] == "Bearer sk-test"
    assert r.texto == "{}" and r.coste.usd == pytest.approx((1000 * 3 + 500 * 15) / 1e6)


def test_falta_la_clave() -> None:
    with pytest.raises(ConfigError, match="Falta OPENROUTER_API_KEY en .env"):
        llm(lambda _: httpx.Response(200), clave="").completar("s", "u")


def test_respuesta_inesperada() -> None:
    with pytest.raises(ProviderError, match="Respuesta inesperada"):
        llm(lambda _: httpx.Response(200, json={"error": "x"})).completar("s", "u")
