import json
import os
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from reelgen import pipeline
from reelgen.config import Config, Secretos
from reelgen.costes import Coste
from reelgen.errores import ConfigError
from reelgen.modelos import Guion, Palabra
from reelgen.pasos import montaje
from reelgen.pasos.animacion import PasoAnimacion, segundos_clip
from reelgen.pasos.base import Contexto
from reelgen.pasos.montaje import construir_props, franja_libre, golpes, partir
from reelgen.pasos.musica import catalogo, elegir
from reelgen.providers.llm.fake import FakeLLM

RAIZ = Path(__file__).resolve().parents[1]


def test_partir_planos_fijos_largos() -> None:
    assert partir(0, 2.5, 3.0) == [(0, 2.5)]
    assert partir(1, 7, 3.0) == [(1, 4), (4, 7)] and len(partir(1, 7.5, 3.0)) == 3
    assert all(b - a <= 3.0 for a, b in partir(0, 9.2, 3.0))


def test_titular_en_la_franja_sin_detalle(tmp_path: Path) -> None:
    img = np.full((1920, 1080, 3), 200, np.uint8)
    ruido = np.random.default_rng(0).integers(0, 255, (500, 1080, 3)).astype(np.uint8)
    img[100:600] = ruido  # "una cara" arriba
    cv2.imwrite(str(tmp_path / "a.png"), img)
    assert franja_libre(tmp_path / "a.png") == "medio"
    img[:] = 200
    img[700:1200] = ruido[:500]  # ahora en medio
    cv2.imwrite(str(tmp_path / "b.png"), img)
    assert franja_libre(tmp_path / "b.png") == "arriba"


def test_golpes_en_las_palabras_clave() -> None:
    g = Guion.model_validate_json(FakeLLM().completar("", "i").texto)
    ps = [Palabra(w=w, ini=float(i), fin=i + 0.5) for i, w in enumerate(g.texto.split())]
    t = golpes(g, ps)
    assert len(t) == 1 and ps[int(t[0])].w.startswith("corazones")
    g.clave = ["pulpo", "corazones", "sangre"]
    assert len(golpes(g, ps)) == 2  # como mucho dos


def test_catalogo_y_eleccion_por_animo(tmp_path: Path) -> None:
    m = tmp_path / "assets" / "musica"
    m.mkdir(parents=True)
    for n in ("a.mp3", "b.mp3", "c.mp3"):
        (m / n).write_bytes(b"x")
    (m / "catalogo.toml").write_text('["a.mp3"]\nanimo = "humor, curioso"\n["b.mp3"]\nanimo = '
                                     '"tension"\n["fantasma.mp3"]\nanimo = "humor"\n')  # fmt: skip
    assert set(catalogo(tmp_path)) == {"a.mp3", "b.mp3"}  # solo las que existen
    assert elegir("curioso", 1, tmp_path) == m / "a.mp3"
    assert elegir("tension", 7, tmp_path) == m / "b.mp3"
    assert elegir("nada", 3, tmp_path) in {m / "a.mp3", m / "b.mp3", m / "c.mp3"}  # cualquiera
    (m / "catalogo.toml").write_text("roto = 1\n")
    with pytest.raises(ConfigError, match="cada cancion es una tabla"):
        catalogo(tmp_path)


