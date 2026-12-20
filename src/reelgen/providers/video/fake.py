"""Video falso: la imagen con un zoom lento (ffmpeg), sin red."""

import subprocess
from pathlib import Path

from ...costes import Coste
from ...errores import ProviderError


class FakeVideo:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def animar(self, imagen: Path, prompt: str, segundos: int, destino: Path) -> Coste:
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(imagen), "-t", str(segundos),
            "-vf", "scale=720:1280,zoompan=z='1+0.002*on':d=1:s=720x1280:fps=24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(destino),
        ]  # fmt: skip
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise ProviderError(f"ffmpeg no pudo generar el video falso: {r.stderr.strip()[-300:]}")
        return Coste()
