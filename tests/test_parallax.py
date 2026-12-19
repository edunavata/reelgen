"""Parallax: con el mapa de la profundidad falsa (arriba lejos, abajo cerca) el primer plano se
mueve mas que el fondo, sin bordes a la vista; con un mapa casi uniforme, movimiento plano."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from movimiento import _par
from reelgen.config import MontajeCfg, ParallaxCfg
from reelgen.pasos.profundidad import normalizar
from reelgen.providers.depth.fake import FakeDepth
from reelgen.render import Camara, cargar_mapa, fotogramas

CFG = MontajeCfg(ancho=360, alto=640)
PAR = ParallaxCfg()


@pytest.fixture
def escena(tmp_path: Path) -> tuple[np.ndarray, Path]:
    """Textura aleatoria (para seguir el movimiento) y su mapa de la profundidad falsa."""
    rng = np.random.default_rng(1)
    img = cv2.GaussianBlur(rng.integers(0, 256, (640, 360, 3), dtype=np.uint8), (0, 0), 1.5)
    cv2.imwrite(str(tmp_path / "img.png"), img)
    d = normalizar(FakeDepth().estimar(tmp_path / "img.png"))
    cv2.imwrite(str(tmp_path / "prof.png"), np.round(d * 65535).astype(np.uint16))
    return img, tmp_path / "prof.png"


def _franjas(frames: list[np.ndarray]) -> dict[str, tuple[float, float, float]]:
    """Movimiento medio por fotograma (dx, dy, dz) en una franja de arriba y otra de abajo."""
    out = {}
    for nombre, (y0, y1) in {"arriba": (0.08, 0.3), "abajo": (0.7, 0.92)}.items():
        h, w = CFG.alto, CFG.ancho
        pts = np.array(
            [(x, y) for y in np.arange(h * y0, h * y1, 5) for x in np.arange(20, w - 20, 5)],
            np.float32,
        ).reshape(-1, 1, 2)
        c = np.array([w / 2, h * (y0 + y1) / 2])
        g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
        m = np.array([_par(a, b, pts, c)[:3] for a, b in zip(g, g[1:], strict=False)])
        out[nombre] = tuple(float(v) for v in m.mean(axis=0))
    return out


@pytest.mark.parametrize("mov, eje", [("pan_der", 0), ("pan_izq", 0), ("pan_arriba", 1)])
def test_en_los_paneos_el_primer_plano_se_desplaza_mas_que_el_fondo(
    escena: tuple[np.ndarray, Path], mov: str, eje: int
) -> None:
    img, prof = escena
    cam = Camara(frames=30, mov=mov, ax=0.5, ay=0.5)
    mapa = cargar_mapa(prof, CFG.ancho, CFG.alto, PAR)
    assert mapa is not None
    con = _franjas(list(fotogramas(cam, CFG, PAR, img, mapa)))
    sin = _franjas(list(fotogramas(cam, CFG, PAR, img, None)))
    cerca, lejos = abs(con["abajo"][eje]), abs(con["arriba"][eje])
    # el primer plano (abajo) corre mas: con la amplitud por defecto, ~0,2 px por fotograma aqui
    assert cerca - lejos > 0.1 and lejos > 0.5, con
    assert np.sign(con["abajo"][eje]) == np.sign(sin["abajo"][eje])  # en el mismo sentido
    assert abs(abs(sin["abajo"][eje]) - abs(sin["arriba"][eje])) < 0.05  # plano: igual


def test_en_el_zoom_el_primer_plano_crece_mas_que_el_fondo(
    escena: tuple[np.ndarray, Path],
) -> None:
    img, prof = escena
    mapa = cargar_mapa(prof, CFG.ancho, CFG.alto, PAR)
    for mov, signo in (("zoom_in", 1), ("zoom_out", -1)):
        cam = Camara(frames=30, mov=mov, ax=0.5, ay=0.5)
        con = _franjas(list(fotogramas(cam, CFG, PAR, img, mapa)))
        assert signo * con["abajo"][2] > 1.3 * signo * con["arriba"][2] > 0, (mov, con)


def test_con_parallax_no_se_ven_los_bordes(escena: tuple[np.ndarray, Path]) -> None:
    img, prof = escena
    marco = img.copy()
    marco[:3], marco[-3:], marco[:, :3], marco[:, -3:] = 0, 0, 0, 0  # borde negro de 3 px
    marco[3:-3, 3:-3] = np.maximum(marco[3:-3, 3:-3], 40)
    mapa = cargar_mapa(prof, CFG.ancho, CFG.alto, PAR.model_copy(update={"amplitud": 0.05}))
    par = PAR.model_copy(update={"amplitud": 0.05})
    for mov in ("pan_der", "pan_izq", "pan_arriba", "zoom_in", "zoom_out"):
        cam = Camara(frames=20, mov=mov, ax=0.5, ay=0.5)
        frames = list(fotogramas(cam, CFG, par, marco, mapa))
        assert min(int(f.min()) for f in frames) >= 30, mov  # nunca asoma el borde
    plano = list(
        fotogramas(Camara(frames=20, mov="pan_der", ax=0.5, ay=0.5), CFG, par, marco, None)
    )
    assert int(plano[0].min()) < 30  # sin parallax el paneo empieza en el borde: el test ve bordes


def test_mapa_casi_uniforme_va_sin_parallax(tmp_path: Path) -> None:
    casi = (
        np.full((640, 360), 0.8, np.float32) + np.linspace(0, 0.05, 640, dtype=np.float32)[:, None]
    )
    cv2.imwrite(str(tmp_path / "p.png"), np.round(casi * 65535).astype(np.uint16))
    assert cargar_mapa(tmp_path / "p.png", 360, 640, PAR) is None
    sensible = PAR.model_copy(update={"umbral_uniforme": 0.01})
    assert cargar_mapa(tmp_path / "p.png", 360, 640, sensible) is not None


@pytest.mark.integration
def test_depth_anything_da_un_mapa_del_tamano_de_la_imagen(tmp_path: Path) -> None:
    pytest.importorskip("transformers")
    from reelgen.config import Config
    from reelgen.providers.depth.depth_anything import DepthAnything

    rng = np.random.default_rng(2)
    cv2.imwrite(str(tmp_path / "i.png"), rng.integers(0, 256, (400, 225, 3), dtype=np.uint8))
    d = DepthAnything(cfg=Config()).estimar(tmp_path / "i.png")
    assert d.shape == (400, 225) and np.isfinite(d).all() and d.max() > 0
