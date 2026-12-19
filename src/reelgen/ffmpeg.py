"""Utilidades de ffmpeg/ffprobe."""

import subprocess
from pathlib import Path

from .errores import ConfigError, ProviderError


def duracion(ruta: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if r.returncode:
        raise ProviderError(f"ffprobe no pudo leer {ruta.name}: {r.stderr.strip()[-300:]}")
    return float(r.stdout.strip())


def fotogramas(ruta: Path) -> int:
    """Fotogramas de la primera pista de video (1 en una imagen fija)."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(ruta)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )  # fmt: skip
    if r.returncode or not r.stdout.strip().isdigit():
        raise ConfigError(f"{ruta.name} no es una imagen que pueda leer ffmpeg")
    return int(r.stdout.strip())


def correr(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise ProviderError(f"ffmpeg fallo (codigo {r.returncode}):\n{r.stderr.strip()[-1200:]}")
