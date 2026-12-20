"""Registro de proveedores: (capacidad, nombre) -> "modulo:Clase".

Anadir un proveedor = crear su fichero en providers/<capacidad>/ y anadir una linea aqui.
Se importan bajo demanda, asi `reel config` no carga torch ni whisper.
"""

import importlib
from typing import Any

from ..errores import ConfigError

REGISTRO: dict[tuple[str, str], str] = {
    ("llm", "claude"): "reelgen.providers.llm.claude_cli:ClaudeCLI",
    ("llm", "claude_cli"): "reelgen.providers.llm.claude_cli:ClaudeCLI",
    ("llm", "openrouter"): "reelgen.providers.llm.openrouter:OpenRouterLLM",
    ("llm", "fake"): "reelgen.providers.llm.fake:FakeLLM",
    ("tts", "elevenlabs"): "reelgen.providers.tts.elevenlabs:ElevenLabs",
    ("tts", "fake"): "reelgen.providers.tts.fake:FakeTTS",
    ("images", "openrouter"): "reelgen.providers.images.openrouter:OpenRouterImages",
    ("images", "fake"): "reelgen.providers.images.fake:FakeImages",
    ("transcribe", "whisper"): "reelgen.providers.transcribe.whisper:WhisperTranscriber",
    ("transcribe", "fake"): "reelgen.providers.transcribe.fake:FakeTranscriber",
    ("depth", "depth_anything"): "reelgen.providers.depth.depth_anything:DepthAnything",
    ("depth", "fake"): "reelgen.providers.depth.fake:FakeDepth",
}


def crear(capacidad: str, nombre: str, **kw: Any) -> Any:
    ruta = REGISTRO.get((capacidad, nombre))
    if ruta is None:
        disp = ", ".join(sorted(n for c, n in REGISTRO if c == capacidad))
        raise ConfigError(
            f"Proveedor '{nombre}' no registrado para '{capacidad}'. Disponibles: {disp}"
        )
    modulo, clase = ruta.split(":")
    return getattr(importlib.import_module(modulo), clase)(**kw)
