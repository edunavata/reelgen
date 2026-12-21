"""Biblioteca de recursos libres: modelos 3D (CC0) y emoji 3D (Fluent Emoji, MIT).

Los índices los generan scripts/assets/biblioteca.py y scripts/assets/emoji.py dentro de
remotion/, que es quien dibuja. Aquí se leen para validar el guion y para descargar los emoji
que pida un reel a su carpeta (Remotion los sirve desde ahí con staticFile).
"""

from __future__ import annotations

import json
import shutil
from functools import cache
from pathlib import Path
from urllib.parse import quote

from .config import raiz
from .http import Http

VISUAL = Path("remotion/src/visual")
CARPETA_EMOJI = "media/emoji"


@cache
def modelos_3d() -> dict[str, tuple[str, ...]]:
    """Nombre de cada modelo de la biblioteca -> sus animaciones."""
    datos = json.loads((raiz() / VISUAL / "tres/biblioteca/catalogo.json").read_text())
    return {m["nombre"]: tuple(m["animaciones"]) for m in datos}


@cache
def _indice_emoji() -> tuple[str, dict[str, str]]:
    datos = json.loads((raiz() / VISUAL / "emoji/indice.json").read_text())
    return datos["commit"], datos["emoji"]


def normalizar_emoji(emoji: str) -> str:
    return emoji.replace("\ufe0f", "").strip()


def emoji_valido(emoji: str) -> bool:
    return normalizar_emoji(emoji) in _indice_emoji()[1]


def codigo_emoji(emoji: str) -> str:
    """Nombre de archivo estable: los puntos de código en hex (igual que en Emoji.tsx)."""
    return "-".join(f"{ord(c):x}" for c in normalizar_emoji(emoji))


def url_emoji(emoji: str) -> str:
    commit, indice = _indice_emoji()
    ruta = quote(indice[normalizar_emoji(emoji)])
    return f"https://raw.githubusercontent.com/microsoft/fluentui-emoji/{commit}/{ruta}"


def preparar_emoji(carpeta: Path, emojis: set[str], http: Http | None = None) -> None:
    """Copia a carpeta/media/emoji los PNG pedidos, descargándolos una sola vez por máquina."""
    if not emojis:
        return
    cache_local = Path.home() / ".cache/reelgen/emoji"
    destino = carpeta / CARPETA_EMOJI
    destino.mkdir(parents=True, exist_ok=True)
    cliente = http or Http(timeout=30, reintentos=2)
    for emoji in sorted(emojis):
        nombre = f"{codigo_emoji(emoji)}.png"
        final = destino / nombre
        if final.is_file():
            continue
        guardado = cache_local / nombre
        if not guardado.is_file():
            guardado.parent.mkdir(parents=True, exist_ok=True)
            r = cliente.peticion("GET", url_emoji(emoji))
            temporal = guardado.with_suffix(".tmp")
            temporal.write_bytes(r.content)
            temporal.replace(guardado)
        shutil.copyfile(guardado, final)
