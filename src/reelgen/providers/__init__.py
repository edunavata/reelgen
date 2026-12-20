"""Registro de proveedores: (capacidad, nombre) -> "modulo:Clase".

Anadir un proveedor = crear su fichero en providers/<capacidad>/ y anadir una linea aqui.
Se importan bajo demanda.
"""

import importlib
from typing import Any

from ..errores import ConfigError

REGISTRO: dict[tuple[str, str], str] = {
    ("llm", "claude"): "reelgen.providers.llm.claude_cli:ClaudeCLI",
    ("llm", "claude_cli"): "reelgen.providers.llm.claude_cli:ClaudeCLI",
    ("llm", "codex"): "reelgen.providers.llm.codex_cli:CodexCLI",
    ("llm", "openrouter"): "reelgen.providers.llm.openrouter:OpenRouterLLM",
    ("llm", "fake"): "reelgen.providers.llm.fake:FakeLLM",
    ("tts", "elevenlabs"): "reelgen.providers.tts.elevenlabs:ElevenLabs",
    ("tts", "fake"): "reelgen.providers.tts.fake:FakeTTS",
    ("images", "openrouter"): "reelgen.providers.images.openrouter:OpenRouterImages",
    ("images", "fake"): "reelgen.providers.images.fake:FakeImages",
    ("align", "elevenlabs"): "reelgen.providers.align.elevenlabs:ElevenLabsAlineador",
    ("align", "proporcional"): "reelgen.providers.align.proporcional:Proporcional",
    ("align", "fake"): "reelgen.providers.align.proporcional:Proporcional",
    ("video", "openrouter"): "reelgen.providers.video.openrouter:OpenRouterVideo",
    ("video", "fake"): "reelgen.providers.video.fake:FakeVideo",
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
