"""Paso 4: guion + palabras -> edicion.json (movimiento por escena y efectos con intencion).

Un LLM edita con presupuestos duros validados en codigo; si no los cumple tras los reintentos,
o con `edicion.modo = "sobrio"`, se usan reglas deterministas que dan un reel sobrio y correcto.
"""

import json
import logging
import random
import re
from pathlib import Path
from typing import Any

import jinja2
import pydantic

from ..artefactos import escribir_atomico, hash_artefacto, sha
from ..config import EdicionCfg, raiz
from ..costes import Coste
from ..errores import ConfigError, ValidationError
from ..modelos import (
    MOVIMIENTOS,
    Edicion,
    EscenaEdicion,
    Evento,
    Guion,
    Palabra,
    Storyboard,
    indices_de_escena,
)
from ..providers.base import LLMProvider
from .base import Contexto, Paso, semilla_de
from .guion import leer_storyboard
from .montaje import catalogo_musica, preferidas


def leer_palabras(carpeta: Path) -> list[Palabra]:
    datos = json.loads((carpeta / "palabras.json").read_text(encoding="utf-8"))
    return [Palabra(**p) for p in datos]


# --- validacion -----------------------------------------------------------------------------


Catalogo = dict[str, dict[str, Any]]


def errores_de_edicion(
    ed: Edicion, g: Guion, pals: list[Palabra], c: EdicionCfg, catalogo: Catalogo | None = None
) -> list[str]:
    """Reglas y presupuestos del editor. Los mensajes se devuelven tal cual al LLM."""
    e: list[str] = []
    if catalogo:
        if ed.musica is None:
            e.append("falta `musica`: elige una cancion del catalogo segun el tono del guion")
        elif ed.musica.archivo not in catalogo:
            e.append(
                f"la musica {ed.musica.archivo!r} no esta en el catalogo: elige una de {sorted(catalogo)}"
            )
    n = len(g.escenas)
    if sorted(x.escena for x in ed.escenas) != list(range(1, n + 1)):
        e.append(
            f"`escenas` debe tener exactamente una entrada por escena, de 1 a {n}, sin repetir"
        )
    inicios = indices_de_escena([x.texto for x in g.escenas], len(pals))
    cortes = inicios[1:]
    tope = {
        "golpe_zoom": c.golpe_zoom_max,
        "pop": c.pop_max,
        "whoosh": c.whoosh_max,
        "transicion": c.transicion_max,
    }
    for tipo, maximo in tope.items():
        hay = sum(1 for v in ed.eventos if v.tipo == tipo)
        if hay > maximo:
            e.append(f"hay {hay} eventos {tipo} y el maximo es {maximo}")
    validos: list[Evento] = []
    for v in ed.eventos:
        if v.palabra >= len(pals):
            e.append(
                f"{v.tipo} en la palabra {v.palabra}: no existe (hay {len(pals)}, de 0 a {len(pals) - 1})"
            )
            continue
        validos.append(v)
        t = pals[v.palabra].ini
        if t < c.inicio_libre_s:
            e.append(
                f"{v.tipo} en la palabra {v.palabra} ({t:.1f} s): nada en los primeros {c.inicio_libre_s} s"
            )
        if v.tipo == "whoosh" and v.palabra not in cortes:
            e.append(
                f"whoosh en la palabra {v.palabra}: solo en un cambio de escena, es decir, en una de "
                f"{cortes}"
            )
        if v.tipo == "transicion":
            if 1 < g.reenganche <= n:
                if v.palabra != inicios[g.reenganche - 1]:
                    e.append(
                        f"transicion en la palabra {v.palabra}: debe ir en el inicio de la escena del "
                        f"re-enganche ({g.reenganche}), palabra {inicios[g.reenganche - 1]}"
                    )
            elif v.palabra not in cortes:
                e.append(f"transicion en la palabra {v.palabra}: debe ser un cambio de escena")
    grupos: dict[int, list[str]] = {}
    for v in validos:
        grupos.setdefault(v.palabra, []).append(v.tipo)
    climax = 0
    for p, tipos in grupos.items():
        if len(tipos) > 1:
            if sorted(tipos) == ["golpe_zoom", "pop"]:
                climax += 1
            else:
                e.append(
                    f"varios eventos ({', '.join(tipos)}) en la palabra {p}: solo se permite golpe_zoom + pop una vez"
                )
    if climax > 1:
        e.append("como mucho un momento con golpe_zoom y pop juntos (el climax)")
    momentos = sorted((pals[p].ini, p) for p in grupos if p < len(pals))
    for (t0, p0), (t1, p1) in zip(momentos, momentos[1:], strict=False):
        if t1 - t0 < c.separacion_min_s:
            e.append(
                f"eventos en las palabras {p0} ({t0:.1f} s) y {p1} ({t1:.1f} s): menos de "
                f"{c.separacion_min_s} s de separacion"
            )
    return e


