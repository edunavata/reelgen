"""Paso: idea -> storyboard.json (LLM), antes de escribir las frases del guion.

Elige la premisa (si `guion.premisas` > 0) y planifica la historia: ficha visual (personaje,
escenarios recurrentes, estilo) y, por escena, que pasa, que se ve, el plano, la camara con su
motivo y si lleva parallax. El guion y los prompts de imagen se escriben a partir de el.
"""

import json
import logging
from typing import Any

import pydantic

from ..artefactos import escribir_atomico, sha
from ..config import GuionCfg, reglas_guion
from ..costes import Coste
from ..errores import ProviderError, ValidationError
from ..modelos import Storyboard, errores_de_storyboard
from ..providers.base import LLMProvider
from .base import Contexto, Paso
from .guion import (
    _json,
    _plantilla,
    _prompt_etapa,
    elegir_premisa,
    etapa_propia,
    llm_de,
    render_prompt,
    wps_de,
)  # fmt: skip


def parsear(texto: str) -> Storyboard:
    d = _json(texto)
    if d is None:
        raise ValidationError("La respuesta del LLM no contiene JSON", [texto[:200]])
    try:
        return Storyboard.model_validate(d)
    except pydantic.ValidationError as e:
        raise ValidationError(f"El JSON del storyboard no valida: {e}") from e


def pedir_storyboard(
    llm: LLMProvider,
    sistema: str,
    entrada: str,
    cfg: GuionCfg,
    log: logging.Logger,
    max_carteles: int = 4,
    wps: float | None = None,
) -> tuple[Storyboard, float]:
    """Pide el storyboard y reintenta (hasta `reintentos`) con los errores concretos."""
    usuario, total = entrada, 0.0
    errores: list[str] = []
    for intento in range(cfg.reintentos + 1):
        res = llm.completar(sistema, usuario)
        total += res.coste.usd
        try:
            sb: Storyboard | None = parsear(res.texto)
            assert sb is not None
            errores = errores_de_storyboard(sb, cfg, max_carteles, wps)
        except ValidationError as e:
            sb, errores = None, [str(e)]
        if not errores and sb is not None:
            return sb, total
        log.warning(
            "storyboard invalido (intento %d/%d): %s",
            intento + 1, cfg.reintentos + 1, "; ".join(errores),
        )  # fmt: skip
        lista = "\n".join(f"- {e}" for e in errores)
        usuario = (
            f"{entrada}\n\nTu respuesta anterior no es valida:\n{res.texto}\n\n"
            f"Errores concretos:\n{lista}\n\nCorrigelos y devuelve el JSON completo, solo el JSON."
        )
    raise ValidationError(
        f"El storyboard sigue sin cumplir las reglas tras {cfg.reintentos + 1} intentos: "
        + "; ".join(errores),
        errores,
    )


def es_anterior(ctx: Contexto) -> bool:
    """Video hecho antes del storyboard: ya tiene guion y no se le inventa uno (rehacerlo todo
    costaria voz e imagenes). `reel rehacer storyboard` lo genera."""
    return (
        not ctx.ruta("storyboard.json").exists()
        and ctx.ruta("guion.json").exists()
        and "guion" in ctx.meta.pasos
    )


def prompt_storyboard(ctx: Contexto, wps: float | None = None) -> str:
    """`wps`: ritmo medido de la voz. La huella usa el de la config: el ritmo medido cambia con
    el tiempo y no debe rehacer storyboards ya hechos (como en el guion)."""
    g = ctx.cfg.guion
    datos = reglas_guion(g) | {"escenas_max": g.escenas_max_para(wps)}
    return _prompt_etapa("storyboard", **datos, max_carteles=ctx.cfg.carteles.max_por_reel)


class PasoStoryboard(Paso):
    nombre = "storyboard"
    pieza = "storyboard"
    version = 1
    entradas = ("idea.txt",)
    salidas = ("storyboard.json",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.guion.proveedor_storyboard or ctx.cfg.guion.proveedor

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.cfg.guion
        return {
            "proveedor": g.proveedor,
            "modelo": g.modelo_openrouter if g.proveedor == "openrouter" else g.modelo,
            "prompt": sha(
                prompt_storyboard(ctx)
                + _plantilla(ctx)[1]
                + json.dumps(reglas_guion(g), sort_keys=True)
            ),
            **etapa_propia(g, "storyboard"),
        }

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        g = ctx.cfg.guion
        return 0.02 * (1 + (g.premisas > 0)) if g.proveedor == "openrouter" else 0.0

    def salida_valida(self, ctx: Contexto) -> bool:
        if es_anterior(ctx):
            return True
        try:
            Storyboard.model_validate_json(ctx.ruta("storyboard.json").read_text(encoding="utf-8"))
        except (OSError, pydantic.ValidationError):
            return False
        return True

    def run(self, ctx: Contexto) -> Coste:
        if es_anterior(ctx):
            ctx.log.info("storyboard: video anterior al storyboard, se deja sin el")
            return Coste()
        g = ctx.cfg.guion
        idea = ctx.ruta("idea.txt").read_text(encoding="utf-8").strip()
        reglas = render_prompt(ctx)
        llm = llm_de(ctx, "storyboard")
        usd, premisa = 0.0, ""
        if g.premisas > 0:
            try:
                p, gasto = elegir_premisa(llm, reglas, idea, g.premisas)
                usd += gasto
                premisa = p["premisa"]
                ctx.log.info("storyboard: premisa %s de %d: %s (%s)", p["elegida"],
                             len(p["premisas"]), premisa, p.get("motivo", ""))  # fmt: skip
                escribir_atomico(
                    ctx.ruta("premisas.json"), json.dumps(p, ensure_ascii=False, indent=2)
                )
            except (ValidationError, ProviderError) as e:
                ctx.log.warning("storyboard: sin premisas (%s): planifico a partir de la idea", e)
        entrada = json.dumps(
            {"tarea": "storyboard", "idea": idea, "premisa": premisa, "reglas": reglas},
            ensure_ascii=False,
        )
        wps = wps_de(ctx)
        sb, gasto = pedir_storyboard(
            llm, prompt_storyboard(ctx, wps), entrada, g, ctx.log,
            ctx.cfg.carteles.max_por_reel, wps,
        )  # fmt: skip
        sb.premisa = premisa
        ctx.log.info(
            "storyboard: %d escenas, personaje: %s, animos: %s, carteles: %d, animaciones: %s",
            len(sb.escenas),
            sb.personaje.nombre if sb.personaje else "ninguno",
            ", ".join(e.animo for e in sb.escenas),
            sum(len(e.carteles) for e in sb.escenas),
            ", ".join(e.animacion.plantilla for e in sb.escenas if e.animacion) or "ninguna",
        )
        escribir_atomico(ctx.ruta("storyboard.json"), sb.model_dump_json(indent=2))
        return Coste(usd=usd + gasto)
