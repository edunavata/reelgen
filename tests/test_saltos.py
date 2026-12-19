"""Regresion: dentro de una escena la camara se mueve de forma continua, sin saltos.

Monta un dry-run pequeno con escenas partidas en varios planos y golpes de zoom, mide el
movimiento entre fotogramas (tests/movimiento.py) y exige que, salvo en los cambios de escena,
ningun fotograma se aparte bruscamente del movimiento de sus vecinos.
"""

import statistics
import subprocess
from pathlib import Path

from movimiento import medir
from reelgen import pipeline
from reelgen.config import Secretos, cargar
from reelgen.pasos.montaje import PasoMontaje, receta_de

MAX_DESPLAZAMIENTO = 0.005  # fraccion del ancho (5 px a 1080); el redondeo a pixel da ~2 px
MAX_ZOOM = 0.008  # cambio relativo de escala respecto a los vecinos


def test_sin_saltos_dentro_de_una_escena(tmp_path: Path) -> None:
    cli = {s: {"proveedor": "fake"} for s in ("guion", "voz", "subtitulos", "edicion", "imagenes")}
    cli["montaje"] = {
        "ancho": 540, "alto": 960, "plano_max_s": 1.0, "musica": False, "sfx": False,
    }  # fmt: skip
    carpeta = pipeline.nueva_carpeta("los pulpos tienen tres corazones", cli, base=tmp_path)
    cfg = cargar(cli=cli, carpeta_video=carpeta).cfg
    ctx = pipeline.contexto(carpeta, cfg, Secretos(), interactivo=False, verboso=False)
    for paso in ("edicion", "imagenes"):  # todo menos el montaje
        pipeline.ejecutar(ctx, hasta=paso)
    # las imagenes falsas (barras verticales) no dejan medir el movimiento vertical y los
    # subtitulos cambian con cada palabra: textura aleatoria y sin texto
    for img in carpeta.glob("img_*.png"):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "nullsrc=s=1080x1920,geq=lum='random(1)*255':cb=128:cr=128,gblur=sigma=4",
             "-frames:v", "1", str(img)],
            check=True,
        )  # fmt: skip
    subs = carpeta / "subs.ass"
    subs.write_text(
        "".join(x for x in subs.read_text().splitlines(True) if not x.startswith("Dialogue:"))
    )
    PasoMontaje().run(ctx)
    receta = receta_de(ctx)
    escenas = [
        p for k, p in enumerate(receta.planos) if k == 0 or receta.planos[k - 1].escena != p.escena
    ]
    assert len(receta.planos) > len(escenas) and receta.golpes  # hay planos partidos y golpes
    cortes = {p.f0 for p in escenas}

    pasos = medir(carpeta / "reel.mp4")
    saltos = []
    for i, p in enumerate(pasos):
        if i + 1 in cortes:  # par que cruza un cambio de escena
            continue
        vecinos = [pasos[j] for j in range(max(0, i - 3), min(len(pasos), i + 4)) if j != i]
        dx = p.dx - statistics.median(v.dx for v in vecinos)
        dy = p.dy - statistics.median(v.dy for v in vecinos)
        dz = p.dz - statistics.median(v.dz for v in vecinos)
        if (dx**2 + dy**2) ** 0.5 > MAX_DESPLAZAMIENTO * cfg.montaje.ancho or abs(dz) > MAX_ZOOM:
            saltos.append(f"t={p.t:.2f}s dx={dx:.1f} dy={dy:.1f} dz={dz:.2%}")
    assert not saltos, "saltos dentro de una escena:\n" + "\n".join(saltos)
