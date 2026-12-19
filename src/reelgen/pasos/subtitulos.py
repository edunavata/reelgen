"""Paso 3: voz.mp3 -> palabras.json + subs.ass."""

import json
from typing import Any

from ..artefactos import escribir_atomico, hash_artefacto
from ..config import MontajeCfg, SubtitulosCfg
from ..costes import Coste
from ..modelos import Palabra
from ..providers.base import Transcriber
from .base import Contexto, Paso


def t_ass(seg: float) -> str:
    h = int(seg // 3600)
    m = int(seg % 3600 // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def generar_ass(palabras: list[Palabra], cfg: SubtitulosCfg, mon: MontajeCfg) -> str:
    """Grupos de N palabras; la activa en amarillo y algo mas grande (formato de legacy)."""
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {mon.ancho}
PlayResY: {mon.alto}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Reel,{cfg.fuente},{cfg.tamano},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,{cfg.margen_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    n = cfg.palabras_por_grupo
    esc = round(cfg.escala_activa * 100)
    grupos = [palabras[i : i + n] for i in range(0, len(palabras), n)]
    lineas = []
    for gi, grupo in enumerate(grupos):
        fin_grupo = grupos[gi + 1][0].ini if gi + 1 < len(grupos) else grupo[-1].fin + 0.4
        for k, w in enumerate(grupo):
            fin = grupo[k + 1].ini if k + 1 < len(grupo) else fin_grupo
            partes = []
            for j, x in enumerate(grupo):
                t = x.w.upper() if cfg.mayusculas else x.w
                if j == k:
                    partes.append(
                        r"{\c&H00FFFF&\fscx" + f"{esc}" + r"\fscy" + f"{esc}" + "}" + t
                        + r"{\c&HFFFFFF&\fscx100\fscy100}"
                    )  # fmt: skip
                else:
                    partes.append(t)
            lineas.append(
                f"Dialogue: 0,{t_ass(w.ini)},{t_ass(fin)},Reel,,0,0,0,,{' '.join(partes)}"
            )
    return cab + "\n".join(lineas) + "\n"


class PasoSubtitulos(Paso):
    nombre = "subtitulos"
    version = 1
    entradas = ("voz.mp3", "guion.json")
    salidas = ("palabras.json", "subs.ass")

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.subtitulos.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"voz": hash_artefacto(ctx.carpeta, "voz.mp3"), "texto": ctx.guion().texto}

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        return {
            "subtitulos": ctx.cfg.subtitulos.model_dump(),
            "resolucion": [ctx.cfg.montaje.ancho, ctx.cfg.montaje.alto],
        }

    def run(self, ctx: Contexto) -> Coste:
        c = ctx.cfg.subtitulos
        guion = ctx.guion()
        tr: Transcriber = ctx.proveedor("transcribe", c.proveedor)
        res = tr.transcribir(ctx.ruta("voz.mp3"), c.idioma, pista=guion.texto)
        escribir_atomico(
            ctx.ruta("palabras.json"),
            json.dumps([p.model_dump() for p in res.palabras], ensure_ascii=False, indent=1),
        )
        escribir_atomico(ctx.ruta("subs.ass"), generar_ass(res.palabras, c, ctx.cfg.montaje))
        return res.coste