# --- reglas sobrias (sin LLM, y respaldo) ---------------------------------------------------------


def _repartir(
    candidatos: list[tuple[float, int]],
    n: int,
    total: float,
    ocupados: list[float],
    sep: float,
) -> list[tuple[float, int]]:
    """Hasta `n` candidatos repartidos por el reel y a `sep` s de lo ya elegido."""
    elegidos: list[tuple[float, int]] = []
    for k in range(n):
        objetivo = total * (k + 1) / (n + 1)
        libres = [
            c
            for c in candidatos
            if all(abs(c[0] - o) >= sep for o in ocupados) and c not in elegidos
        ]
        if not libres:
            break
        mejor = min(libres, key=lambda c: abs(c[0] - objetivo))
        elegidos.append(mejor)
        ocupados.append(mejor[0])
    return elegidos


def edicion_sobria(g: Guion, pals: list[Palabra], c: EdicionCfg, seed: int) -> Edicion:
    """Reglas fijas: camara suave que no repite movimiento, un re-enganche, y pocos efectos
    repartidos (los presupuestos de `edicion` valen tambien aqui)."""
    rng = random.Random(seed)
    n = len(g.escenas)
    escenas: list[EscenaEdicion] = []
    anterior = ""
    for i in range(1, n + 1):
        mov = rng.choice([m for m in MOVIMIENTOS if m not in (anterior, "fijo")])
        anterior = mov
        escenas.append(
            EscenaEdicion(
                escena=i, movimiento=mov, intensidad="media" if i == g.reenganche else "suave"
            )
        )
    total = pals[-1].fin if pals else 0.0
    inicios = indices_de_escena([x.texto for x in g.escenas], len(pals))

    def libre(p: int) -> bool:
        return pals[p].ini >= c.inicio_libre_s

    eventos: list[Evento] = []
    ocupados: list[float] = []

    if 1 < g.reenganche <= n and c.transicion_max > 0 and libre(inicios[g.reenganche - 1]):
        p = inicios[g.reenganche - 1]
        eventos.append(
            Evento(tipo="transicion", palabra=p, motivo="regla sobria: re-enganche de mitad")
        )
        ocupados.append(pals[p].ini)
    enfasis = [(pals[i].ini, i) for i, w in enumerate(pals) if w.enfasis and libre(i)]
    esc_ini = [
        (pals[p].ini, p)
        for p in inicios[1:]
        if p != inicios[g.reenganche - 1 if g.reenganche else 0]
    ]
    for tipo, cands, maximo, motivo in (
        ("golpe_zoom", enfasis, c.golpe_zoom_max, "regla sobria: palabra clave repartida"),
        ("whoosh", esc_ini, c.whoosh_max, "regla sobria: cambio de escena repartido"),
        ("pop", enfasis, c.pop_max, "regla sobria: dato clave repartido"),
    ):
        usadas = {v.palabra for v in eventos}
        cands = [x for x in cands if x[1] not in usadas]
        for _, p in _repartir(cands, maximo, total, ocupados, c.separacion_min_s):
            eventos.append(Evento(tipo=tipo, palabra=p, motivo=motivo))
    eventos.sort(key=lambda v: v.palabra)
    return Edicion(escenas=escenas, eventos=eventos)


# --- LLM ---------------------------------------------------------------------------------------------


