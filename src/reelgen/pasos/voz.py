"""Paso 2: guion -> voz.mp3 (TTS). Fase 1: sin control de duracion (fase 3)."""

from typing import Any

from ..costes import Coste
from ..providers.base import TTSProvider
from .base import Contexto, Paso


class PasoVoz(Paso):
    nombre = "voz"
    version = 1
    entradas = ("guion.json",)
    salidas = ("voz.mp3",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.voz.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"texto": ctx.guion().texto}  # los prompts de imagen no afectan a la voz

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        v = ctx.cfg.voz
        return {"proveedor": v.proveedor, "modelo": v.modelo, "voice_id": v.voice_id}

    def run(self, ctx: Contexto) -> Coste:
        guion = ctx.guion()
        tmp = ctx.ruta(".voz.tmp.mp3")
        tts: TTSProvider = ctx.proveedor("tts", ctx.cfg.voz.proveedor)
        res = tts.sintetizar(guion.texto, tmp)
        tmp.replace(ctx.ruta("voz.mp3"))
        return res.coste
