"""Contratos de los proveedores. Los pasos solo hablan con estos Protocols."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
from pydantic import BaseModel

from ..costes import Coste
from ..modelos import Palabra


class Completado(BaseModel):
    texto: str
    coste: Coste = Coste()


class Sintesis(BaseModel):
    coste: Coste = Coste()
    # Preparado para `/with-timestamps` de ElevenLabs: si el TTS ya da la alineacion,
    # un paso futuro podra saltarse el Transcriber. Hoy ningun proveedor lo rellena.
    alineacion: list[Palabra] | None = None


class Imagen(BaseModel):
    ruta: Path
    coste: Coste = Coste()


class Transcripcion(BaseModel):
    palabras: list[Palabra]
    coste: Coste = Coste()


class LLMProvider(Protocol):
    nombre: str

    def completar(self, sistema: str, usuario: str) -> Completado: ...


class TTSProvider(Protocol):
    nombre: str

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        """Escribe el audio (mp3) en `destino`."""
        ...


class ImageProvider(Protocol):
    nombre: str

    def generar(self, prompt: str, destino: Path, referencias: Sequence[Path] = ()) -> Imagen:
        """`destino` no lleva extension: el proveedor la elige segun lo que reciba.
        `referencias`: imagenes de entrada (personaje, escenario) que el modelo debe respetar."""
        ...


class Transcriber(Protocol):
    nombre: str

    def transcribir(self, audio: Path, idioma: str, pista: str | None = None) -> Transcripcion:
        """`pista` es el texto esperado (el guion); un proveedor real puede usarlo o ignorarlo."""
        ...


class DepthEstimator(Protocol):
    nombre: str

    def estimar(self, imagen: Path) -> np.ndarray:
        """Profundidad relativa (float32, tamano de la imagen): mas alto = mas cerca."""
        ...