def _plantilla(c: EdicionCfg) -> str:
    ruta = raiz() / "prompts" / c.prompt
    if not ruta.exists():
        raise ConfigError(f"No existe el prompt {ruta}")
    return ruta.read_text(encoding="utf-8")


def render_prompt(c: EdicionCfg) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    return env.from_string(_plantilla(c)).render(**c.model_dump())


CAMARA = {"push_in": "zoom_in", "pull_out": "zoom_out", "estatico": "fijo"}


def movimientos_del_storyboard(sb: Storyboard) -> list[str]:
    """Movimiento por escena segun su camara; las panoramicas alternan de sentido."""
    out, pans = [], 0
    for p in sb.escenas:
        if p.camara == "pan_lateral":
            out.append("pan_der" if pans % 2 == 0 else "pan_izq")
            pans += 1
        else:
            out.append(CAMARA[p.camara])
    return out


def aplicar_storyboard(ed: Edicion, sb: Storyboard | None) -> Edicion:
    """La camara la decide el storyboard; el editor conserva la intensidad y los efectos."""
    if sb is None or len(sb.escenas) != len(ed.escenas):
        return ed
    movs = movimientos_del_storyboard(sb)
    escenas = [e.model_copy(update={"movimiento": movs[e.escena - 1]}) for e in ed.escenas]
    return ed.model_copy(update={"escenas": escenas})


def entrada_llm(
    g: Guion,
    pals: list[Palabra],
    c: EdicionCfg,
    catalogo: Catalogo | None = None,
    sb: Storyboard | None = None,
) -> str:
    inicios = indices_de_escena([x.texto for x in g.escenas], len(pals))
    musica = {"musica": [{"archivo": k, **v} for k, v in catalogo.items()]} if catalogo else {}
    movs = movimientos_del_storyboard(sb) if sb and len(sb.escenas) == len(g.escenas) else None
    return json.dumps(
        {
            "titular": g.titular,
            "reenganche": g.reenganche,
            "escenas": [
                {
                    "escena": i + 1,
                    "texto": x.texto,
                    "enfasis": x.enfasis,
                    "palabra_inicio": inicios[i],
                    **({"movimiento": movs[i]} if movs else {}),
                }
                for i, x in enumerate(g.escenas)
            ],
            "palabras": [[i, w.w, round(w.ini, 2), w.enfasis] for i, w in enumerate(pals)],
            "presupuestos": {
                "golpe_zoom": c.golpe_zoom_max,
                "pop": c.pop_max,
                "whoosh": c.whoosh_max,
                "transicion": c.transicion_max,
                "separacion_min_s": c.separacion_min_s,
                "inicio_libre_s": c.inicio_libre_s,
            },
            **musica,
            "tarea": "edicion",
        },
        ensure_ascii=False,
    )


def parsear(texto: str) -> Edicion:
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        raise ValidationError("La respuesta del LLM no contiene JSON", [texto[:200]])
    try:
        return Edicion.model_validate(json.loads(m.group(0)))
    except (json.JSONDecodeError, pydantic.ValidationError) as err:
        raise ValidationError(f"El JSON de la edicion no valida: {err}") from err


def pedir_edicion(
    llm: LLMProvider,
    sistema: str,
    entrada: str,
    g: Guion,
    pals: list[Palabra],
    c: EdicionCfg,
    log: logging.Logger,
    catalogo: Catalogo | None = None,
) -> tuple[Edicion | None, Coste, list[str]]:
    """Pide la edicion y reintenta (hasta `reintentos`) con los errores concretos.

    Devuelve (edicion o None si no cumple, coste, ultimos errores)."""
    usuario, total = entrada, 0.0
    errores: list[str] = []
    for intento in range(c.reintentos + 1):
        res = llm.completar(sistema, usuario)
        total += res.coste.usd
        try:
            ed = parsear(res.texto)
            errores = errores_de_edicion(ed, g, pals, c, catalogo)
        except ValidationError as err:
            ed, errores = None, [str(err)]
        if not errores:
            return ed, Coste(usd=total, detalle=res.coste.detalle), []
        log.warning(
            "edicion invalida (intento %d/%d): %s",
            intento + 1,
            c.reintentos + 1,
            "; ".join(errores),
        )
        lista = "\n".join(f"- {x}" for x in errores)
        usuario = (
            f"{entrada}\n\nTu respuesta anterior no es valida:\n{res.texto}\n\n"
            f"Errores concretos:\n{lista}\n\nCorrigelos y devuelve el JSON completo, solo el JSON."
        )
    return None, Coste(usd=total), errores


