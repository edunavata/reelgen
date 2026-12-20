import json
import threading
import time
from pathlib import Path
from typing import ClassVar

import pytest

from reelgen import pipeline
from reelgen.artefactos import escribir_atomico, hash_artefacto
from reelgen.config import Secretos, cargar
from reelgen.costes import Coste
from reelgen.errores import ConfigError, ProviderError
from reelgen.pasos.base import Contexto, Paso


class PasoFalso(Paso):
    """Copia su entrada a su salida; cuenta cuantas veces corre."""

    version = 1
    corridas: ClassVar[list[str]] = []
    pausa = 0.0

    def __init__(self, nombre: str, entradas: tuple[str, ...], salida: str) -> None:
        self.nombre, self.entradas, self.salidas = nombre, entradas, (salida,)

    def run(self, ctx: Contexto) -> Coste:
        self.corridas.append(self.nombre)
        time.sleep(self.pausa)
        datos = "".join((ctx.ruta(e).read_text()) for e in self.entradas)
        escribir_atomico(ctx.ruta(self.salidas[0]), datos + self.nombre)
        return Coste(usd=0.5)


@pytest.fixture
def ctx(tmp_path: Path) -> Contexto:
    PasoFalso.corridas.clear()
    (tmp_path / "idea.txt").write_text("idea")
    import logging

    return Contexto(
        cfg=cargar().cfg, secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t")
    )


def cadena() -> list[Paso]:
    return [
        PasoFalso("c", ("b.txt",), "c.txt"),
        PasoFalso("a", ("idea.txt",), "a.txt"),
        PasoFalso("b", ("a.txt",), "b.txt"),
    ]


def test_dependencias_salen_de_entradas_y_salidas() -> None:
    assert pipeline.dependencias(cadena()) == {"a": set(), "b": {"a"}, "c": {"b"}}


def test_ejecuta_en_orden_y_cachea_por_contenido(ctx: Contexto) -> None:
    pasos = cadena()
    assert set(pipeline.ejecutar(ctx, pasos).values()) == {"hecho"}
    assert PasoFalso.corridas == ["a", "b", "c"]
    assert set(pipeline.ejecutar(ctx, pasos).values()) == {"saltado"}
    assert PasoFalso.corridas == ["a", "b", "c"]
    assert ctx.costes.total == 1.5
    assert json.loads(ctx.ruta("meta.json").read_text())["coste_total_usd"] == 1.5


def test_cambiar_el_contenido_invalida_solo_los_dependientes(ctx: Contexto) -> None:
    pasos = cadena()
    pipeline.ejecutar(ctx, pasos)
    PasoFalso.corridas.clear()
    ctx.ruta("b.txt").write_text("editado a mano")  # p. ej. el usuario edita el guion
    pipeline.ejecutar(ctx, pasos)
    assert PasoFalso.corridas == ["c"]  # a y b se saltan: sus entradas no cambiaron


def test_tocar_el_mtime_no_invalida(ctx: Contexto) -> None:
    pasos = cadena()
    pipeline.ejecutar(ctx, pasos)
    ctx.ruta("a.txt").touch()
    PasoFalso.corridas.clear()
    pipeline.ejecutar(ctx, pasos)
    assert PasoFalso.corridas == []


def test_subir_version_invalida_aunque_no_cambien_las_entradas(ctx: Contexto) -> None:
    pasos = cadena()
    pipeline.ejecutar(ctx, pasos)
    PasoFalso.corridas.clear()
    pasos[2].version = 2  # paso "b"
    pipeline.ejecutar(ctx, pasos)
    assert PasoFalso.corridas == ["b"]  # su salida es identica, asi que "c" cae por contenido
    pasos[2].version = 1


def test_salida_borrada_se_regenera(ctx: Contexto) -> None:
    pasos = cadena()
    pipeline.ejecutar(ctx, pasos)
    ctx.ruta("c.txt").unlink()
    PasoFalso.corridas.clear()
    pipeline.ejecutar(ctx, pasos)
    assert PasoFalso.corridas == ["c"]


