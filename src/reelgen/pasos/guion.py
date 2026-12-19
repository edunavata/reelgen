"""Paso 1: idea -> guion.json (LLM). Fase 1: una sola peticion; los reintentos llegan en la fase 2."""

import json
import re
from typing import Any

import jinja2
import pydantic

from ..artefactos import escribir_atomico, sha
from ..config import raiz
from ..costes import Coste
from ..errores import ConfigError, ValidationError
from ..modelos import Guion, errores_de_guion
from ..providers.base import LLMProvider
from .base import Contexto, Paso


def render_prompt(ctx: Contexto) -> str:
    """Plantilla de prompts/ con las reglas numericas inyectadas desde la config."""
    ruta = raiz() / "prompts" / ctx.cfg.guion.prompt
    if not ruta.exists():
        raise ConfigError(f"No existe el prompt {ruta}")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    g = ctx.cfg.guion
    return env.from_string(ruta.read_text(encoding="utf-8")).render(
        **g.model_dump(), palabras_objetivo=round(g.duracion_objetivo_s * g.palabras_por_segundo)
    )


def parsear(texto: str) -> Guion:
    """Extrae el JSON de la respuesta (tolera ```json ... ```) y lo valida contra el esquema."""
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        raise ValidationError("La respuesta del LLM no contiene JSON", [texto[:200]])
    try:
        return Guion.model_validate(json.loads(m.group(0)))
    except (json.JSONDecodeError, pydantic.ValidationError) as e:
        raise ValidationError(f"El JSON del guion no valida: {e}") from e


class PasoGuion(Paso):
    nombre = "guion"
    version = 1
    entradas = ("idea.txt",)
    salidas = ("guion.json",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.guion.proveedor

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.cfg.guion
        return {
            "proveedor": g.proveedor,
            "modelo": g.modelo_openrouter if g.proveedor == "openrouter" else g.modelo,
            "prompt": sha(render_prompt(ctx)),
        }

    def salida_valida(self, ctx: Contexto) -> bool:
        try:
            Guion.model_validate_json(ctx.ruta("guion.json").read_text(encoding="utf-8"))
        except (OSError, pydantic.ValidationError):
            return False
        return True

    def run(self, ctx: Contexto) -> Coste:
        idea = ctx.ruta("idea.txt").read_text(encoding="utf-8").strip()
        sistema = render_prompt(ctx)
        ctx.meta.prompt_guion = sha(sistema)[:12]
        llm: LLMProvider = ctx.proveedor("llm", ctx.cfg.guion.proveedor)
        res = llm.completar(sistema, idea)
        guion = parsear(res.texto)
        errores = errores_de_guion(guion, ctx.cfg.guion)
        if errores:
            raise ValidationError("El guion incumple las reglas: " + "; ".join(errores), errores)
        escribir_atomico(ctx.ruta("guion.json"), guion.model_dump_json(indent=2))
        return res.coste