class PasoEdicion(Paso):
    nombre = "edicion"
    pieza = "edicion"
    version = 1
    entradas = ("guion.json", "palabras.json", "storyboard.json")
    salidas = ("edicion.json",)

    def proveedor(self, ctx: Contexto) -> str:
        c = ctx.cfg.edicion
        return "sobrio" if c.modo == "sobrio" else c.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.guion()  # los prompts de imagen no afectan a la edicion
        h: dict[str, Any] = {
            "palabras": hash_artefacto(ctx.carpeta, "palabras.json"),
            "textos": [(e.texto, e.enfasis) for e in g.escenas],
            "titular": g.titular,
            "reenganche": g.reenganche,
        }
        if sb := leer_storyboard(ctx):  # sin storyboard (videos de antes), la huella de siempre
            h["camaras"] = [p.camara for p in sb.escenas]
        return h

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        c = ctx.cfg.edicion
        # sin animo preferido, la huella de siempre (no rehace la edicion de los videos viejos)
        h = {
            "edicion": c.model_dump(exclude=None if c.animo_preferido else {"animo_preferido"}),
            "prompt": sha(_plantilla(c)) if c.modo == "llm" else "",
            "semilla": semilla_de(ctx) if c.modo == "sobrio" else 0,  # solo la usan las reglas
        }
        if c.modo == "llm" and (cat := catalogo_musica()):  # sin catalogo, la huella de siempre
            h["catalogo_musica"] = preferidas(cat, c.animo_preferido)
        return h

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        c = ctx.cfg.edicion
        return 0.01 if c.modo == "llm" and c.proveedor == "openrouter" else 0.0

    def salida_valida(self, ctx: Contexto) -> bool:
        try:
            Edicion.model_validate_json(ctx.ruta("edicion.json").read_text(encoding="utf-8"))
        except (OSError, pydantic.ValidationError):
            return False
        return True

    def run(self, ctx: Contexto) -> Coste:
        c, g = ctx.cfg.edicion, ctx.guion()
        pals = leer_palabras(ctx.carpeta)
        sb = leer_storyboard(ctx)
        coste = Coste()
        ed: Edicion | None = None
        if c.modo == "llm":
            cfg = ctx.cfg.model_copy(
                update={
                    "guion": ctx.cfg.guion.model_copy(
                        update={"modelo": c.modelo, "modelo_openrouter": c.modelo_openrouter}
                    )
                }
            )
            llm: LLMProvider = ctx.proveedor("llm", c.proveedor, cfg=cfg)
            catalogo = preferidas(catalogo_musica(), c.animo_preferido)
            ed, coste, errores = pedir_edicion(
                llm, render_prompt(c), entrada_llm(g, pals, c, catalogo, sb), g, pals, c, ctx.log,
                catalogo,
            )  # fmt: skip
            if ed is None:
                ctx.log.warning(
                    "el editor no cumple los presupuestos tras %d intentos (%s): uso las reglas sobrias",
                    c.reintentos + 1,
                    "; ".join(errores),
                )
        via = c.modo
        if ed is None:
            ed, via = edicion_sobria(g, pals, c, semilla_de(ctx)), "sobrio"
        ed = aplicar_storyboard(ed, sb)
        cuenta = {
            t: sum(1 for v in ed.eventos if v.tipo == t)
            for t in ("golpe_zoom", "pop", "whoosh", "transicion")
        }
        ctx.log.info("edicion (%s): %s", via, cuenta)
        if ed.musica:
            ctx.log.info("edicion: musica %s (%s)", ed.musica.archivo, ed.musica.motivo)
        escribir_atomico(ctx.ruta("edicion.json"), ed.model_dump_json(indent=2))
        return coste
