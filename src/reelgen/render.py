"""Motor de render propio: el movimiento de camara de un plano, fotograma a fotograma, con
precision subpixel (OpenCV, interpolacion bilineal) y parallax opcional por mapa de profundidad.

Sustituye a zoompan, que recorta a pixel entero y hace temblar los paneos lentos y los zooms.
La ventana de camara sigue la misma convencion que tenia zoompan: zoom `z`, esquina (x, y) y
tamano (w/z, h/z) sobre la imagen ya encajada al tamano de salida.
"""

import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .config import MontajeCfg, ParallaxCfg
from .errores import ConfigError, ProviderError


@dataclass(kw_only=True)
class Camara:
    """Lo que el motor necesita de un plano (`montaje.Plano` lo cumple)."""

    frames: int
    mov: str
    ax: float
    ay: float
    p0: float = 0.0
    p1: float = 1.0
    fuerza: float = 1.0


def encajar(img: np.ndarray, w: int, h: int, interp: int = cv2.INTER_CUBIC) -> np.ndarray:
    """Escala para cubrir w x h y recorta al centro (como scale=increase + crop)."""
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = max(w, round(iw * s)), max(h, round(ih * s))
    r = cv2.resize(img, (nw, nh), interpolation=interp if s > 1 else cv2.INTER_AREA)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    return r[y0 : y0 + h, x0 : x0 + w]


def cargar_imagen(ruta: Path, w: int, h: int) -> np.ndarray:
    img = cv2.imread(str(ruta), cv2.IMREAD_COLOR)
    if img is None:
        raise ProviderError(f"No se puede leer {ruta.name}")
    return np.ascontiguousarray(encajar(img, w, h))


