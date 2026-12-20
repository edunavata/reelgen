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
    assert img.coste.usd == pytest.approx(Config().precios.imagen_usd)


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
        cfg=Config(imagenes={"paralelo": 1, "revisar": False}),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t"),
    )
    prov = Fallona()
    ctx._proveedores[("images", "openrouter")] = prov
    with pytest.raises(ProviderError, match=r"frase 3: .*HTTP 500.*vuelve a lanzar"):
        PasoImagenes().run(ctx)
    hechas = {p.name for p in tmp_path.glob("img_*")}
    assert {"img_01.png", "img_02.png"} <= hechas and "img_03.png" not in hechas
    # por oleadas: 1 y 4 no tienen referencia, 2 y 6 usan la anterior de su lugar, la 3 falla
    assert hechas == {"img_01.png", "img_04.png", "img_02.png", "img_06.png"}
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
    assert sorted(buena.llamadas) == ["img_03", "img_05", "img_07"]
    assert len(list(tmp_path.glob("img_*.png"))) == 7


def test_recortar_bordes_quita_marcos_blancos_y_negros() -> None:
    import numpy as np

    from reelgen.pasos.imagenes import recortar_bordes

    img = np.full((160, 90, 3), 255, np.uint8)
    img[10:150, 6:84] = np.random.default_rng(0).integers(0, 255, (140, 78, 3))
    assert recortar_bordes(img).shape == (140, 78, 3)
    sin_marco = np.random.default_rng(1).integers(0, 255, (160, 90, 3)).astype(np.uint8)
    assert recortar_bordes(sin_marco).shape == sin_marco.shape


def test_referencia_del_lugar_y_prompt_corregido_por_la_revision() -> None:
    from reelgen.modelos import Guion, Rehacer, Revision
    from reelgen.pasos.imagenes import prompt_de, referencia_lugar

    g = Guion.model_validate_json(FakeLLM().completar("", "i").texto)
    # lugares: arrecife, arrecife, arrecife, mar, arrecife, mar, arrecife
    assert [referencia_lugar(g, i) for i in range(1, 8)] == [None, 1, 2, None, 3, 4, 5]
    rev = Revision(rehacer=[Rehacer(n=2, motivo="m", imagen="nuevo")],
                   prompts={"02": g.frases[1].imagen})  # fmt: skip
    assert prompt_de(g, 2, rev) == "nuevo" and prompt_de(g, 3, rev) == g.frases[2].imagen
    g.frases[1].imagen = "el guion cambio esta frase"  # la correccion ya no aplica
    assert prompt_de(g, 2, rev) == "el guion cambio esta frase"


class Revisor:
    """LLM que manda rehacer la imagen 2 y pone el titular abajo; cuenta las revisiones."""

    nombre = "revisor"

    def __init__(self) -> None:
        self.vistas = 0

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> object:
        from reelgen.providers.base import Completado

        self.vistas += 1
        return Completado(texto=json.dumps(
            {"rehacer": [{"n": 2, "motivo": "dos cabezas", "imagen": "octopus, one head"}],
             "titular": "abajo"}))  # fmt: skip


def test_revision_rehace_una_vez_y_guarda_el_titular(tmp_path: Path) -> None:
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    ctx = Contexto(cfg=Config(imagenes={"proveedor": "fake"}, guion={"proveedor": "fake"}),  # type: ignore[arg-type]
                   secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))  # fmt: skip
    revisor = Revisor()
    ctx._proveedores[("llm", "fake")] = revisor
    PasoImagenes().run(ctx)
    rev = json.loads((tmp_path / "revision.json").read_text())
    assert revisor.vistas == 1 and [r["n"] for r in rev["rehacer"]] == [2]
    assert rev["titular"] == "abajo" and rev["prompts"]["02"] == ctx.guion().frases[1].imagen
    assert PasoImagenes().pendientes(ctx) == []  # la rehecha queda al dia con su prompt nuevo
