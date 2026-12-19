"""Paso 1: idea -> guion.json (LLM). Fase 1: una sola peticion; los reintentos llegan en la fase 2."""

import json
import logging
import re
from pathlib import Path
from typing import Any

import jinja2
import pydantic
from rich.prompt import Confirm

from .. import ritmo
from ..artefactos import escribir_atomico, sha
from ..config import GuionCfg, raiz
from ..costes import Coste
from ..errores import ConfigError, ValidationError
from ..modelos import Guion, errores_de_guion
from ..providers.base import LLMProvider
from .base import Contexto, Paso


def clave_ritmo(ctx: Contexto) -> str:
    if ctx.meta.origen.get("voz") == "manual":
        return ritmo.clave_manual(ctx.carpeta)
    return ritmo.clave_voz(ctx.cfg, ctx.secretos)


def wps_de(ctx: Contexto) -> float:
    """Palabras/s de la voz: la medida si existe; si no, el valor por defecto de la config."""
    return ritmo.consultar(clave_ritmo(ctx)) or ctx.cfg.guion.palabras_por_segundo


def _plantilla(ctx: Contexto) -> tuple[Path, str]:
    ruta = raiz() / "prompts" / ctx.cfg.guion.prompt
    if not ruta.exists():
        raise ConfigError(f"No existe el prompt {ruta}")
    return ruta, ruta.read_text(encoding="utf-8")


def render_prompt(ctx: Contexto) -> str:
    """Plantilla de prompts/ con las reglas numericas inyectadas desde la config y el ritmo medido."""
    _, texto = _plantilla(ctx)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    g, wps = ctx.cfg.guion, wps_de(ctx)
    lo, hi = g.limites_palabras(wps)
    datos = g.model_dump() | {
        "palabras_min": lo,
        "palabras_max": hi,
        "palabras_objetivo": (lo + hi) // 2,
    }
    return env.from_string(texto).render(**datos, ritmo=round(wps, 2))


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
    pieza = "guion"
    version = 4
    entradas = ("idea.txt", "ajuste_guion.txt")  # el ajuste lo escribe la voz si no cabe
    salidas = ("guion.json",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.guion.proveedor

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.cfg.guion
        return {
            "proveedor": g.proveedor,
            "modelo": g.modelo_openrouter if g.proveedor == "openrouter" else g.modelo,
            # plantilla + reglas, no el texto renderizado: el ritmo medido cambia con el tiempo y no
            # debe invalidar guiones ya hechos (solo afecta a los nuevos)
            "prompt": sha(_plantilla(ctx)[1] + json.dumps(g.model_dump(), sort_keys=True)),
        }

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        return 0.02 if ctx.cfg.guion.proveedor == "openrouter" else 0.0  # claude: suscripcion

    def salida_valida(self, ctx: Contexto) -> bool:
        try:
            Guion.model_validate_json(ctx.ruta("guion.json").read_text(encoding="utf-8"))
        except (OSError, pydantic.ValidationError):
            return False
        return True

    def run(self, ctx: Contexto) -> Coste:
        idea = ctx.ruta("idea.txt").read_text(encoding="utf-8").strip()
        ajuste = ctx.ruta("ajuste_guion.txt")
        if ajuste.exists():
            idea += "\n\n" + ajuste.read_text(encoding="utf-8").strip()
        sistema = render_prompt(ctx)
        ctx.meta.prompt_guion = sha(sistema)[:12]
        llm: LLMProvider = ctx.proveedor("llm", ctx.cfg.guion.proveedor)
        guion, coste = pedir_guion(llm, sistema, idea, ctx.cfg.guion, ctx.log, wps_de(ctx))
        if guion.aviso and not confirmar_aviso(ctx, guion.aviso):
            raise ValidationError(
                f"El LLM avisa de que la idea no da para datos verificables: {guion.aviso}. "
                'Cambia la idea, o pon guion.si_aviso = "continuar" para seguir igualmente'
            )
        escribir_atomico(ctx.ruta("guion.json"), guion.model_dump_json(indent=2))
        return coste


def mensaje_de_correccion(idea: str, anterior: str, errores: list[str]) -> str:
    lista = "\n".join(f"- {e}" for e in errores)
    return (
        f"{idea}\n\nTu respuesta anterior no es valida:\n{anterior}\n\n"
        f"Errores concretos:\n{lista}\n\nCorrigelos y devuelve el JSON completo, solo el JSON."
    )


def pedir_guion(
    llm: LLMProvider,
    sistema: str,
    idea: str,
    cfg: GuionCfg,
    log: logging.Logger,
    wps: float | None = None,
) -> tuple[Guion, Coste]:
    """Pide el guion y reintenta (hasta `reintentos` veces) pasando al LLM los errores concretos."""
    usuario, total = idea, 0.0
    errores: list[str] = []
    for intento in range(cfg.reintentos + 1):
        res = llm.completar(sistema, usuario)
        total += res.coste.usd
        try:
            guion = parsear(res.texto)
            errores = errores_de_guion(guion, cfg, wps)
        except ValidationError as e:
            guion, errores = None, [str(e)]
        if not errores:
            assert guion is not None
            return guion, Coste(usd=total, detalle=res.coste.detalle)
        log.warning(
            "guion invalido (intento %d/%d): %s",
            intento + 1,
            cfg.reintentos + 1,
            "; ".join(errores),
        )
        usuario = mensaje_de_correccion(idea, res.texto, errores)
    raise ValidationError(
        f"El guion sigue sin cumplir las reglas tras {cfg.reintentos + 1} intentos: "
        + "; ".join(errores),
        errores,
    )


def confirmar_aviso(ctx: Contexto, aviso: str) -> bool:
    """TTY: pregunta. No interactivo: segun `guion.si_aviso`."""
    ctx.log.warning("aviso del LLM sobre la idea: %s", aviso)
    if ctx.interactivo:
        return Confirm.ask(
            "[yellow]El LLM avisa:[/yellow] " + aviso + "\n¿Continuar igualmente?", default=False
        )
    return ctx.cfg.guion.si_aviso == "continuar"
