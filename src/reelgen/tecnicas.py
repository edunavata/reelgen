"""Gramática visual: técnicas por intención y reglas de composición (prompts/tecnicas.toml).

El mismo archivo genera la parte del prompt y valida el guion, así que no se desincronizan."""

import tomllib
from functools import cache
from typing import get_args

from pydantic import BaseModel, Field

from .config import raiz
from .modelos import Guion
from .visual import COMPONENTES, Estrategia, Torre3D, Visual


class Tecnica(BaseModel):
    id: str
    cuando: str
    tecnica: str
    cuando_no: str
    recursos: list[str] = Field(min_length=1)


class Gramatica(BaseModel):
    concepto: str
    reglas: list[str]
    tecnica: list[Tecnica]

    @property
    def ids(self) -> dict[str, Tecnica]:
        return {t.id: t for t in self.tecnica}


# Gráficos que pueden repetirse en frases seguidas porque crecen (regla de continuidad).
CONTINUIDAD = {"torre3d", "apilado3d", "lista"}


@cache
def gramatica() -> Gramatica:
    with (raiz() / "prompts" / "tecnicas.toml").open("rb") as f:
        return Gramatica.model_validate(tomllib.load(f))


def recursos_validos() -> set[str]:
    estrategias = {f"estrategia:{e}" for e in get_args(Estrategia)}
    return set(COMPONENTES) | estrategias | {"transicion", "*"}


def texto_tecnicas() -> str:
    g = gramatica()
    filas = (
        "\n".join(
            f"- `{t.id}`: si {t.cuando} → {t.tecnica} ({', '.join(t.recursos)}). No si {t.cuando_no}."
            for t in g.tecnica
            if t.recursos != ["*"]
        )
        + "\n"
        + "\n".join(f"- `{t.id}`: {t.tecnica}." for t in g.tecnica if t.recursos == ["*"])
    )
    reglas = "\n".join(f"{i}. {r}" for i, r in enumerate(g.reglas, 1))
    return (
        "Dirección artística. Eres también el director de arte: guion e imagen salen de la misma "
        f"decisión.\n\n{g.concepto}\n\nPara cada frase decide qué tiene que entender o sentir el "
        "espectador, pon esa intención en `visual.intencion` y aplica su técnica:\n"
        f"{filas}\n\nReglas de composición:\n{reglas}\n\n"
        'Añade al JSON del guion `"concepto": "la metáfora visual en una frase"` y en cada '
        '`visual` el campo `"intencion"` con uno de los ids anteriores.'
    )


def _tipos(visual: Visual) -> set[str]:
    return (
        {c.grafico.tipo for c in visual.capas}
        | {f"estrategia:{visual.estrategia}"}
        | ({"transicion"} if visual.transicion else set())
    )


def _principal(visual: Visual) -> str:
    return visual.capas[0].grafico.tipo if visual.capas else f"estrategia:{visual.estrategia}"


def errores_composicion(g: Guion) -> list[str]:
    """Reglas que se pueden comprobar en el JSON. Los mensajes vuelven tal cual al LLM."""
    tecnicas = gramatica().ids
    e: list[str] = []
    if not g.concepto.strip():
        e.append("falta `concepto`: la metáfora visual del reel en una frase")
    anterior: Visual | None = None
    for i, frase in enumerate(g.frases, 1):
        v = frase.visual
        if v is None:
            anterior = None
            continue
        if not v.intencion:
            e.append(f"la frase {i} no tiene `visual.intencion`")
        elif (t := tecnicas.get(v.intencion)) is None:
            e.append(f"la frase {i} usa una intención desconocida: {v.intencion}")
        elif "*" not in t.recursos and not _tipos(v) & set(t.recursos):
            e.append(
                f"la frase {i} tiene intención {v.intencion} pero no usa ninguno de sus recursos "
                f"({', '.join(t.recursos)})"
            )
        if anterior is not None:
            p = _principal(v)
            if p == _principal(anterior) and p not in CONTINUIDAD:
                e.append(f"las frases {i - 1} y {i} repiten la técnica {p}; varía o justifica")
            torre = next((c.grafico for c in v.capas if isinstance(c.grafico, Torre3D)), None)
            previa = next(
                (c.grafico for c in anterior.capas if isinstance(c.grafico, Torre3D)), None
            )
            if (
                torre
                and previa
                and (torre.pisos != previa.pisos or torre.actual != previa.actual + 1)
            ):
                e.append(
                    f"la torre de la frase {i} debe seguir a la anterior: mismos `pisos` y "
                    f"`actual` = {previa.actual + 1}"
                )
        anterior = v
    paletas = {f.visual.paleta for f in g.frases if f.visual}
    if len(paletas) > 2:
        e.append(f"usas {len(paletas)} paletas; como mucho dos por reel")
    return e
