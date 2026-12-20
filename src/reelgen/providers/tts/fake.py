"""TTS falso: un tono con ffmpeg `sine`, de duracion proporcional al texto, y tiempos uniformes."""

import subprocess
from pathlib import Path

from ...errores import ProviderError
from ...modelos import Palabra
from ..base import Sintesis

PALABRAS_POR_SEGUNDO = 2.9


def uniformes(texto: str, total: float) -> list[Palabra]:
    ws = texto.split()
    paso = total / max(1, len(ws))
    return [
        Palabra(w=w, ini=round(i * paso, 3), fin=round((i + 0.8) * paso, 3))
        for i, w in enumerate(ws)
    ]


class FakeTTS:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        dur = max(1.0, len(texto.split()) / PALABRAS_POR_SEGUNDO)
        cmd = [
            "ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency=220:duration={dur:.2f}",
            "-c:a", "libmp3lame", "-b:a", "128k", str(destino),
        ]  # fmt: skip
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise ProviderError(f"ffmpeg no pudo generar la voz falsa: {r.stderr.strip()[-300:]}")
        return Sintesis(palabras=uniformes(texto, dur))