def cargar_mapa(ruta: Path, w: int, h: int, par: ParallaxCfg) -> np.ndarray | None:
    """Mapa listo para el parallax: centrado en la mediana, escalado a [-1, 1] (1 = primer
    plano) y suavizado. None si es casi uniforme: esa escena va sin parallax.

    Antes de suavizar se dilata (gana el primer plano): asi el estiramiento en los contornos cae
    sobre el fondo y no deforma al sujeto.
    """
    crudo = cv2.imread(str(ruta), cv2.IMREAD_UNCHANGED)
    if crudo is None:
        raise ConfigError(f"No se puede leer {ruta.name}: reel rehacer profundidad")
    if crudo.ndim == 3:
        crudo = crudo[..., 0]
    d = encajar(
        crudo.astype(np.float32) / (65535 if crudo.dtype == np.uint16 else 255),
        w,
        h,
        cv2.INTER_LINEAR,
    )
    lo, mediana, hi = np.percentile(d, [2, 50, 98])
    if hi - lo < par.umbral_uniforme:
        return None
    r = max(1, round(par.suavizado * w))
    d = cv2.dilate(d, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    d = cv2.GaussianBlur(d, (0, 0), r)
    out: np.ndarray = np.clip((d - mediana) / (hi - lo), -1, 1).astype(np.float32)
    return out


def retocar(img: np.ndarray, mapa: np.ndarray, par: ParallaxCfg) -> np.ndarray:
    """Profundidad de campo (el fondo se desenfoca segun el mapa; el primer plano, nitido) y
    vineta suave. Se aplica a la imagen fuente: el parallax mueve la imagen ya retocada."""
    h, w = img.shape[:2]
    out = img.astype(np.float32)
    if par.desenfoque > 0:
        fondo = cv2.GaussianBlur(out, (0, 0), par.desenfoque * w)
        # mapa en [-1, 1] (1 = primer plano): nitido desde 0,5, desenfoque completo en -1
        a = np.clip((0.5 - mapa) / 1.5, 0, 1)[..., None]
        out += (fondo - out) * a
    if par.vineta > 0:
        y, x = np.ogrid[-1 : 1 : h * 1j, -1 : 1 : w * 1j]
        r2 = (x * x + y * y) / 2  # 0 en el centro, 1 en las esquinas
        out *= (1 - par.vineta * r2 * r2)[..., None].astype(np.float32)
    res: np.ndarray = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    return res


def ventana(c: Camara, cfg: MontajeCfg, prog: float) -> tuple[float, float, float]:
    """(zoom, x, y) de la camara a `prog` (0-1) del recorrido de la escena."""
    w, h = cfg.ancho, cfg.alto
    a = cfg.zoom * c.fuerza
    if c.mov in ("zoom_in", "zoom_out"):
        z = 1 + a * (prog if c.mov == "zoom_in" else 1 - prog)
        return z, (w - w / z) * c.ax, (h - h / z) * c.ay
    if c.mov in ("pan_izq", "pan_der", "pan_arriba"):
        z = 1 + 1.5 * a
        mx, my = w - w / z, h - h / z
        if c.mov == "pan_der":
            return z, mx * prog, my * c.ay
        if c.mov == "pan_izq":
            return z, mx * (1 - prog), my * c.ay
        return z, mx * c.ax, my * (1 - prog)  # pan_arriba
    return 1.0, 0.0, 0.0  # fijo


def fotogramas(
    c: Camara, cfg: MontajeCfg, par: ParallaxCfg, img: np.ndarray, mapa: np.ndarray | None
) -> Iterator[np.ndarray]:
    """Fotogramas BGR (alto x ancho) del plano."""
    w, h = cfg.ancho, cfg.alto
    parallax = mapa is not None and c.mov != "fijo"
    # sobreescalado: el desplazamiento extra (como mucho amplitud/2 del ancho) cae dentro
    margen = 1 - par.amplitud if parallax else 1.0
    u = np.arange(w, dtype=np.float32) + 0.5
    v = np.arange(h, dtype=np.float32) + 0.5
    for i in range(c.frames):
        prog = c.p0 + (c.p1 - c.p0) * i / c.frames
        z, x, y = ventana(c, cfg, prog)
        s = margen / z  # px de la imagen por px de salida
        ox = x + (w / z) * (1 - margen) / 2  # la ventana encoge hacia su centro
        oy = y + (h / z) * (1 - margen) / 2
        m = np.array([[s, 0, ox + 0.5 * s - 0.5], [0, s, oy + 0.5 * s - 0.5]], np.float32)
        if not parallax:
            yield cv2.warpAffine(
                img, m, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_REPLICATE,
            )  # fmt: skip
            continue
        assert mapa is not None
        d = cv2.warpAffine(
            mapa, m, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )  # fmt: skip
        xb = (ox + u * s - 0.5)[None, :]
        yb = (oy + v * s - 0.5)[:, None]
        k = par.amplitud * w * s * (prog - 0.5) * d  # px de imagen; >0 en el primer plano
        if c.mov == "pan_der":
            mx, my = xb + k, np.broadcast_to(yb, (h, w))
        elif c.mov == "pan_izq":
            mx, my = xb - k, np.broadcast_to(yb, (h, w))
        elif c.mov == "pan_arriba":
            mx, my = np.broadcast_to(xb, (h, w)), yb - k
        else:  # zoom: el primer plano crece (o mengua) mas que el fondo, desde el centro
            cx, cy, r = ox + w * s / 2, oy + h * s / 2, w * s / 2
            f = (-k if c.mov == "zoom_in" else k) / r
            mx, my = xb + f * (xb - cx), yb + f * (yb - cy)
        yield cv2.remap(
            img, np.ascontiguousarray(mx, np.float32), np.ascontiguousarray(my, np.float32),
            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
        )  # fmt: skip


def escribir_clip(
    c: Camara,
    cfg: MontajeCfg,
    par: ParallaxCfg,
    img: np.ndarray,
    mapa: np.ndarray | None,
    destino: Path,
) -> None:
    """Codifica el plano con el movimiento de camara."""
    codificar(fotogramas(c, cfg, par, img, mapa), cfg, destino)


def codificar(frames: Iterator[np.ndarray], cfg: MontajeCfg, destino: Path) -> None:
    """Codifica fotogramas BGR. Todos los clips salen con el mismo codec, tamano, fps, pix_fmt y
    timebase: se concatenan sin recodificar. crf bajo: se vuelven a codificar en la pasada final."""
    cmd = [
        "ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{cfg.ancho}x{cfg.alto}",
        "-r", str(cfg.fps), "-i", "pipe:0",
        "-c:v", "libx264", "-preset", cfg.preset, "-crf", str(CRF_CLIP),
        "-pix_fmt", "yuv420p", "-video_track_timescale", str(cfg.fps * 512),
        str(destino),
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fr in frames:
            proc.stdin.write(fr.tobytes())
    except BrokenPipeError:
        pass  # ffmpeg ha muerto: su error sale abajo
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
    if proc.wait() != 0:
        raise ProviderError(f"ffmpeg fallo al codificar {destino.name}: {err.strip()[-500:]}")


CRF_CLIP = 12  # casi sin perdidas: la pasada final es la que comprime
