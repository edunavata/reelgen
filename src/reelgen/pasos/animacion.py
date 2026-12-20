"""Paso animacion: las frases que el guion marca con una `animacion` pasan de imagen a video
(anim_NN.mp4, la imagen es el primer fotograma). Las demas las mueve el montaje."""

import math
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from ..artefactos import ficheros, hash_artefacto, sha_json
from ..costes import Coste
from ..direccion import exigir_direccion, presupuesto_imagenes
from ..errores import ConfigError, ProviderError
from ..modelos import Guion
from ..providers.base import VideoProvider
from .base import Contexto, Paso
from .subtitulos import cortes, leer_palabras


def segundos_clip(dur: float) -> int:
    """Duracion pedida: la de la frase y un margen, en segundos enteros (minimo 2)."""
    return max(2, math.ceil(dur + 0.3))


class PasoAnimacion(Paso):
    nombre = "animacion"
    version = 1
    entradas = ("guion.json", "img_*", "palabras.json")
    salidas = ("anim_*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.animacion.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"pedidos": {k: v for k, v in self.pedidos(ctx).items()}}

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        a = ctx.cfg.animacion
        return {"proveedor": a.proveedor, "modelo": a.modelo, "resolucion": a.resolucion,
                "activa": a.activa}  # fmt: skip

    def pedidos(self, ctx: Contexto) -> dict[str, tuple[str, int]]:
        """escena ("03") -> (huella sin duracion, segundos) de cada frase a animar."""
        if not ctx.cfg.animacion.activa:
            return {}
        g: Guion = ctx.guion()
        tramos = cortes([f.texto for f in g.frases], leer_palabras(ctx), ctx.cfg.montaje.cola_s)
        a, out = ctx.cfg.animacion, {}
        for i, (f, (d, h)) in enumerate(zip(g.frases, tramos, strict=True), 1):
            if f.requiere_animacion:
                img = hash_artefacto(ctx.carpeta, f"img_{i:02d}.*")
                out[f"{i:02d}"] = (
                    sha_json([img, f.animacion, a.modelo, a.resolucion]),
                    segundos_clip(h - d),
                )
        return out

    def _vale(self, ctx: Contexto, clave: str, huella: str, seg: int) -> bool:
        """El clip existe, es de esta imagen y accion, y dura lo bastante."""
        previo = ctx.meta.animaciones.get(clave, "")
        h, _, s = previo.partition(":")
        return (
            bool(ficheros(ctx.carpeta, f"anim_{clave}.mp4"))
            and h == huella
            and s.isdigit()
            and int(s) >= seg
        )

    def salida_valida(self, ctx: Contexto) -> bool:
        return all(self._vale(ctx, k, h, s) for k, (h, s) in self.pedidos(ctx).items())

    def escenas_reutilizadas(self, ctx: Contexto) -> Iterable[tuple[int, Literal["cache"]]]:
        return ((int(clave), "cache") for clave in self.pedidos(ctx))

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if (
            ctx.cfg.animacion.proveedor == "fake"
            or not ctx.cfg.animacion.activa
            or ctx.cfg.guion.visual == "local"
        ):
            return 0.0
        if incierto or not ctx.ruta("palabras.json").exists():
            return 3 * 4 * ctx.cfg.precios.video_usd_por_s
        pend = [s for k, (h, s) in self.pedidos(ctx).items() if not self._vale(ctx, k, h, s)]
        return sum(pend) * ctx.cfg.precios.video_usd_por_s + 0.01 * len(pend)

    def run(self, ctx: Contexto) -> Coste:
        pedidos = self.pedidos(ctx)
        g = ctx.guion()
        escenas_declarativas = {f"{i:02d}" for i, frase in enumerate(g.frases, 1) if frase.visual}
        for sobra in ficheros(ctx.carpeta, "anim_*"):  # clips antiguos de frases clásicas
            clave = sobra.stem.split("_")[1]
            if clave not in pedidos and clave not in escenas_declarativas:
                sobra.unlink()
                ctx.meta.animaciones.pop(clave, None)
        if not pedidos:
            return Coste()
        exigir_direccion(g, ctx.cfg, ctx.carpeta)
        if ctx.cfg.guion.visual == "mixto" and ctx.cfg.animacion.proveedor != "fake":
            video = sum(s for _, s in pedidos.values()) * ctx.cfg.precios.video_usd_por_s
            if presupuesto_imagenes(g, ctx.cfg) + video > ctx.cfg.guion.presupuesto_visual_usd:
                raise ConfigError("La duración medida de los clips supera el presupuesto visual")
        prov: VideoProvider = ctx.proveedor("video", ctx.cfg.animacion.proveedor)

        def una(clave: str) -> float:
            h, seg = pedidos[clave]
            if self._vale(ctx, clave, h, seg):
                ctx.log.info("animacion %s: saltada (clip valido)", clave)
                ctx.reuso(self.nombre, escena=int(clave))
                return 0.0
            i = int(clave)
            img = ficheros(ctx.carpeta, f"img_{clave}.*")[0]
            ctx.log.info("animacion %s: %d s, %s", clave, seg, g.frases[i - 1].animacion)
            try:
                c = ctx.llamada(
                    self.nombre, prov.nombre,
                    lambda: prov.animar(
                        img, str(g.frases[i - 1].animacion), seg, ctx.ruta(f"anim_{clave}.mp4")
                    ),
                    modelo=ctx.cfg.animacion.modelo, escena=i,
                )  # fmt: skip
            except ProviderError as e:
                raise ProviderError(f"Animacion de la frase {i}: {e}. Los clips hechos se "
                                    "conservan: vuelve a lanzar para reanudar") from e  # fmt: skip
            with ctx.lock:
                ctx.meta.animaciones[clave] = f"{h}:{seg}"
                ctx.guardar_meta()
            return c.usd

        # en serie: OpenRouter reserva el coste maximo de cada video en curso y con poco saldo da 402
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="anim") as ex:
            return Coste(usd=sum(ex.map(una, sorted(pedidos))))
