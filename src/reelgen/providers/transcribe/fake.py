"""Transcriptor falso: reparte las palabras del guion de forma uniforme sobre el audio."""

from pathlib import Path

from ...errores import ProviderError
from ...ffmpeg import duracion
from ...modelos import Palabra
from ..base import Transcripcion


class FakeTranscriber:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def transcribir(self, audio: Path, idioma: str, pista: str | None = None) -> Transcripcion:
        palabras = (pista or "").split()
        if not palabras:
            raise ProviderError("El transcriptor falso necesita la pista (texto del guion)")
        paso = duracion(audio) / len(palabras)
        return Transcripcion(
            palabras=[
                Palabra(w=w, ini=round(i * paso, 3), fin=round((i + 1) * paso, 3))
                for i, w in enumerate(palabras)
            ]
        )
