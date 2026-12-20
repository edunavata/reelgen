"""Musica: la tuya (`reel usar musica`) o una de assets/musica/ con el animo que pide el guion."""

import random
import tomllib
from pathlib import Path
from typing import Any

from ..config import raiz
from ..errores import ConfigError

EXT_AUDIO = (".mp3", ".wav", ".ogg", ".flac", ".m4a")


def listar_audio(carpeta: Path, prefijo: str = "") -> list[Path]:
    if not carpeta.is_dir():
        return []
    return sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXT_AUDIO
                  and p.name.lower().startswith(prefijo))  # fmt: skip


def catalogo(home: Path | None = None) -> dict[str, dict[str, Any]]:
    """`assets/musica/catalogo.toml` (opcional): `["archivo.mp3"]` con `animo` y `energia`.
    Solo las canciones que existen."""
    carpeta = (home or raiz()) / "assets" / "musica"
    ruta = carpeta / "catalogo.toml"
    if not ruta.exists():
        return {}
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{ruta} no es TOML valido: {e}") from e
    malas = [k for k, v in datos.items() if not isinstance(v, dict)]
    if malas:
        raise ConfigError(f'{ruta}: cada cancion es una tabla ["archivo.mp3"]; revisa {malas}')
    existen = {p.name for p in listar_audio(carpeta)}
    return {k: v for k, v in sorted(datos.items()) if k in existen}


def animos(home: Path | None = None) -> dict[str, list[str]]:
    """archivo -> animos (`animo = "tranquilo, curioso"` son dos), de las canciones del catalogo."""
    return {k: [a.strip().lower() for a in str(v.get("animo", "")).split(",") if a.strip()]
            for k, v in catalogo(home).items()}  # fmt: skip


def lista_animos(home: Path | None = None) -> list[str]:
    return sorted({a for v in animos(home).values() for a in v})


def elegir(animo: str, semilla: int, home: Path | None = None) -> Path | None:
    """Una cancion con ese animo (o cualquiera si no hay), reproducible con la semilla."""
    carpeta = (home or raiz()) / "assets" / "musica"
    todas = listar_audio(carpeta)
    suyas = [carpeta / k for k, a in animos(home).items() if animo.strip().lower() in a]
    opciones = suyas or todas
    return random.Random(semilla).choice(opciones) if opciones else None
