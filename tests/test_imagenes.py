import base64
import json
import logging
import threading
from pathlib import Path

import httpx
import pytest

from reelgen.config import Config, Secretos
from reelgen.errores import ProviderError
from reelgen.http import Http
from reelgen.pasos.base import Contexto
from reelgen.pasos.imagenes import PasoImagenes
from reelgen.providers.base import Imagen
from reelgen.providers.images.openrouter import OpenRouterImages, extraer_imagen
from reelgen.providers.llm.fake import FakeLLM

PNG = b"\x89PNG-falso"


def respuesta(ext: str = "png", datos: bytes = PNG) -> dict[str, object]:
    url = f"data:image/{ext};base64,{base64.b64encode(datos).decode()}"
    return {"choices": [{"message": {"images": [{"image_url": {"url": url}}]}}]}


def prov(manejador, **cfg):  # type: ignore[no-untyped-def]
    http = Http(transport=httpx.MockTransport(manejador), reintentos=0)
    return OpenRouterImages(cfg=Config(), secretos=Secretos(openrouter_api_key="k"), http=http)


def test_extrae_extension_correcta() -> None:
    assert extraer_imagen(respuesta("png")) == (PNG, "png")
    assert extraer_imagen(respuesta("jpeg")) == (PNG, "jpg")


def test_peticion_como_legacy(tmp_path: Path) -> None:
    vistas: list[httpx.Request] = []

    def m(req: httpx.Request) -> httpx.Response:
        vistas.append(req)
        return httpx.Response(200, json=respuesta("jpeg"))

    img = prov(m).generar("un pulpo", tmp_path / "img_01")
    cuerpo = json.loads(vistas[0].content)
    assert cuerpo["modalities"] == ["image", "text"]
    assert cuerpo["image_config"] == {"aspect_ratio": "9:16"}
    assert cuerpo["messages"][0]["content"] == "Generate an image: un pulpo"
    assert img.ruta == tmp_path / "img_01.jpg" and img.ruta.read_bytes() == PNG
    assert img.coste.usd == pytest.approx(0.039)


def test_reintenta_si_el_modelo_contesta_solo_texto(tmp_path: Path) -> None:
    respuestas = iter([{"choices": [{"message": {"content": "no puedo"}}]}, respuesta()])
    img = prov(lambda _: httpx.Response(200, json=next(respuestas))).generar("x", tmp_path / "i")
    assert img.ruta.exists()


def test_sin_imagen_tras_los_intentos(tmp_path: Path) -> None:
    sin = {"choices": [{"message": {"content": "no"}}]}
    with pytest.raises(ProviderError, match="no devolvio imagen"):
        prov(lambda _: httpx.Response(200, json=sin)).generar("x", tmp_path / "i")


class Fallona:
    """Proveedor de imagenes que falla en la escena 3 y cuenta las llamadas."""

    nombre = "fallona"

    def __init__(self) -> None:
        self.llamadas: list[str] = []
        self.lock = threading.Lock()

    def generar(self, prompt: str, destino: Path, referencias: object = ()) -> Imagen:
        with self.lock:
            self.llamadas.append(destino.name)
        if destino.name == "img_03":
            raise ProviderError("HTTP 500 tras 5 intentos")
        ruta = destino.with_suffix(".png")
        ruta.write_bytes(b"x" + destino.name.encode())
        return Imagen(ruta=ruta)


def test_fallo_claro_y_reanudable(tmp_path: Path) -> None:
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    ctx = Contexto(
        cfg=Config(imagenes={"paralelo": 1}),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t"),
    )
    prov = Fallona()
    ctx._proveedores[("images", "openrouter")] = prov
    with pytest.raises(ProviderError, match=r"escena 3 .*HTTP 500.*vuelve a lanzar"):
        PasoImagenes().run(ctx)
    hechas = {p.name for p in tmp_path.glob("img_*")}
    assert {"img_01.png", "img_02.png"} <= hechas and "img_03.png" not in hechas
    assert len(hechas) <= 3  # tras el fallo no se piden mas (como mucho la que ya estaba en vuelo)
    assert {"01", "02"} <= set(ctx.meta.imagenes)  # las hechas quedan registradas para reanudar

    # al reanudar (proveedor ya bueno) solo se piden las que faltan
    class Buena(Fallona):
        def generar(self, prompt: str, destino: Path, referencias: object = ()) -> Imagen:
            self.llamadas.append(destino.name)
            ruta = destino.with_suffix(".png")
            ruta.write_bytes(b"y")
            return Imagen(ruta=ruta)

    buena = Buena()
    ctx._proveedores[("images", "openrouter")] = buena
    PasoImagenes().run(ctx)
    assert "img_01" not in buena.llamadas and "img_02" not in buena.llamadas
    assert len(list(tmp_path.glob("img_*.png"))) == 10
