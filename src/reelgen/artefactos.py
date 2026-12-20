"""Artefactos de un video: escritura atomica y huellas por contenido (nunca por mtime)."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any


def escribir_atomico(ruta: Path, datos: str | bytes) -> None:
    """Escribe en un temporal y renombra: nunca queda una salida a medias."""
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    if isinstance(datos, str):
        tmp.write_text(datos, encoding="utf-8")
    else:
        tmp.write_bytes(datos)
    os.replace(tmp, ruta)


def sha(datos: bytes | str) -> str:
    if isinstance(datos, str):
        datos = datos.encode()
    return hashlib.sha256(datos).hexdigest()


def sha_archivo(ruta: Path) -> str:
    with ruta.open("rb") as archivo:
        return hashlib.file_digest(archivo, "sha256").hexdigest()


def sha_json(obj: Any) -> str:
    return sha(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str))


def ficheros(carpeta: Path, patron: str) -> list[Path]:
    return sorted(p for p in carpeta.glob(patron) if p.is_file() and not p.name.startswith("."))


def existe(carpeta: Path, patron: str) -> bool:
    return any(p.stat().st_size > 0 for p in ficheros(carpeta, patron))


def hash_artefacto(carpeta: Path, patron: str) -> str:
    """Hash del contenido de todos los ficheros que casan con el patron."""
    h = hashlib.sha256()
    for p in ficheros(carpeta, patron):
        h.update(p.name.encode())
        h.update(bytes.fromhex(sha_archivo(p)))
    return h.hexdigest()
