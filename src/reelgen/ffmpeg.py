"""Utilidades de ffmpeg/ffprobe."""

import re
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


def silencio_final(ruta: Path, umbral_db: float = -40.0, minimo_s: float = 0.3) -> float | None:
    """Instante en que empieza el silencio del final del audio; None si acaba sonando."""
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-i", str(ruta),
         "-af", f"silencedetect=noise={umbral_db}dB:d={minimo_s}", "-f", "null", "-"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )  # fmt: skip
    if r.returncode:
        raise ProviderError(f"ffmpeg no pudo analizar {ruta.name}: {r.stderr.strip()[-300:]}")
    inicios = re.findall(r"silence_start: (-?[\d.]+)", r.stderr)
    finales = re.findall(r"silence_end: ([\d.]+)", r.stderr)
    if not inicios:
        return None
    if len(finales) >= len(inicios):  # el ultimo silencio termina: comprueba que es al final
        if float(finales[-1]) < duracion(ruta) - 0.05:
            return None
    return max(0.0, float(inicios[-1]))


def correr(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise ProviderError(f"ffmpeg fallo (codigo {r.returncode}):\n{r.stderr.strip()[-1200:]}")
