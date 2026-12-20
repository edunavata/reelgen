"""TTS falso: un tono con ffmpeg `sine`, de duracion proporcional al texto."""

import re
import subprocess
from pathlib import Path

from ...errores import ProviderError
from ..base import Sintesis

PALABRAS_POR_SEGUNDO = 2.9


class FakeTTS:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        hablado = re.sub(r"<[^>]*>|\[[^\]]*\]", " ", texto)  # sin pausas ni etiquetas
        dur = max(1.0, len(hablado.split()) / PALABRAS_POR_SEGUNDO)
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency=220:duration={dur:.2f}",
            "-c:a", "libmp3lame", "-b:a", "128k", str(destino),
        ]  # fmt: skip
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise ProviderError(f"ffmpeg no pudo generar la voz falsa: {r.stderr.strip()[-300:]}")
        return Sintesis()
