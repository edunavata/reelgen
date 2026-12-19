"""Paso 4: guion -> img_NN.* (una por escena, en paralelo, con huella por escena)."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from ..artefactos import ficheros, sha_json
from ..costes import Coste
from ..errores import ConfigError, ProviderError
from ..modelos import Guion
from ..providers.base import ImageProvider
from .base import Contexto, Paso

VERSION = 1


def huella_escena(prompt: str, estilo: str, modelo: str, proveedor: str) -> str:
    return sha_json([VERSION, prompt, estilo, modelo, proveedor])


class PasoImagenes(Paso):
    nombre = "imagenes"
    version = VERSION
    entradas = ("guion.json",)
    salidas = ("img_*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.imagenes.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.guion()  # el texto narrado no afecta a las imagenes
        return {"estilo": g.estilo, "prompts": [e.prompt for e in g.escenas]}

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        i = ctx.cfg.imagenes
        return {"proveedor": i.proveedor, "modelo": i.modelo, "aspect": i.aspect_ratio}

    def _guion(self, ctx: Contexto) -> Guion:
        return Guion.model_validate_json(ctx.ruta("guion.json").read_text(encoding="utf-8"))

    def salida_valida(self, ctx: Contexto) -> bool:
        n = len(self._guion(ctx).escenas)
        return all(ficheros(ctx.carpeta, f"img_{i:02d}.*") for i in range(1, n + 1))

    def estado_escena(self, ctx: Contexto, guion: Guion, i: int) -> tuple[bool, str]:
        """(pendiente, motivo) de la imagen de la escena i, segun su origen y su huella."""
        c = ctx.cfg.imagenes
        previas = ficheros(ctx.carpeta, f"img_{i:02d}.*")
        if ctx.meta.origen.get(f"imagen:{i}", "generado") != "generado":
            return (not previas, "falta el fichero de la pieza manual/fijada")
        if not previas:
            return True, "no existe"
        esc = guion.escenas[i - 1]
        h = huella_escena(esc.prompt, guion.estilo, c.modelo, c.proveedor)
        previa = ctx.meta.imagenes.get(f"{i:02d}")
        if previa is None:
            return True, "pendiente de regenerar"
        if previa != h:
            return True, "cambio su prompt, el estilo o el modelo"
        return False, ""

    def escenas_pendientes(self, ctx: Contexto) -> list[int]:
        g = self._guion(ctx)
        return [i for i in range(1, len(g.escenas) + 1) if self.estado_escena(ctx, g, i)[0]]

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if ctx.cfg.imagenes.proveedor == "fake":
            return 0.0
        g = ctx.cfg.guion
        n = (g.escenas_min + g.escenas_max) // 2 if incierto else len(self.escenas_pendientes(ctx))
        return n * ctx.cfg.precios.imagen_usd

    def run(self, ctx: Contexto) -> Coste:
        guion, c = self._guion(ctx), ctx.cfg.imagenes
        prov: ImageProvider = ctx.proveedor("images", c.proveedor)
        for sobra in ficheros(ctx.carpeta, "img_*"):  # escenas que ya no existen
            if int(sobra.stem.split("_")[1]) > len(guion.escenas):
                sobra.unlink()

        def una(i: int) -> Coste:
            clave = f"{i:02d}"
            esc = guion.escenas[i - 1]
            h = huella_escena(esc.prompt, guion.estilo, c.modelo, c.proveedor)
            previas = ficheros(ctx.carpeta, f"img_{clave}.*")
            origen = ctx.meta.origen.get(f"imagen:{i}", "generado")
            if origen != "generado":  # manual/fijada: nunca se regenera ni se sobrescribe
                if not previas:
                    raise ConfigError(
                        f"imagen:{i} es {origen} pero falta img_{clave}.*: usa `reel soltar imagen:{i}` "
                        f"para volver a generarla o `reel usar imagen:{i} <archivo>`"
                    )
                ctx.log.info("imagen %s: %s, no se regenera", clave, origen)
                return Coste()
            if previas and ctx.meta.imagenes.get(clave) == h:
                ctx.log.info("imagen %s: saltada (huella igual)", clave)
                return Coste()
            for p in previas:
                p.unlink()
            ctx.log.info("imagen %s: generando", clave)
            img = prov.generar(f"{esc.prompt}. {guion.estilo}", ctx.ruta(f"img_{clave}"))
            with ctx.lock:  # se guarda ya: si otra falla, esta no se repite al reanudar
                ctx.meta.imagenes[clave] = h
                ctx.guardar_meta()
            return img.coste

        def con_contexto(i: int) -> Coste:
            try:
                return una(i)
            except ProviderError as e:
                raise ProviderError(
                    f"Imagen de la escena {i} ({guion.escenas[i - 1].prompt[:50]}...): {e}. "
                    "Las ya generadas se conservan: vuelve a lanzar para reanudar"
                ) from e

        total = 0.0
        with ThreadPoolExecutor(max_workers=c.paralelo, thread_name_prefix="img") as ex:
            futuros = [ex.submit(con_contexto, i) for i in range(1, len(guion.escenas) + 1)]
            try:
                for f in as_completed(futuros):
                    total += f.result().usd
            except BaseException:
                for f in futuros:  # no se lanzan mas peticiones de pago tras el primer fallo
                    f.cancel()
                raise
        return Coste(usd=total)
