"""Paso 4: guion -> img_NN.* (una por escena, en paralelo, con huella por escena)."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from ..artefactos import ficheros, sha_json
from ..costes import Coste
from ..errores import ProviderError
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
