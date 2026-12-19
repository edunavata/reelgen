import httpx
import pytest

from reelgen.errores import ProviderError
from reelgen.http import Http


def cliente(respuestas: list[httpx.Response]) -> tuple[Http, list[float]]:
    esperas: list[float] = []
    it = iter(respuestas)
    h = Http(transport=httpx.MockTransport(lambda _: next(it)), reintentos=3, dormir=esperas.append)
    return h, esperas


def test_reintenta_429_y_5xx() -> None:
    h, esperas = cliente(
        [httpx.Response(429), httpx.Response(503), httpx.Response(200, json={"ok": 1})]
    )
    assert h.post("http://x/").json() == {"ok": 1}
    assert len(esperas) == 2 and esperas[1] > esperas[0] * 0.5


def test_respeta_retry_after() -> None:
    h, esperas = cliente([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200)])
    h.post("http://x/")
    assert esperas == [7.0]


def test_error_4xx_no_se_reintenta() -> None:
    h, esperas = cliente([httpx.Response(401, text="no autorizado")])
    with pytest.raises(ProviderError, match="HTTP 401"):
        h.post("http://x/")
    assert esperas == []


def test_agota_reintentos_sin_filtrar_cabeceras() -> None:
    h, _ = cliente([httpx.Response(500)] * 4)
    with pytest.raises(ProviderError) as e:
        h.post("http://x/", headers={"Authorization": "Bearer sk-secreto"})
    assert "sk-secreto" not in str(e.value) and "4 intentos" in str(e.value)
