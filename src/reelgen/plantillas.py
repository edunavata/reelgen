"""Escenas animadas con codigo (Pillow) en vez de con una imagen: `lista_escrita` (lineas que se
escriben a mano en una libreta, con un lapiz que sigue la escritura), `tachado` (una lista en la
que se van tachando elementos) y `contador` (un numero que sube hasta un valor).

El fondo de la libreta (`plantillas/libreta/fondo.png`) se genero una vez con el modelo de imagen
y se reutiliza; el rectangulo de la hoja esta en `plantillas/libreta/pagina.json`. Los tiempos de
cada linea (segundos desde el inicio de la escena) los calcula el montaje a partir de la voz.
"""

import json
import math
import subprocess
import unicodedata
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import MontajeCfg
from .errores import ConfigError
from .modelos import Palabra

VERSION = 2  # sube si cambia lo que se dibuja: invalida los clips animados
TINTA = (32, 44, 96, 255)  # azul boligrafo (RGBA)
ROJO = (196, 30, 36, 255)
AMARILLO = (255, 212, 0)
ESCRITURA_MAX_S = 1.1  # lo que tarda como mucho en escribirse una linea
TACHADO_S = 0.45
ZONA_LIBRE = 0.56  # la lista no baja de aqui (fraccion del alto): debajo van los subtitulos


def dir_plantillas() -> Path:
    """Recursos del codigo (no config del usuario): junto al paquete, no en REELGEN_HOME."""
    return Path(__file__).resolve().parents[2] / "plantillas"


def norm(w: str) -> str:
    s = unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()
    return "".join(c for c in s if c.isalnum())


def tiempos_de_lineas(lineas: list[str], pals: list[Palabra], t0: float, dur: float) -> list[float]:
    """Cuando empieza cada linea (s desde `t0`, el inicio de la escena): cuando la voz dice una de
    sus palabras (en orden); las que no se encuentran se reparten en el hueco que les toca."""
    hechos: list[float | None] = []
    cursor = 0
    for linea in lineas:
        claves = {n for w in linea.split() if len(n := norm(w)) >= 3}
        t = None
        for k in range(cursor, len(pals)):
            n = norm(pals[k].w)
            if n in claves or any(len(c) >= 5 and n[:5] == c[:5] for c in claves):
                t, cursor = max(0.0, pals[k].ini - t0 - 0.15), k + 1
                break
        hechos.append(t)
    out: list[float] = []
    for i, t in enumerate(hechos):
        previo = out[-1] if out else -0.3
        out.append(max(t if t is not None else dur * 0.85 * i / len(lineas), previo + 0.3))
    return [min(t, max(0.0, dur - 0.3)) for t in out]


# --- recursos -------------------------------------------------------------------------------


