"""Transcripcion con openai-whisper en GPU (extra `gpu`). Se importa bajo demanda."""

from pathlib import Path
from typing import Any

from ...config import Config
from ...errores import ConfigError, ProviderError
from ...modelos import Palabra
from ..base import Transcripcion


class WhisperTranscriber:
    nombre = "whisper"

    def __init__(self, *, cfg: Config, **_: Any) -> None:
        self.cfg = cfg

    def transcribir(self, audio: Path, idioma: str, pista: str | None = None) -> Transcripcion:
        try:
            import whisper
        except ImportError as e:
            raise ConfigError(
                "Falta openai-whisper: instala el extra gpu (`uv sync --extra gpu` o "
                "`uv tool install -e '.[gpu]'`)"
            ) from e
        modelo = whisper.load_model(self.cfg.subtitulos.modelo)  # cuda si hay, si no cpu
        res = modelo.transcribe(str(audio), language=idioma, word_timestamps=True)
        palabras = [
            Palabra(w=w["word"].strip(), ini=round(w["start"], 3), fin=round(w["end"], 3))
            for seg in res["segments"]
            for w in seg.get("words", [])
            if w["word"].strip()
        ]
        if not palabras:
            raise ProviderError(f"Whisper no detecto palabras en {audio.name}")
        return Transcripcion(palabras=palabras)
