"""Paso 1: idea -> guion.json (LLM).

Varias etapas, todas configurables y con respaldo: premisas (N angulos y se elige el mas fuerte),
mejor de N (varios guiones para esa premisa y un critico los puntua), y pulido final sin tocar la
estructura. Si una etapa falla, se sigue sin ella; si no sale ningun candidato, un solo intento.
Las premisas, los candidatos y sus puntuaciones se guardan en premisas.json y candidatos.json.
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import jinja2
import pydantic
from rich.prompt import Confirm

from .. import ritmo
from ..artefactos import escribir_atomico, sha
from ..config import GuionCfg, raiz
from ..costes import Coste
from ..errores import ConfigError, ProviderError, ValidationError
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
    v3 = ctx.cfg.voz.modelo == "eleven_v3"  # la unica voz que entiende etiquetas de emocion
    return env.from_string(texto).render(**datos, ritmo=round(wps, 2), etiquetas_voz=v3)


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
            # sin el modelo de voz: cambiarlo no rehace el guion (v2 ignora las emociones)
        }

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        g = ctx.cfg.guion
        if g.proveedor != "openrouter":
            return 0.0  # claude: suscripcion
        llamadas = max(1, g.candidatos) + (g.premisas > 0) + (g.candidatos > 1) + g.pulido
        return 0.02 * llamadas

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
        guion, coste = escribir_guion(llm, sistema, idea, ctx.cfg.guion, ctx.log, wps_de(ctx), ctx)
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


# --- etapas: premisas, mejor de N y pulido ------------------------------------------------

CRITERIOS = ("gancho", "sorpresa", "ritmo", "remate")


def _prompt_etapa(nombre: str, **datos: Any) -> str:
    ruta = raiz() / "prompts" / f"{nombre}.md"
    if not ruta.exists():
        raise ConfigError(f"No existe el prompt {ruta}")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    return env.from_string(ruta.read_text(encoding="utf-8")).render(**datos)


def _json(texto: str) -> Any:
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def elegir_premisa(
    llm: LLMProvider, reglas: str, idea: str, n: int
) -> tuple[dict[str, Any], float]:
    """Pide `n` premisas y la elegida. ValidationError si la respuesta no sirve."""
    res = llm.completar(
        _prompt_etapa("premisas", n=n),
        json.dumps({"tarea": "premisas", "idea": idea, "reglas": reglas}, ensure_ascii=False),
    )
    d = _json(res.texto)
    try:
        lista = [str(p["premisa"]).strip() for p in d["premisas"]]
        k = int(d["elegida"])
        assert lista and 1 <= k <= len(lista) and all(lista)
    except (TypeError, KeyError, ValueError, AssertionError) as e:
        raise ValidationError(f"premisas sin el formato pedido: {res.texto[:200]}") from e
    return d | {"premisa": lista[k - 1]}, res.coste.usd


def puntuar(
    llm: LLMProvider, reglas: str, idea: str, premisa: str, guiones: list[Guion]
) -> tuple[list[dict[str, Any]], float]:
    """Puntuacion del critico por candidato (en orden), con su `total`."""
    res = llm.completar(
        _prompt_etapa("critico"),
        json.dumps(
            {
                "tarea": "critica", "idea": idea, "premisa": premisa, "reglas": reglas,
                "candidatos": [{"candidato": i + 1, **g.model_dump()} for i, g in enumerate(guiones)],
            },
            ensure_ascii=False,
        ),
    )  # fmt: skip
    d = _json(res.texto)
    try:
        por = {int(p["candidato"]): p for p in d["puntuaciones"]}
        out = [
            por[i] | {"total": sum(min(10.0, max(0.0, float(por[i][c]))) for c in CRITERIOS)}
            for i in range(1, len(guiones) + 1)
        ]
    except (TypeError, KeyError, ValueError) as e:
        raise ValidationError(f"puntuaciones sin el formato pedido: {res.texto[:200]}") from e
    return out, res.coste.usd


def pulir(
    llm: LLMProvider, reglas: str, guion: Guion, cfg: GuionCfg, wps: float | None
) -> tuple[Guion, float]:
    """Pasada final. ValidationError si cambia la estructura o rompe las reglas."""
    res = llm.completar(
        _prompt_etapa("pulido"),
        json.dumps(
            {"tarea": "pulido", "reglas": reglas, "guion": guion.model_dump()}, ensure_ascii=False
        ),
    )
    nuevo = parsear(res.texto)
    if len(nuevo.escenas) != len(guion.escenas) or nuevo.reenganche != guion.reenganche:
        raise ValidationError("el pulido cambio el numero de escenas o el re-enganche")
    for a, b in zip(guion.escenas, nuevo.escenas, strict=True):  # las imagenes no se tocan
        b.prompt = a.prompt
    nuevo.estilo = guion.estilo
    if errores := errores_de_guion(nuevo, cfg, wps):
        raise ValidationError("el pulido rompe las reglas: " + "; ".join(errores))
    return nuevo, res.coste.usd


def escribir_guion(
    llm: LLMProvider,
    sistema: str,
    idea: str,
    cfg: GuionCfg,
    log: logging.Logger,
    wps: float | None,
    ctx: Contexto | None = None,
) -> tuple[Guion, Coste]:
    """Premisas -> mejor de N -> pulido. Cada etapa cae con un aviso; sin candidatos validos,
    un solo intento como siempre (`pedir_guion`)."""
    usd, premisa = 0.0, ""
    if cfg.premisas > 0:
        try:
            p, gasto = elegir_premisa(llm, sistema, idea, cfg.premisas)
            usd += gasto
            premisa = p["premisa"]
            log.info(
                "guion: premisa %s de %d: %s (%s)",
                p["elegida"],
                len(p["premisas"]),
                premisa,
                p.get("motivo", ""),
            )
            if ctx:
                escribir_atomico(
                    ctx.ruta("premisas.json"), json.dumps(p, ensure_ascii=False, indent=2)
                )
        except (ValidationError, ProviderError) as e:
            log.warning("guion: sin premisas (%s): escribo a partir de la idea", e)

    n = max(1, cfg.candidatos)
    base = f"{idea}\n\nPremisa: {premisa}" if premisa else idea

    def candidato(k: int) -> tuple[Guion, Coste] | None:
        pedido = (
            base
            if n == 1
            else (
                f"{base}\n\nVersion {k} de {n}: escribe el guion a partir de esta premisa; que su "
                "gancho y su remate sean distintos de los de las otras versiones."
            )
        )
        try:
            return pedir_guion(llm, sistema, pedido, cfg, log, wps)
        except (ValidationError, ProviderError) as e:
            log.warning("guion: el candidato %d no vale (%s)", k, e)
            return None

    with ThreadPoolExecutor(max_workers=n, thread_name_prefix="guion") as ex:
        hechos = list(ex.map(candidato, range(1, n + 1)))
    validos = [h for h in hechos if h]
    usd += sum(c.usd for _, c in validos)
    if not validos:
        log.warning("guion: ningun candidato valido: un solo intento con la idea")
        g, coste = pedir_guion(llm, sistema, idea, cfg, log, wps)
        return g, Coste(usd=usd + coste.usd, detalle=coste.detalle)

    guiones = [g for g, _ in validos]
    elegido = 0
    notas: list[dict[str, Any]] = [{} for _ in guiones]
    if len(guiones) > 1:
        try:
            notas, gasto = puntuar(llm, sistema, idea, premisa, guiones)
            usd += gasto
            elegido = max(range(len(guiones)), key=lambda i: (notas[i]["total"], -i))
            log.info("guion: el critico elige el candidato %d (%s)", elegido + 1,
                     ", ".join(f"{n_['total']:g}" for n_ in notas))  # fmt: skip
        except (ValidationError, ProviderError) as e:
            log.warning("guion: el critico fallo (%s): me quedo con el primero", e)
    guion = guiones[elegido]
    if ctx:
        escribir_atomico(
            ctx.ruta("candidatos.json"),
            json.dumps(
                {
                    "premisa": premisa,
                    "elegido": elegido + 1,
                    "candidatos": [
                        {"candidato": i + 1, "puntuacion": notas[i], "guion": g.model_dump()}
                        for i, g in enumerate(guiones)
                    ],
                },
                ensure_ascii=False, indent=2,
            ),
        )  # fmt: skip

    if cfg.pulido:
        try:
            guion, gasto = pulir(llm, sistema, guion, cfg, wps)
            usd += gasto
            log.info("guion: pulido")
        except (ValidationError, ProviderError) as e:
            log.warning("guion: el pulido no vale (%s): uso el guion sin pulir", e)
    return guion, Coste(usd=usd, detalle=validos[0][1].detalle)
