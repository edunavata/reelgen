"""Mide el movimiento de camara entre fotogramas consecutivos de un video.

Correlacion de fase (numpy) en cuatro parches alejados del texto: la media de sus desplazamientos
es la traslacion y su divergencia respecto al centro, el cambio de zoom. Sirve de diagnostico
(`python tests/movimiento.py <video>`) y para el test de regresion de saltos.
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ESCALA = 2  # se analiza a media resolucion


@dataclass
class Paso:
    t: float  # instante del segundo fotograma del par
    dx: float  # px a resolucion completa
    dy: float
    dz: float  # cambio relativo de escala (0.01 = 1 %)
    pico: float  # calidad de la correlacion (bajo = corte de imagen)


def fotogramas(video: Path) -> tuple[np.ndarray, float]:
    """Todos los fotogramas en gris a media resolucion, y los fps."""
    sonda = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True,
    ).stdout.split(",")  # fmt: skip
    w, h = int(sonda[0]) // ESCALA, int(sonda[1]) // ESCALA
    num, den = sonda[2].strip().split("/")
    crudo = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"scale={w}:{h}",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    return np.frombuffer(crudo, np.uint8).reshape(-1, h, w).astype(np.float32), int(num) / int(den)


def _fase(a: np.ndarray, b: np.ndarray, ventana: np.ndarray) -> tuple[float, float, float]:
    """Desplazamiento (dx, dy) de b respecto a a, con precision subpixel, y altura del pico."""
    fa, fb = np.fft.fft2((a - a.mean()) * ventana), np.fft.fft2((b - b.mean()) * ventana)
    r = fb * np.conj(fa)
    c = np.fft.ifft2(r / (np.abs(r) + 1e-9)).real
    py, px = np.unravel_index(np.argmax(c), c.shape)
    n = c.shape[0]

    def fino(m1: float, m0: float, p1: float) -> float:  # parabola en torno al pico
        d = m1 - 2 * m0 + p1
        return 0.0 if d == 0 else 0.5 * (m1 - p1) / d

    ox = fino(c[py, px - 1], c[py, px], c[py, (px + 1) % n])
    oy = fino(c[py - 1, px], c[py, px], c[(py + 1) % n, px])
    dx = (px + ox + n / 2) % n - n / 2
    dy = (py + oy + n / 2) % n - n / 2
    return dx, dy, float(c[py, px])


def medir(video: Path) -> list[Paso]:
    fr, fps = fotogramas(video)
    _, h, w = fr.shape
    # parches arriba (sobre los subtitulos) y abajo (bajo ellos), lejos del centro para ver el zoom
    centros = [(w * 0.25, h * 0.2), (w * 0.75, h * 0.2), (w * 0.25, h * 0.82), (w * 0.75, h * 0.82)]
    cx, cy = w / 2, h / 2
    lado = w // 3  # parche (px a media resolucion)
    ventana = np.outer(np.hanning(lado), np.hanning(lado)).astype(np.float32)
    rel = np.array([(x - cx, y - cy) for x, y in centros])
    out: list[Paso] = []
    for i in range(1, len(fr)):
        sh, picos = [], []
        for x, y in centros:
            y0, x0 = int(y - lado / 2), int(x - lado / 2)
            a = fr[i - 1, y0 : y0 + lado, x0 : x0 + lado]
            b = fr[i, y0 : y0 + lado, x0 : x0 + lado]
            dx, dy, p = _fase(a, b, ventana)
            sh.append((dx, dy))
            picos.append(p)
        s = np.array(sh)
        t = s.mean(axis=0)
        dz = float(((s - t) * rel).sum() / (rel**2).sum())  # ajuste por minimos cuadrados
        out.append(Paso(i / fps, t[0] * ESCALA, t[1] * ESCALA, dz, float(np.median(picos))))
    return out


if __name__ == "__main__":
    for p in medir(Path(sys.argv[1])):
        print(f"{p.t:7.3f} dx={p.dx:7.2f} dy={p.dy:7.2f} dz={p.dz * 100:6.3f}% pico={p.pico:.2f}")
