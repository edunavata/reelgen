"""Contratos de los proveedores. Los pasos solo hablan con estos Protocols."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from ..costes import Coste
from ..modelos import Palabra


class Completado(BaseModel):
    texto: str
    coste: Coste = Coste()


class Sintesis(BaseModel):
    coste: Coste = Coste()
    palabras: list[Palabra] = []  # tiempos de cada palabra del texto, en el audio escrito


class Imagen(BaseModel):
    ruta: Path
    coste: Coste = Coste()


class Alineacion(BaseModel):
    palabras: list[Palabra]
    coste: Coste = Coste()


class LLMProvider(Protocol):
    nombre: str

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        """`imagen`: un PNG que el modelo ve junto al mensaje (la hoja de revision)."""
        ...


class TTSProvider(Protocol):
    nombre: str

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        """Escribe el audio (mp3) en `destino` y devuelve los tiempos de cada palabra."""
        ...


class ImageProvider(Protocol):
    nombre: str

    def generar(self, prompt: str, destino: Path, referencias: Sequence[Path] = ()) -> Imagen:
        """`destino` no lleva extension: el proveedor la elige segun lo que reciba.
        `referencias`: imagenes de entrada (personaje, lugar) que el modelo debe respetar."""
        ...


class Alineador(Protocol):
    nombre: str

    def alinear(self, audio: Path, texto: str) -> Alineacion:
        """Tiempos de cada palabra de `texto` en `audio` (voz manual)."""
        ...


class VideoProvider(Protocol):
    nombre: str

    def animar(self, imagen: Path, prompt: str, segundos: int, destino: Path) -> Coste:
        """Video (mp4) de `segundos` que empieza en `imagen` y hace lo que dice `prompt`."""
        ...