@cache
def fuente(nombre: str, tamano: int) -> ImageFont.FreeTypeFont:
    """`nombre`: fichero de plantillas/fuentes/ o una familia de fontconfig ("DejaVu Sans:bold")."""
    propia = dir_plantillas() / "fuentes" / nombre
    if propia.exists():
        return ImageFont.truetype(str(propia), tamano)
    try:
        ruta = subprocess.run(
            ["fc-match", "-f", "%{file}", nombre],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return ImageFont.truetype(ruta, tamano)
    except (OSError, subprocess.CalledProcessError) as e:
        raise ConfigError(f"No encuentro la fuente {nombre!r} (fc-match): {e}") from e


def manuscrita(tamano: int) -> ImageFont.FreeTypeFont:
    f = fuente("Caveat.ttf", tamano)
    try:
        f.set_variation_by_name("Bold")
    except (OSError, ValueError, AttributeError):
        pass  # fuente sin variaciones: se queda la normal
    return f


@cache
def libreta(w: int, h: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Fondo encajado a w x h y el rectangulo de la hoja en esas coordenadas."""
    d = dir_plantillas() / "libreta"
    try:
        img = Image.open(d / "fondo.png").convert("RGB")
        meta = json.loads((d / "pagina.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ConfigError(f"Falta la plantilla de la libreta en {d}: {e}") from e
    s = max(w / img.width, h / img.height)
    nw, nh = round(img.width * s), round(img.height * s)
    ox, oy = (nw - w) // 2, (nh - h) // 2
    fondo = img.resize((nw, nh), Image.Resampling.LANCZOS).crop((ox, oy, ox + w, oy + h))
    x0, y0, x1, y1 = meta["pagina"]
    return fondo, (round(x0 * s) - ox, round(y0 * s) - oy, round(x1 * s) - ox, round(y1 * s) - oy)


@cache
def lapiz(largo: int) -> tuple[Image.Image, tuple[int, int]]:
    """Lapiz inclinado (RGBA) y la posicion de su punta dentro de la imagen."""
    # punta arriba a la izquierda y el cuerpo hacia abajo a la derecha (mano diestra): no tapa
    # lo ya escrito
    a = math.radians(58)
    u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))  # eje y perpendicular
    ancho = largo * 0.11
    margen = 20
    tw = round(largo * math.cos(a) + ancho) + 2 * margen
    th = round(largo * math.sin(a) + ancho) + 2 * margen
    punta = (margen + round(ancho / 2), margen)
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    dib = ImageDraw.Draw(img)

    def p(t: float, s: float) -> tuple[float, float]:  # t a lo largo, s de lado
        return punta[0] + u[0] * t + v[0] * s, punta[1] + u[1] * t + v[1] * s

    cono, mina = largo * 0.16, largo * 0.05
    goma = largo * 0.86
    sombra = [(x + 10, y + 6) for x, y in (p(0, 0), p(cono, -ancho / 2), p(largo, -ancho / 2),
                                            p(largo, ancho / 2), p(cono, ancho / 2))]  # fmt: skip
    dib.polygon(sombra, fill=(0, 0, 0, 60))
    dib.polygon([p(0, 0), p(cono, -ancho / 2), p(cono, ancho / 2)], fill=(226, 190, 140, 255))
    dib.polygon([p(0, 0), p(mina, -ancho * 0.16), p(mina, ancho * 0.16)], fill=(50, 50, 55, 255))
    dib.polygon([p(cono, -ancho / 2), p(goma, -ancho / 2), p(goma, ancho / 2), p(cono, ancho / 2)],
                fill=(247, 190, 30, 255))  # fmt: skip
    dib.line([p(cono, 0), p(goma, 0)], fill=(220, 160, 20, 255), width=max(1, round(ancho / 6)))
    dib.polygon([p(goma, -ancho / 2), p(goma + largo * 0.04, -ancho / 2),
                 p(goma + largo * 0.04, ancho / 2), p(goma, ancho / 2)], fill=(170, 170, 175, 255))  # fmt: skip
    dib.polygon([p(goma + largo * 0.04, -ancho / 2), p(largo, -ancho / 2), p(largo, ancho / 2),
                 p(goma + largo * 0.04, ancho / 2)], fill=(236, 120, 130, 255))  # fmt: skip
    return img, punta


# --- dibujo ---------------------------------------------------------------------------------


class Trazo:
    """Algo que se dibuja de izquierda a derecha entre `t` y `t + d` (una linea escrita o una
    raya de tachado): su capa RGBA, su caja y la altura a la que va la punta del lapiz."""

    def __init__(self, capa: Image.Image, caja: tuple[int, int, int, int], y_punta: int,
                 t: float, d: float) -> None:  # fmt: skip
        self.capa, self.caja, self.y_punta, self.t, self.d = capa, caja, y_punta, t, d

    def progreso(self, t: float) -> float:
        return min(1.0, max(0.0, (t - self.t) / self.d))


def _maquetar(
    lineas: list[str], hoja: tuple[int, int, int, int], alto: int
) -> tuple[ImageFont.FreeTypeFont, list[tuple[int, int]], int]:
    """Fuente que cabe en la hoja, por encima de los subtitulos, y (x, y de la linea base) de
    cada linea."""
    x0, y0, x1, y1 = hoja
    izq, der = x0 + round((x1 - x0) * 0.13), x1 - round((x1 - x0) * 0.06)
    arriba = y0 + round((y1 - y0) * 0.12)
    abajo = min(y1, round(alto * ZONA_LIBRE))
    alto_linea = min(150, round((abajo - arriba) / max(len(lineas), 3)))
    tam = round(alto_linea * 0.9)
    while tam > 30 and max(manuscrita(tam).getlength(x) for x in lineas) > der - izq:
        tam -= 4
    return (
        manuscrita(tam),
        [(izq, arriba + alto_linea * (k + 1)) for k in range(len(lineas))],
        alto_linea,
    )


def _capa_texto(w: int, h: int, texto: str, f: ImageFont.FreeTypeFont, xy: tuple[int, int],
                color: tuple[int, int, int, int]) -> tuple[Image.Image, tuple[int, int, int, int]]:  # fmt: skip
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(capa).text(xy, texto, font=f, fill=color, anchor="ls")
    caja = capa.getbbox() or (xy[0], xy[1] - 10, xy[0] + 10, xy[1])
    return capa, caja


def _capa_raya(w: int, h: int, caja: tuple[int, int, int, int], grosor: int,
               semilla: int) -> tuple[Image.Image, tuple[int, int, int, int], int]:  # fmt: skip
    """Raya de rotulador algo ondulada a media altura del texto."""
    x0, y0, x1, y1 = caja
    ym = (y0 + y1) // 2 + 4
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pts = [
        (x0 - 12 + (x1 - x0 + 24) * k / 24, ym + 5 * math.sin(k * 0.9 + semilla) - 6 * k / 24)
        for k in range(25)
    ]
    ImageDraw.Draw(capa).line(pts, fill=ROJO, width=grosor, joint="curve")
    caja_r = capa.getbbox() or caja
    return capa, caja_r, ym


def _componer(
    fondo: np.ndarray, trazos: list[Trazo], t: float
) -> tuple[np.ndarray, tuple[int, int] | None]:
    """Fondo + la parte ya dibujada de cada trazo; y donde esta la punta del lapiz (o None)."""
    out = fondo.copy()
    punta = None
    for tr in trazos:
        p = tr.progreso(t)
        if p <= 0:
            continue
        x0, y0, x1, y1 = tr.caja
        xr = x0 + round((x1 - x0) * p)
        if xr <= x0:
            continue
        trozo = np.asarray(tr.capa.crop((x0, y0, xr, y1)), dtype=np.float32)
        a = trozo[..., 3:4] / 255.0
        zona = out[y0:y1, x0:xr].astype(np.float32)
        out[y0:y1, x0:xr] = (zona * (1 - a) + trozo[..., :3] * a + 0.5).astype(np.uint8)
        if p < 1 or punta is None or t < tr.t + tr.d + 0.6:
            wiggle = round(6 * math.sin(t * 38)) if p < 1 else 0
            punta = (xr, tr.y_punta + wiggle)
    return out, punta


def _con_lapiz(img: np.ndarray, punta: tuple[int, int] | None, largo: int) -> np.ndarray:
    if punta is None:
        return img
    sprite, (px, py) = lapiz(largo)
    base = Image.fromarray(img)
    base.paste(sprite, (punta[0] - px, punta[1] - py), sprite)  # recorta solo en los bordes
    return np.asarray(base)


def _lista(anim: dict[str, Any], w: int, h: int, tachar: bool) -> tuple[np.ndarray, list[Trazo]]:
    fondo_img, hoja = libreta(w, h)
    lineas: list[str] = anim["lineas"]
    tiempos: list[float] = anim["tiempos"]
    dur: float = anim["dur"]
    f, posiciones, alto = _maquetar(lineas, hoja, h)
    fondo = fondo_img.convert("RGBA")
    dib = ImageDraw.Draw(fondo)
    x0, _, x1, _ = hoja
    for _, yb in posiciones:  # renglones tenues
        dib.line([(x0 + 40, yb + 8), (x1 - 20, yb + 8)], fill=(120, 150, 190, 70), width=3)
    trazos: list[Trazo] = []
    for k, (texto, xy) in enumerate(zip(lineas, posiciones, strict=True)):
        capa, caja = _capa_texto(w, h, texto, f, xy, TINTA)
        siguiente = tiempos[k + 1] if k + 1 < len(tiempos) else dur
        if tachar:  # la lista ya esta escrita; se tacha cada elemento a su tiempo
            fondo.alpha_composite(capa)
            raya, caja_r, ym = _capa_raya(w, h, caja, max(6, alto // 12), k)
            trazos.append(Trazo(raya, caja_r, ym, tiempos[k], TACHADO_S))
        else:
            d = min(
                ESCRITURA_MAX_S,
                0.05 * len(texto) + 0.25,
                max(0.25, (siguiente - tiempos[k]) * 0.85),
            )
            trazos.append(Trazo(capa, caja, xy[1] - alto // 6, tiempos[k], d))
    return np.asarray(fondo.convert("RGB")).copy(), trazos


def _numero(v: float, decimales: int) -> str:
    s = f"{v:,.{decimales}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")  # 1.234,5


def fondo_contador(w: int, h: int) -> Image.Image:
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    luz = np.clip(1 - np.sqrt(x * x * 0.6 + (y - 0.42) ** 2 * 2.2), 0, 1)
    base = 14 + 34 * luz
    rgb = np.stack([base * 1.05, base * 0.98, base * 0.85], axis=-1)
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))


def fotogramas(anim: dict[str, Any], f0: int, frames: int, cfg: MontajeCfg) -> Iterator[np.ndarray]:
    """Fotogramas BGR del tramo [f0, f0 + frames) de la escena animada (f0 relativo a su inicio)."""
    w, h, fps = cfg.ancho, cfg.alto, cfg.fps
    if anim["plantilla"] == "contador":
        fondo = fondo_contador(w, h)
        desde, hasta, dur = float(anim["desde"]), float(anim["hasta"]), float(anim["dur"])
        dec = 0 if desde.is_integer() and hasta.is_integer() else 1
        f_num = fuente("DejaVu Sans:bold", round(w * 0.30 if abs(hasta) < 1000 else w * 0.2))
        f_eti = fuente("DejaVu Sans:bold", round(w * 0.075))
        final = _numero(hasta, dec)
        while f_num.getlength(final) > w * 0.86 and f_num.size > 40:
            f_num = fuente("DejaVu Sans:bold", f_num.size - 10)
        for i in range(frames):
            t = (f0 + i) / fps
            x = min(1.0, t / max(0.3, dur * 0.7))
            v = desde + (hasta - desde) * (1 - (1 - x) ** 3)
            img = fondo.copy()
            dib = ImageDraw.Draw(img)
            dib.text((w // 2, round(h * 0.46)), _numero(v, dec), font=f_num, fill=AMARILLO,
                     anchor="mm", stroke_width=6, stroke_fill=(0, 0, 0))  # fmt: skip
            if anim.get("etiqueta"):
                dib.text((w // 2, round(h * 0.46 + f_num.size * 0.75)), str(anim["etiqueta"]).upper(),
                         font=f_eti, fill=(245, 245, 245), anchor="mt")  # fmt: skip
            yield np.ascontiguousarray(np.asarray(img)[..., ::-1])
        return
    hoja, trazos = _lista(anim, w, h, tachar=anim["plantilla"] == "tachado")
    largo = round(w * 0.42)
    for i in range(frames):
        cuadro, punta = _componer(hoja, trazos, (f0 + i) / fps)
        yield np.ascontiguousarray(_con_lapiz(cuadro, punta, largo)[..., ::-1])
