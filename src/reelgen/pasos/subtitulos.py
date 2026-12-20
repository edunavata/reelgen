"""Paso subtitulos: voz + guion -> palabras.json (tiempo de cada palabra). Con la voz generada,
los tiempos vienen del TTS; con una voz manual, de un alineador ([subtitulos] proveedor)."""

import json
from typing import Any

from ..artefactos import escribir_atomico, hash_artefacto, sha
from ..costes import Coste
from ..errores import ProviderError
from ..modelos import Palabra
from ..providers.align.elevenlabs import SinPermisoForcedAlignment
from ..providers.base import Alineador
from .base import Contexto, Paso
from .voz import TIEMPOS


def tiempos_de_la_voz(ctx: Contexto, n: int) -> list[Palabra] | None:
    """Los tiempos que guardo el paso voz, si son de este voz.mp3 y del mismo texto."""
    ruta = ctx.ruta(TIEMPOS)
    if not ruta.exists():
        return None
    d = json.loads(ruta.read_text(encoding="utf-8"))
    if d.get("voz") != sha(ctx.ruta("voz.mp3").read_bytes()) or len(d["palabras"]) != n:
        return None
    return [Palabra(**p) for p in d["palabras"]]


class PasoSubtitulos(Paso):
    nombre = "subtitulos"
    version = 5
    entradas = ("voz.mp3", "guion.json")
    salidas = ("palabras.json",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.subtitulos.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"voz": hash_artefacto(ctx.carpeta, "voz.mp3"), "texto": ctx.guion().texto}

    def run(self, ctx: Contexto) -> Coste:
        texto = ctx.guion().texto
        palabras, coste = tiempos_de_la_voz(ctx, len(texto.split())), Coste()
        if palabras is None:
            al: Alineador = ctx.proveedor("align", ctx.cfg.subtitulos.proveedor)
            ctx.log.info("subtitulos: alineando la voz con %s", al.nombre)
            try:
                res = ctx.llamada(
                    self.nombre, al.nombre, lambda: al.alinear(ctx.ruta("voz.mp3"), texto)
                )
            except SinPermisoForcedAlignment:
                # solo cae a local si falta este permiso; otros errores siguen parando
                ctx.log.warning(
                    "subtitulos: la clave de ElevenLabs no tiene permiso forced_alignment; "
                    'uso "proporcional" (local, aproximado)'
                )
                al = ctx.proveedor("align", "proporcional")
                res = ctx.llamada(
                    self.nombre, al.nombre, lambda: al.alinear(ctx.ruta("voz.mp3"), texto)
                )
            palabras, coste = res.palabras, res.coste
            if not palabras:
                raise ProviderError("el alineador no devolvio ninguna palabra")
            # el texto del guion manda (ortografia y puntuacion); los tiempos, los del alineador
            ws = texto.split()
            if len(palabras) == len(ws):
                palabras = [
                    Palabra(w=w, ini=p.ini, fin=p.fin) for w, p in zip(ws, palabras, strict=True)
                ]
        else:
            ctx.reuso(self.nombre)
        escribir_atomico(ctx.ruta("palabras.json"),
                         json.dumps([p.model_dump() for p in palabras], ensure_ascii=False))  # fmt: skip
        ctx.log.info("subtitulos: %d palabras", len(palabras))
        return coste


def leer_palabras(ctx: Contexto) -> list[Palabra]:
    return [Palabra(**p) for p in json.loads(ctx.ruta("palabras.json").read_text(encoding="utf-8"))]


def cortes(textos: list[str], palabras: list[Palabra], cola_s: float) -> list[tuple[float, float]]:
    """(desde, hasta) de cada frase: empieza con su primera palabra (la primera, en 0) y acaba
    donde empieza la siguiente; la ultima, `cola_s` despues de su ultima palabra. Si el alineador
    no devolvio una palabra por palabra del guion, se reparte en proporcion."""
    total = sum(len(t.split()) for t in textos)
    escala = len(palabras) / max(1, total)
    inicios, k = [], 0
    for t in textos:
        inicios.append(palabras[min(len(palabras) - 1, round(k * escala))].ini if k else 0.0)
        k += len(t.split())
    fin = palabras[-1].fin + cola_s
    return list(zip(inicios, [*inicios[1:], fin], strict=True))