@pytest.fixture
def hecho(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Contexto:
    """Un video con todo generado (falsos) hasta las imagenes."""
    home = tmp_path / "home"
    for d in ("formatos", "prompts", "assets/fuentes"):
        shutil.copytree(RAIZ / d, home / d)
    sfx = home / "assets" / "sfx"
    sfx.mkdir()
    monkeypatch.setenv("REELGEN_HOME", str(home))
    v = tmp_path / "v"
    v.mkdir()
    (v / "idea.txt").write_text("pulpos\n")
    cfg = Config(**{s: {"proveedor": "fake"} for s in  # type: ignore[arg-type]
                    ("guion", "voz", "subtitulos", "imagenes", "animacion")})  # fmt: skip
    ctx = pipeline.contexto(v, cfg, Secretos(), False, False)
    pipeline.ejecutar(ctx, hasta="imagenes")
    pipeline.ejecutar(ctx, hasta="subtitulos")
    return ctx


def test_props_solo_anima_lo_marcado_y_parte_lo_demas(hecho: Contexto) -> None:
    (montaje.raiz() / "assets/sfx/pop_1.mp3").write_bytes(b"pop")
    pipeline.ejecutar(hecho, hasta="animacion")
    assert sorted(p.name for p in hecho.carpeta.glob("anim_*")) == ["anim_02.mp4", "anim_06.mp4"]
    p = construir_props(hecho)
    videos = [pl for pl in p["planos"] if pl["video"]]
    assert [pl["video"] for pl in videos] == ["anim_02.mp4", "anim_06.mp4"]
    fijos = [pl for pl in p["planos"] if not pl["video"]]
    assert all(pl["hasta"] - pl["desde"] <= 3.0 + 1e-9 for pl in fijos)
    assert any(pl["cerca"] for pl in fijos)  # un plano largo se parte en abierto y cerrado
    assert p["frases"] == [len(f.texto.split()) for f in hecho.guion().frases]
    assert p["titular"] == "TRES CORAZONES" and p["titularY"] in montaje.FRANJAS.values()
    assert (hecho.carpeta / "media" / "fuente.otf").exists() and p["pop"] == "media/pop.mp3"


def test_whoosh_solo_en_cambios_de_frase(hecho: Contexto) -> None:
    archivo = montaje.raiz() / "assets/sfx/whoosh_1.mp3"
    paso = montaje.PasoMontaje()
    inicial = pipeline.huella(paso, hecho)
    archivo.write_bytes(b"whoosh")
    con_audio = pipeline.huella(paso, hecho)
    assert inicial != con_audio
    archivo.write_bytes(b"otro")
    assert pipeline.huella(paso, hecho) != con_audio
    p = construir_props(hecho)
    assert p["whoosh"] == "media/whoosh.mp3" and (hecho.carpeta / "media" / "whoosh.mp3").exists()
    assert p["volWhoosh"] == pytest.approx(0.15)
    assert len(p["cambios"]) == len(hecho.guion().frases) - 1
    assert len(p["cambios"]) < len(p["planos"]) - 1  # no suena en cortes de una misma frase
    assert p["cambios"][0] > 0 and p["cambios"] == sorted(p["cambios"])
    cortes_internos = {pl["desde"] for pl in p["planos"] if pl["cerca"]}
    assert not (set(p["cambios"]) & cortes_internos)

    archivo.unlink()
    sin_archivo = construir_props(hecho)
    assert sin_archivo["whoosh"] is None and sin_archivo["cambios"] == []

    hecho.cfg = hecho.cfg.model_copy(
        update={"montaje": hecho.cfg.montaje.model_copy(update={"sfx": False})}
    )
    archivo.write_bytes(b"whoosh")
    sin_sfx = construir_props(hecho)
    assert sin_sfx["whoosh"] is None and sin_sfx["cambios"] == []


def test_titular_de_la_revision_solo_si_es_de_esta_imagen(hecho: Contexto) -> None:
    from reelgen.artefactos import hash_artefacto

    rev = {"titular": "abajo", "titular_img": hash_artefacto(hecho.carpeta, "img_01.*")}
    (hecho.carpeta / "revision.json").write_text(json.dumps(rev))
    assert montaje.posicion_titular(hecho) == montaje.FRANJAS["abajo"]
    rev["titular_img"] = "otra"
    (hecho.carpeta / "revision.json").write_text(json.dumps(rev))
    assert (
        montaje.posicion_titular(hecho)
        == montaje.FRANJAS[franja_libre(hecho.carpeta / "img_01.png")]
    )


class Contador:
    nombre = "contador"

    def __init__(self) -> None:
        self.pedidos: list[tuple[str, int]] = []

    def animar(self, imagen: Path, prompt: str, segundos: int, destino: Path) -> Coste:
        self.pedidos.append((imagen.name, segundos))
        destino.write_bytes(b"mp4")
        return Coste(usd=0.1)


def test_animacion_reutiliza_el_clip_si_sigue_valiendo(hecho: Contexto) -> None:
    c = Contador()
    hecho._proveedores[("video", "fake")] = c
    PasoAnimacion().run(hecho)
    assert sorted(x[0] for x in c.pedidos) == ["img_02.png", "img_06.png"]
    PasoAnimacion().run(hecho)
    assert len(c.pedidos) == 2  # nada cambio
    g = json.loads((hecho.carpeta / "guion.json").read_text())
    g["frases"][1]["animacion"] = None  # la 2 ya no se anima; la 6 cambia de accion
    g["frases"][5]["animacion"] = "the octopus waves"
    (hecho.carpeta / "guion.json").write_text(json.dumps(g))
    PasoAnimacion().run(hecho)
    assert [x[0] for x in c.pedidos[2:]] == ["img_06.png"]
    assert sorted(p.name for p in hecho.carpeta.glob("anim_*")) == ["anim_06.mp4"]
    assert segundos_clip(1.2) == 2 and segundos_clip(3.8) == 5


def test_montaje_genera_hoja_de_contactos(hecho: Contexto) -> None:
    pipeline.ejecutar(hecho)
    assert (hecho.carpeta / "reel.mp4").exists()
    hoja = hecho.carpeta / "hoja.png"
    assert hoja.exists()
    img = cv2.imread(str(hoja))
    assert img is not None
    assert img.shape[1] == 8 * 240


def test_montaje_sigue_si_falla_la_hoja(
    hecho: Contexto, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fallo(*_args: object) -> None:
        raise RuntimeError("boom")

    hecho.ruta("hoja.png").write_bytes(b"anterior")
    monkeypatch.setattr(montaje, "generar_hoja", fallo)
    with caplog.at_level("WARNING", logger="reelgen"):
        pipeline.ejecutar(hecho)
    assert (hecho.carpeta / "reel.mp4").exists()
    assert not (hecho.carpeta / "hoja.png").exists()
    assert "hoja.png" in caplog.text


def test_sin_remotion_instalado_error_accionable(
    hecho: Contexto, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.undo()  # quita tambien el render rapido de conftest
    monkeypatch.setattr(montaje, "raiz", lambda: hecho.carpeta)
    with pytest.raises(ConfigError, match="npm ci --prefix"):
        montaje.renderizar(hecho, {}, hecho.carpeta / "x.mp4")


@pytest.mark.integration
def test_render_real_con_remotion(hecho: Contexto) -> None:
    """Necesita `npm ci --prefix remotion`. ~15 s."""
    shutil.copy(hecho.ruta("voz.mp3"), montaje.raiz() / "assets/sfx/whoosh_1.mp3")
    (Path(os.environ["REELGEN_HOME"]) / "remotion").symlink_to(RAIZ / "remotion")
    pipeline.ejecutar(hecho)
    reel = hecho.carpeta / "reel.mp4"
    dims = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                           "stream=width,height", "-of", "csv=p=0", str(reel)],
                          capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
    assert dims == "1080,1920"
