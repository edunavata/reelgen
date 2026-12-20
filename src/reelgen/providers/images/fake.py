"""Imagenes falsas: `testsrc2` vertical con un tono distinto por escena."""

import subprocess
from collections.abc import Sequence
from pathlib import Path

from ...errores import ProviderError
from ..base import Imagen


class FakeImages:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def generar(self, prompt: str, destino: Path, referencias: Sequence[Path] = ()) -> Imagen:
        ruta = destino.with_suffix(".png")
        tono = sum(map(ord, prompt)) % 360
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=1",
            "-vf", f"hue=h={tono}", "-frames:v", "1", str(ruta),
        ]  # fmt: skip
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise ProviderError(
                f"ffmpeg no pudo generar la imagen falsa: {r.stderr.strip()[-300:]}"
            )
        return Imagen(ruta=ruta)
