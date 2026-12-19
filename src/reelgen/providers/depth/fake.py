"""Profundidad falsa: degradado vertical, arriba lejos y abajo cerca (como un suelo hacia la camara)."""

from pathlib import Path

import cv2
import numpy as np

from ...errores import ProviderError


class FakeDepth:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def estimar(self, imagen: Path) -> np.ndarray:
        img = cv2.imread(str(imagen), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ProviderError(f"No se puede leer {imagen.name}")
        h, w = img.shape[:2]
        return np.repeat(np.linspace(0, 1, h, dtype=np.float32)[:, None], w, axis=1)
