"""Gramática visual: técnicas por intención y reglas de composición (prompts/tecnicas.toml).

El mismo archivo genera la parte del prompt y valida el guion, así que no se desincronizan."""

import tomllib
from functools import cache
from typing import get_args

from pydantic import BaseModel, Field

from .config import raiz
from .modelos import Guion
from .visual import COMPONENTES, Emoji, Estrategia, Objetos3D, Pegatina, Torre3D, Visual


class Tecnica(BaseModel):
    id: str
    cuando: str
    tecnica: str
    cuando_no: str
    recursos: list[str] = Field(min_length=1)


class Mundo(BaseModel):
    descripcion: str
    recursos: list[str] = Field(min_length=1)


class Gramatica(BaseModel):
    concepto: str
    gusto: list[str]
    reglas: list[str]
    mundos: dict[str, Mundo]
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
    gusto = "\n".join(f"- {r}" for r in g.gusto)
    mundos = "\n".join(f"- `{n}`: {m.descripcion}." for n, m in g.mundos.items())
    return (
        "Dirección artística. Eres también el director de arte: guion e imagen salen de la misma "
        f"decisión.\n\n{g.concepto}\n\nCriterio:\n{gusto}\n\nMundos visuales:\n{mundos}\n\n"
        "Para cada frase decide qué tiene que entender o sentir el "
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
    if not visual.capas:
        return f"estrategia:{visual.estrategia}"
    gr = visual.capas[0].grafico
    # Dos bodegones seguidos son planos distintos si cambia el protagonista.
    return f"objetos3d:{gr.objetos[0].modelo}" if isinstance(gr, Objetos3D) else gr.tipo


def mundo(visual: Visual) -> str | None:
    """Mundo visual del plano según su pieza principal; las capas de acento no cuentan."""
    tipos: dict[str, str] = {r: n for n, m in gramatica().mundos.items() for r in m.recursos}
    for capa in visual.capas:
        gr = capa.grafico
        if isinstance(gr, Pegatina | Emoji):
            continue
        if isinstance(gr, Objetos3D):
            return "neon" if gr.fondo in ("neon", "noche") else "maqueta"
        return tipos.get(gr.tipo)
    if visual.estrategia in ("procedural_2d", "procedural_3d"):
        return None
    return tipos.get(f"estrategia:{visual.estrategia}")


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
    e += _errores_mundo(g) + _errores_gancho(g)
    return e


def _errores_mundo(g: Guion) -> list[str]:
    e: list[str] = []
    actual: str | None = None
    vistos: set[str] = set()
    for i, frase in enumerate(g.frases, 1):
        if frase.visual is None or (m := mundo(frase.visual)) is None:
            continue
        vistos.add(m)
        if actual is not None and m != actual:
            if not frase.visual.transicion:
                e.append(
                    f"la frase {i} cambia del mundo {actual} al {m} sin `transicion`: "
                    "cambiar de mundo es un giro y se marca"
                )
        actual = m
    if len(vistos) > 2:
        e.append(
            f"el reel mezcla {len(vistos)} mundos visuales ({', '.join(sorted(vistos))}); como mucho dos"
        )
    return e


def _errores_gancho(g: Guion) -> list[str]:
    primera = g.frases[0].visual if g.frases else None
    if primera is None or not primera.capas:
        return []
    if min(c.desde for c in primera.capas) > 0.1:
        return ["en la frase 1 algo tiene que aparecer desde el principio (`desde` 0)"]
    return []