def test_pasos_independientes_corren_en_paralelo(ctx: Contexto) -> None:
    PasoFalso.pausa = 0.3
    try:
        pasos: list[Paso] = [
            PasoFalso("x", ("idea.txt",), "x.txt"),
            PasoFalso("y", ("idea.txt",), "y.txt"),
        ]
        t0 = time.perf_counter()
        pipeline.ejecutar(ctx, pasos)
        assert time.perf_counter() - t0 < 0.55
        assert threading.active_count() == 1
    finally:
        PasoFalso.pausa = 0.0


def test_un_error_se_propaga(ctx: Contexto) -> None:
    class Roto(PasoFalso):
        def run(self, ctx: Contexto) -> Coste:
            raise ProviderError("boom")

    with pytest.raises(ProviderError, match="boom"):
        pipeline.ejecutar(ctx, [Roto("r", ("idea.txt",), "r.txt")])


def test_hash_por_contenido(tmp_path: Path) -> None:
    (tmp_path / "img_01.png").write_bytes(b"a")
    h1 = hash_artefacto(tmp_path, "img_*")
    (tmp_path / "img_01.png").touch()
    assert hash_artefacto(tmp_path, "img_*") == h1
    (tmp_path / "img_01.png").write_bytes(b"b")
    assert hash_artefacto(tmp_path, "img_*") != h1


def test_dry_run_de_punta_a_punta(tmp_path: Path) -> None:
    cli = {
        s: {"proveedor": "fake"}
        for s in ("guion", "voz", "subtitulos", "edicion", "imagenes", "profundidad")
    }
    carpeta = pipeline.nueva_carpeta("los pulpos tienen tres corazones", cli, base=tmp_path)
    res = cargar(cli=cli, carpeta_video=carpeta)
    ctx = pipeline.contexto(carpeta, res.cfg, Secretos(), interactivo=False, verboso=False)
    assert set(pipeline.ejecutar(ctx).values()) == {"hecho"}
    assert (carpeta / "reel.mp4").stat().st_size > 10_000
    # la escena 5 del storyboard falso es una lista escrita: no lleva imagen ni mapa
    assert len(list(carpeta.glob("img_*.png"))) == 9 and not list(carpeta.glob("img_05.*"))
    assert 'proveedor = "fake"' in (carpeta / "config.toml").read_text()
    meta = json.loads((carpeta / "meta.json").read_text())
    assert set(meta["pasos"]) == {
        "storyboard", "guion", "personaje", "voz", "subtitulos", "edicion", "imagenes",
        "profundidad", "montaje",
    }  # fmt: skip
    assert meta["prompt_guion"]

    # editar el prompt de la escena 6 regenera solo esa imagen y remonta
    g = json.loads((carpeta / "guion.json").read_text())
    g["escenas"][5]["prompt"] += " at night"
    (carpeta / "guion.json").write_text(json.dumps(g))
    antes = {p.name: p.stat().st_mtime_ns for p in carpeta.glob("*_[0-9][0-9].png")}
    ctx = pipeline.contexto(carpeta, res.cfg, Secretos(), interactivo=False, verboso=False)
    estado = pipeline.ejecutar(ctx)
    cambiadas = [
        p.name for p in carpeta.glob("*_[0-9][0-9].png") if p.stat().st_mtime_ns != antes[p.name]
    ]
    assert sorted(cambiadas) == ["img_06.png", "profundidad_06.png"]  # solo su mapa
    assert estado == {
        "storyboard": "saltado", "personaje": "saltado", "guion": "saltado", "voz": "saltado", "subtitulos": "saltado", "edicion": "saltado",
        "imagenes": "hecho", "profundidad": "hecho", "montaje": "hecho",
    }  # fmt: skip


def test_hasta_ejecuta_solo_lo_necesario(ctx: Contexto) -> None:
    pasos: list[Paso] = [*cadena(), PasoFalso("z", ("idea.txt",), "z.txt")]
    assert [p.nombre for p in pipeline.hasta_paso(pasos, "b")] == ["a", "b"]
    estado = pipeline.ejecutar(ctx, pasos, hasta="b")
    assert set(estado) == {"a", "b"} and not ctx.ruta("c.txt").exists()
    with pytest.raises(ConfigError, match="'nope' desconocido"):
        pipeline.ejecutar(ctx, pasos, hasta="nope")
