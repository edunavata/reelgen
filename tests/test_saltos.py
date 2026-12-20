"""Regresion: dentro de una escena la camara se mueve de forma continua, sin saltos ni temblor.

Monta un dry-run pequeno con escenas partidas en varios planos y golpes de zoom, mide el
movimiento entre fotogramas (tests/movimiento.py) y exige que, salvo en los cambios de escena,
ningun fotograma se aparte del movimiento de sus vecinos. El motor propio interpola con precision
subpixel: los paneos avanzan a velocidad constante (zoompan alternaba 1,1 / 1,1 / 0,3 px).
"""

import statistics
import subprocess
from pathlib import Path

import pytest

from movimiento import Paso, medir
from reelgen import pipeline
from reelgen.config import Secretos, cargar
from reelgen.pasos.base import Contexto
from reelgen.pasos.montaje import PasoMontaje, Receta, receta_de
from reelgen.providers.llm import fake
from reelgen.providers.llm.fake import storyboard

# respecto a la mediana de los 6 fotogramas vecinos
MAX_DESPLAZAMIENTO = 0.0015  # fraccion del ancho (1,6 px a 1080; zoompan necesitaba 5 px)
MAX_ZOOM = 0.0015  # cambio relativo de escala, fuera de los golpes (zoompan: 0,8 %)
MAX_TEMBLOR = 0.0002  # desviacion tipica de la velocidad de un paneo (0,2 px a 1080; zoompan ~0,4)


@pytest.fixture(autouse=True)
def sin_recursos(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los carteles y las escenas animadas (el lapiz) cambian la imagen a proposito."""
    monkeypatch.setattr(fake, "EXTRAS", {})


def montar_dry_run(tmp_path: Path, movimiento: str) -> tuple[Contexto, Receta, list[Paso]]:
    cli = {
        s: {"proveedor": "fake"}
        for s in ("guion", "voz", "subtitulos", "edicion", "imagenes", "profundidad")
    }
    cli["montaje"] = {
        "ancho": 540, "alto": 960, "plano_max_s": 1.0, "musica": False, "sfx": False,
        "movimiento": movimiento,
    }  # fmt: skip
    carpeta = pipeline.nueva_carpeta("los pulpos tienen tres corazones", cli, base=tmp_path)
    cfg = cargar(cli=cli, carpeta_video=carpeta).cfg
    ctx = pipeline.contexto(carpeta, cfg, Secretos(), interactivo=False, verboso=False)
    for paso in ("edicion", "imagenes"):  # todo menos profundidad y montaje
        pipeline.ejecutar(ctx, hasta=paso)
    # las imagenes falsas (barras verticales) no dejan medir el movimiento vertical y los
    # subtitulos cambian con cada palabra: textura aleatoria y sin texto
    for img in carpeta.glob("img_*.png"):
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
             "nullsrc=s=1080x1920,geq=lum='random(1)*255':cb=128:cr=128,gblur=sigma=4",
             "-frames:v", "1", str(img)],
            check=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    subs = carpeta / "subs.ass"
    subs.write_text(
        "".join(x for x in subs.read_text().splitlines(True) if not x.startswith("Dialogue:"))
    )
    pipeline.ejecutar(ctx, hasta="profundidad")
    PasoMontaje().run(ctx)
    return ctx, receta_de(ctx), medir(carpeta / "reel.mp4")


@pytest.mark.parametrize("movimiento", ["parallax", "plano"])
def test_sin_saltos_dentro_de_una_escena(tmp_path: Path, movimiento: str) -> None:
    ctx, receta, pasos = montar_dry_run(tmp_path, movimiento)
    escenas = [
        p for k, p in enumerate(receta.planos) if k == 0 or receta.planos[k - 1].escena != p.escena
    ]
    assert len(receta.planos) > len(escenas) and receta.golpes  # hay planos partidos y golpes
    # con parallax, solo las escenas que el storyboard marca (mapa plano: sin parallax)
    con = [e for e, x in enumerate(storyboard()["escenas"]) if x["parallax"]]
    esperado = con if movimiento == "parallax" else []
    assert sorted({p.escena for p in receta.planos if p.mapa}) == esperado
    cortes = {p.f0 for p in escenas}
    ancho, d = ctx.cfg.montaje.ancho, ctx.cfg.montaje.punch_s

    def en_golpe(t: float) -> bool:  # el pulso cambia de escala a proposito
        return any(a - d / 4 - 0.05 <= t <= a + 3 * d / 4 + 0.05 for a in receta.golpes)

    saltos = []
    for i, p in enumerate(pasos):
        if i + 1 in cortes or i == 0:  # par que cruza un cambio de escena (o el primero, que
            continue  # x264 suele dar casi igual al segundo)
        vecinos = [pasos[j] for j in range(max(1, i - 3), min(len(pasos), i + 4)) if j != i]
        dx = p.dx - statistics.median(v.dx for v in vecinos)
        dy = p.dy - statistics.median(v.dy for v in vecinos)
        dz = 0.0 if en_golpe(p.t) else p.dz - statistics.median(v.dz for v in vecinos)
        if (dx**2 + dy**2) ** 0.5 > MAX_DESPLAZAMIENTO * ancho or abs(dz) > MAX_ZOOM:
            saltos.append(f"t={p.t:.2f}s dx={dx:.2f} dy={dy:.2f} dz={dz:.3%}")
    assert not saltos, "saltos dentro de una escena:\n" + "\n".join(saltos)

    temblor = []
    for e in escenas:
        if not e.mov.startswith("pan_"):
            continue
        ps = [p for p in receta.planos if p.escena == e.escena]
        tramo = [x for x in pasos[ps[0].f0 : ps[-1].f0 + ps[-1].frames - 1] if not en_golpe(x.t)]
        v = [x.dy if e.mov == "pan_arriba" else x.dx for x in tramo]
        if statistics.pstdev(v) > MAX_TEMBLOR * ancho:
            temblor.append(
                f"escena {e.escena + 1} ({e.mov}): {statistics.mean(v):.2f} px +- {statistics.pstdev(v):.2f}"
            )
    assert not temblor, "paneos con velocidad irregular:\n" + "\n".join(temblor)
