"""Paso 1: idea -> guion.json. Una sola llamada al LLM con el prompt del formato (tono y un
ejemplo); si el JSON no valida, se reintenta con los errores concretos."""

import json
from functools import partial
from typing import Any

import jinja2
import pydantic

from ..artefactos import escribir_atomico, sha
from ..config import raiz
from ..costes import Coste
from ..direccion import errores_direccion, texto_direccion
from ..errores import ConfigError, ProviderError
from ..modelos import Guion, errores_de_guion
from ..providers.base import LLMProvider
from ..tecnicas import errores_composicion
from .base import Contexto, Paso
from .musica import lista_animos

VERSION = 5


def plantilla(ctx: Contexto) -> str:
    ruta = raiz() / "prompts" / ctx.cfg.guion.prompt
    if not ruta.exists():
        raise ConfigError(f"No existe el prompt {ruta}")
    return ruta.read_text(encoding="utf-8")


def prompt_sistema(ctx: Contexto) -> str:
    g = ctx.cfg.guion
    lista = lista_animos() or ["curioso", "humor", "tension", "relajado"]
    sistema = str(
        jinja2.Template(plantilla(ctx)).render(
            tono=g.tono, ejemplo=g.ejemplo, animos=", ".join(lista)
        )
    )
    if g.visual != "clasico":
        sistema += "\n\n" + texto_direccion(ctx.cfg, ctx.carpeta)
    return sistema


def extraer_json(texto: str) -> dict[str, Any]:
    """El objeto JSON de la respuesta (tolera ```json y texto alrededor)."""
    try:
        return dict(json.loads(texto[texto.index("{") : texto.rindex("}") + 1]))
    except ValueError as e:
        raise ValueError(f"la respuesta no contiene un objeto JSON valido ({e})") from e


def parsear(texto: str) -> tuple[Guion | None, list[str]]:
    """(guion, errores). Con errores, el guion es None o no cumple las reglas."""
    try:
        g = Guion.model_validate(extraer_json(texto))
    except (ValueError, pydantic.ValidationError) as e:
        return None, [f"El JSON del guion no valida: {e}"]
    return g, errores_de_guion(g)


class PasoGuion(Paso):
    nombre = "guion"
    pieza = "guion"
    version = VERSION
    entradas = ("idea.txt", "ajuste_guion.txt")  # el ajuste lo escribe voz si supera duracion_max_s
    salidas = ("guion.json",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.guion.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        h = super().huella_entradas(ctx)
        if not ctx.ruta("ajuste_guion.txt").exists():
            del h["ajuste_guion.txt"]
        return h

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.cfg.guion
        h = {"proveedor": g.proveedor, "modelo": g.modelo_activo, "prompt": sha(plantilla(ctx)),
             "tono": g.tono, "ejemplo": g.ejemplo, "animos": lista_animos()}  # fmt: skip
        if g.visual != "clasico":
            h["direccion"] = sha(texto_direccion(ctx.cfg, ctx.carpeta))
        return h

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        return 0.05 if ctx.cfg.guion.proveedor == "openrouter" else 0.0

    def run(self, ctx: Contexto) -> Coste:
        g = ctx.cfg.guion
        llm: LLMProvider = ctx.proveedor("llm", g.proveedor)
        sistema = prompt_sistema(ctx)
        idea = ctx.ruta("idea.txt").read_text(encoding="utf-8").strip()
        ajuste = ctx.ruta("ajuste_guion.txt")
        if ajuste.exists() and (extra := ajuste.read_text(encoding="utf-8").strip()):
            idea += "\n\n" + extra
        usuario, total, errores = idea, 0.0, list[str]()
        for intento in range(g.reintentos + 1):
            r = ctx.llamada(
                self.nombre, llm.nombre, partial(llm.completar, sistema, usuario),
                modelo=g.modelo_activo, reintento=intento > 0,
            )  # fmt: skip
            total += r.coste.usd
            guion, errores = parsear(r.texto)
            if guion and not errores:
                errores = errores_direccion(guion, ctx.cfg, ctx.carpeta)
            if guion and not errores and g.visual != "clasico":
                errores = errores_composicion(guion)
            if guion and not errores:
                escribir_atomico(ctx.ruta("guion.json"), guion.model_dump_json(indent=2))
                ctx.meta.prompt_guion = sha(sistema)
                n_anim = sum(1 for f in guion.frases if f.animacion)
                ctx.log.info("guion: %d frases, %d animadas, %d palabras: %s", len(guion.frases),
                             n_anim, len(guion.texto.split()), guion.titulo)  # fmt: skip
                return Coste(usd=total)
            ctx.log.warning("guion invalido (intento %d/%d): %s", intento + 1, g.reintentos + 1,
                            "; ".join(errores))  # fmt: skip
            usuario = (f"{idea}\n\nTu respuesta anterior no valia por esto: {'; '.join(errores)}. "
                       "Devuelve el JSON completo corregido.")  # fmt: skip
        raise ProviderError(f"El guion no cumple las reglas tras {g.reintentos + 1} intentos: "
                            + "; ".join(errores))  # fmt: skip
