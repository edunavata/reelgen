"""Utilidades de ffmpeg/ffprobe."""

import subprocess
from pathlib import Path

from .errores import ProviderError


def duracion(ruta: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
    )
    if r.returncode:
        raise ProviderError(f"ffprobe no pudo leer {ruta.name}: {r.stderr.strip()[-300:]}")
    return float(r.stdout.strip())


def correr(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise ProviderError(f"ffmpeg fallo (codigo {r.returncode}):\n{r.stderr.strip()[-1200:]}")
