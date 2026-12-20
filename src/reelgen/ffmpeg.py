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


def silencios(ruta: Path, minimo_s: float, umbral_db: float = -38.0) -> list[tuple[float, float]]:
    """(inicio, fin) de los silencios de al menos `minimo_s` del audio."""
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-i", str(ruta),
         "-af", f"silencedetect=noise={umbral_db}dB:d={minimo_s}", "-f", "null", "-"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )  # fmt: skip
    if r.returncode:
        raise ProviderError(f"ffmpeg no pudo analizar {ruta.name}: {r.stderr.strip()[-300:]}")
    inicios = [max(0.0, float(x)) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    finales = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    if len(finales) < len(inicios):  # acaba en silencio
        finales.append(duracion(ruta))
    return list(zip(inicios, finales, strict=True))


def correr(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise ProviderError(f"ffmpeg fallo (codigo {r.returncode}):\n{r.stderr.strip()[-1200:]}")
