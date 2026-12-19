"""Mide el movimiento de camara entre fotogramas consecutivos de un video.

Flujo optico (OpenCV) en dos franjas alejadas del texto, arriba y abajo, y una semejanza ajustada
a ese flujo: su traslacion en el centro de la imagen y su cambio de escala. Sirve de diagnostico
(`python tests/movimiento.py <video>`) y para el test de regresion de saltos.
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ESCALA = 2  # se analiza a media resolucion


@dataclass
class Paso:
    t: float  # instante del segundo fotograma del par
    dx: float  # px a resolucion completa
    dy: float
    dz: float  # cambio relativo de escala (0.01 = 1 %)
    pico: float  # fraccion de puntos que siguen la semejanza (bajo = corte de imagen)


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
    return np.frombuffer(crudo, np.uint8).reshape(-1, h, w), int(num) / int(den)


def _par(a: np.ndarray, b: np.ndarray, pts: np.ndarray, c: np.ndarray) -> tuple[float, ...]:
    """(dx, dy, dz, calidad) de b respecto a a: flujo de Lucas-Kanade en los puntos y ajuste de
    una semejanza (escala + giro + traslacion) con RANSAC. Precision de centesimas de pixel, sin
    el sesgo hacia el pixel entero de la correlacion de fase."""
    sig, st, _ = cv2.calcOpticalFlowPyrLK(
        a, b, pts, None, winSize=(21, 21), maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 50, 0.001),
    )  # fmt: skip
    ok = st.ravel() == 1
    if ok.sum() < 8:
        return 0.0, 0.0, 0.0, 0.0
    m, dentro = cv2.estimateAffinePartial2D(
        pts[ok], sig[ok], method=cv2.RANSAC, ransacReprojThreshold=0.5
    )
    if m is None:
        return 0.0, 0.0, 0.0, 0.0
    escala = float(np.hypot(m[0, 0], m[1, 0]))
    dx, dy = m @ np.array([c[0], c[1], 1.0]) - c  # traslacion del centro de la imagen
    return float(dx), float(dy), escala - 1, float(dentro.mean() * ok.mean())


def medir(video: Path) -> list[Paso]:
    fr, fps = fotogramas(video)
    _, h, w = fr.shape
    # zonas arriba (sobre los subtitulos) y abajo (bajo ellos), lejos del centro para ver el zoom
    zonas = [(0.08, 0.32), (0.70, 0.94)]
    xs = np.arange(w * 0.06, w * 0.94, 6)
    pts = np.array(
        [(x, y) for y0, y1 in zonas for y in np.arange(h * y0, h * y1, 6) for x in xs], np.float32
    ).reshape(-1, 1, 2)
    c = np.array([w / 2, h / 2])
    out: list[Paso] = []
    for i in range(1, len(fr)):
        dx, dy, dz, q = _par(fr[i - 1], fr[i], pts, c)
        out.append(Paso(i / fps, dx * ESCALA, dy * ESCALA, dz, q))
    return out


if __name__ == "__main__":
    for p in medir(Path(sys.argv[1])):
        print(f"{p.t:7.3f} dx={p.dx:7.2f} dy={p.dy:7.2f} dz={p.dz * 100:6.3f}% pico={p.pico:.2f}")
