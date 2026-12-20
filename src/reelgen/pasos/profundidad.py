"""Paso: img_NN.* -> profundidad_NN.png (un mapa por imagen, con huella por escena).

El mapa se guarda en gris de 16 bits dividido por su maximo: 1 = lo mas cercano y 0 = infinito.
No se estira al rango completo: asi un mapa casi uniforme se queda casi uniforme y el montaje
puede renunciar al parallax en esa escena. Con `[montaje] movimiento = "plano"` no hace nada.
"""

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..artefactos import ficheros, sha, sha_json
from ..costes import Coste
from ..errores import ProviderError
from ..providers.base import DepthEstimator
from .base import Contexto, Paso

VERSION = 1


def ruta_mapa(escena: int) -> str:
    return f"profundidad_{escena:02d}.png"


def normalizar(d: np.ndarray) -> np.ndarray:
    d = np.clip(np.nan_to_num(d.astype(np.float32)), 0, None)
    m = float(d.max())
    return d / m if m > 0 else d


class PasoProfundidad(Paso):
    nombre = "profundidad"
    version = VERSION
    entradas = ("img_*",)
    salidas = ("profundidad_*",)
    pieza = "profundidad"

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.profundidad.proveedor

    def _activo(self, ctx: Contexto) -> bool:
        return ctx.cfg.montaje.movimiento == "parallax"

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        p = ctx.cfg.profundidad
        return {"activo": self._activo(ctx), "proveedor": p.proveedor, "modelo": p.modelo}

    def _huella(self, ctx: Contexto, imagen: bytes) -> str:
        p = ctx.cfg.profundidad
        return sha_json([VERSION, sha(imagen), p.proveedor, p.modelo])

    def _imagenes(self, ctx: Contexto) -> list[tuple[int, Path]]:
        n = len(ctx.guion().escenas)
        return [
            (i, f[0]) for i in range(1, n + 1) if (f := ficheros(ctx.carpeta, f"img_{i:02d}.*"))
        ]

    def salida_valida(self, ctx: Contexto) -> bool:
        if not self._activo(ctx):
            return True
        # las escenas animadas no tienen imagen ni mapa
        return all(ctx.ruta(ruta_mapa(i)).exists() for i, _ in self._imagenes(ctx))

    def run(self, ctx: Contexto) -> Coste:
        if not self._activo(ctx):
            ctx.log.info("profundidad: movimiento plano, no hace falta")
            return Coste()
        imagenes = self._imagenes(ctx)
        validos = {ruta_mapa(i) for i, _ in imagenes}
        for sobra in ficheros(ctx.carpeta, "profundidad_*"):  # escenas que ya no existen
            if sobra.name not in validos:
                sobra.unlink()
        prov: DepthEstimator | None = None
        for i, img in imagenes:
            clave, destino = f"{i:02d}", ctx.ruta(ruta_mapa(i))
            h = self._huella(ctx, img.read_bytes())
            if destino.exists() and ctx.meta.profundidad.get(clave) == h:
                continue
            prov = prov or ctx.proveedor("depth", ctx.cfg.profundidad.proveedor)
            ctx.log.info("profundidad %s: estimando", clave)
            d = normalizar(prov.estimar(img))
            tmp = destino.with_name(f".{destino.name}.tmp.png")
            if not cv2.imwrite(str(tmp), np.round(d * 65535).astype(np.uint16)):
                raise ProviderError(f"No se pudo escribir {destino.name}")
            tmp.replace(destino)
            with ctx.lock:
                ctx.meta.profundidad[clave] = h
                ctx.guardar_meta()
        return Coste()
