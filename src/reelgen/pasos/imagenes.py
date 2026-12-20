"""Pasos personaje e imagenes. Una imagen por frase, con el retrato del protagonista y la imagen
anterior del mismo lugar como referencias (misma cara, mismo sitio, misma luz). Al terminar, el
LLM mira una hoja con las imagenes nuevas y manda rehacer, una sola vez, las deformes o las que no
cuentan su frase (`revision.json`)."""

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np

from ..artefactos import escribir_atomico, ficheros, hash_artefacto, sha_json
from ..costes import Coste
from ..direccion import exigir_direccion
from ..errores import ConfigError, ProviderError
from ..modelos import Guion, Revision
from ..providers.base import ImageProvider, LLMProvider
from .base import Contexto, Paso
from .guion import extraer_json

VERSION = 3
SIN_TEXTO = "No text, letters, captions, logos or signs anywhere in the image."

REVISOR = (
    "Eres director de arte de reels. Revisas una hoja con las imagenes numeradas de un reel y su "
    "guion. Marca SOLO las imagenes NUEVAS con un fallo claro: anatomia deforme (cabezas, manos o "
    "patas de mas o de menos, caras rotas), texto legible, el personaje no es el mismo que en las "
    "demas, el lugar o la luz no casan con otra imagen del mismo lugar, o la imagen no cuenta lo "
    "que dice su frase. No marques gustos. Para cada una escribe un prompt nuevo en ingles, "
    "concreto, que corrija el fallo. Ademas, en la imagen 1 va un titular grande durante el "
    "primer segundo: di en que franja horizontal tapa menos (ninguna cara ni lo importante): "
    '"arriba" (10-25 % de la altura), "medio" (40-55 %) o "abajo" (80-92 %). '
    'Devuelve SOLO JSON: {"rehacer": [{"n": 2, "motivo": "en espanol", "imagen": "..."}], '
    '"titular": "arriba"}'
)


def recortar_bordes(img: np.ndarray) -> np.ndarray:
    """Quita marcos uniformes (blancos o negros) que el modelo a veces dibuja alrededor."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

    def plano(linea: np.ndarray) -> bool:
        return bool(linea.std() < 6 and (linea.mean() > 235 or linea.mean() < 15))

    h, w = g.shape
    t, b, iz, de = 0, h, 0, w
    while t < h // 8 and plano(g[t, iz:de]):
        t += 1
    while b > h - h // 8 and plano(g[b - 1, iz:de]):
        b -= 1
    while iz < w // 8 and plano(g[t:b, iz]):
        iz += 1
    while de > w - w // 8 and plano(g[t:b, de - 1]):
        de -= 1
    return img[t:b, iz:de]


def limpiar(ruta: Path) -> None:
    img = cv2.imread(str(ruta))
    if img is not None and (rec := recortar_bordes(img)).shape != img.shape:
        cv2.imwrite(str(ruta), rec)


def retrato(ctx: Contexto) -> Path | None:
    f = ficheros(ctx.carpeta, "personaje.*")
    return f[0] if f else None


def prompt_retrato(g: Guion, estilo: str) -> str:
    return (f"Character reference sheet: one person, full body, standing, facing the camera, "
            f"relaxed expression, on a plain flat light grey background. {g.personaje}. "
            f"Style: {estilo}. {SIN_TEXTO}")  # fmt: skip


def referencia_lugar(g: Guion, i: int) -> int | None:
    """Frase (desde 1) anterior mas cercana en el mismo lugar que la frase i."""
    lugar = g.frases[i - 1].lugar.strip().lower()
    if not lugar:
        return None
    return next((j for j in range(i - 1, 0, -1) if g.frases[j - 1].requiere_imagen and g.frases[j - 1].lugar.strip().lower() == lugar),
                None)  # fmt: skip


def leer_revision(ctx: Contexto) -> Revision:
    r = ctx.ruta("revision.json")
    return Revision.model_validate_json(r.read_text(encoding="utf-8")) if r.exists() else Revision()


def prompt_de(g: Guion, i: int, rev: Revision) -> str:
    """Lo que se pide para la frase i: el del guion o, si la revision lo corrigio y la frase no
    ha cambiado desde entonces, el corregido."""
    f, clave = g.frases[i - 1], f"{i:02d}"
    nuevo = next((r.imagen for r in reversed(rev.rehacer) if r.n == i), None)
    return nuevo if nuevo and rev.prompts.get(clave) == f.imagen else f.imagen


def hoja(rutas: list[Path | None], destino: Path) -> None:
    """Rejilla numerada (4 columnas) para la revision."""
    celdas = []
    for i, r in enumerate(rutas, 1):
        im = cv2.imread(str(r)) if r else None
        im = cv2.resize(im if im is not None else np.zeros((640, 360, 3), np.uint8), (360, 640))
        cv2.rectangle(im, (0, 0), (90, 70), (0, 0, 0), -1)
        cv2.putText(im, str(i), (12, 56), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 4)
        celdas.append(im)
    while len(celdas) % 4:
        celdas.append(np.zeros_like(celdas[0]))
    filas = [np.hstack(celdas[k : k + 4]) for k in range(0, len(celdas), 4)]
    cv2.imwrite(str(destino), np.vstack(filas))


class PasoPersonaje(Paso):
    """Retrato de referencia del protagonista (personaje.*), si el guion tiene uno."""

    nombre = "personaje"
    pieza = "personaje"
    version = 2
    entradas = ("guion.json",)
    salidas = ("personaje.*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.imagenes.proveedor

    def ficha(self, g: Guion) -> str | None:
        if any(f.visual for f in g.frases) and not any(
            f.personaje and f.requiere_imagen for f in g.frases
        ):
            return None
        return g.personaje

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"ficha": self.ficha(ctx.guion())}  # cambiar una frase no rehace el retrato

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        i = ctx.cfg.imagenes
        return {"proveedor": i.proveedor, "modelo": i.modelo, "estilo": i.estilo}

    def salida_valida(self, ctx: Contexto) -> bool:
        return not self.ficha(ctx.guion()) or retrato(ctx) is not None

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if (
            ctx.cfg.imagenes.proveedor == "fake"
            or ctx.cfg.guion.visual == "local"
            or (not incierto and ctx.ruta("guion.json").exists() and not self.ficha(ctx.guion()))
        ):
            return 0.0
        return ctx.cfg.precios.imagen_usd

    def run(self, ctx: Contexto) -> Coste:
        g = ctx.guion()
        exigir_direccion(g, ctx.cfg, ctx.carpeta)
        ficha = self.ficha(g)
        if ficha or all(f.visual is None for f in g.frases):
            for viejo in ficheros(ctx.carpeta, "personaje.*"):
                viejo.unlink()
        if not ficha:
            ctx.log.info("personaje: el plan no requiere retrato")
            return Coste()
        prov: ImageProvider = ctx.proveedor("images", ctx.cfg.imagenes.proveedor)
        try:
            img = ctx.llamada(
                self.nombre, prov.nombre,
                lambda: prov.generar(prompt_retrato(g, ctx.cfg.imagenes.estilo), ctx.ruta("personaje")),
                modelo=ctx.cfg.imagenes.modelo,
            )  # fmt: skip
        except ProviderError as e:
            raise ProviderError(f"Retrato del personaje: {e}") from e
        limpiar(img.ruta)
        return img.coste


class PasoImagenes(Paso):
    nombre = "imagenes"
    version = VERSION
    entradas = ("guion.json", "personaje.*")
    salidas = ("img_*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.imagenes.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.guion()  # el texto narrado no afecta a las imagenes
        return {"frases": [
            f.model_dump(include={"imagen", "personaje", "lugar"}) if f.requiere_imagen else None
            for f in g.frases
        ], "ficha": g.personaje, "retrato": hash_artefacto(ctx.carpeta, "personaje.*")}  # fmt: skip

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        i = ctx.cfg.imagenes
        return {"proveedor": i.proveedor, "modelo": i.modelo, "aspect": i.aspect_ratio,
                "estilo": i.estilo, "revisar": i.revisar}  # fmt: skip

    def salida_valida(self, ctx: Contexto) -> bool:
        return all(
            ficheros(ctx.carpeta, f"img_{i:02d}.*")
            for i, frase in enumerate(ctx.guion().frases, 1)
            if frase.requiere_imagen
        )

    def pedido(self, ctx: Contexto, g: Guion, i: int, rev: Revision) -> tuple[str, list[Path], str]:
        """(prompt final, referencias, huella) de la frase i."""
        c, f = ctx.cfg.imagenes, g.frases[i - 1]
        partes, refs = [prompt_de(g, i, rev).rstrip(". ")], []
        foto = retrato(ctx)
        if f.personaje and g.personaje and foto:
            partes.append("The main character is the person in the reference portrait (same "
                          f"face, hair and build): {g.personaje}")  # fmt: skip
            refs.append(foto)
        k = referencia_lugar(g, i)
        if k is not None and (previa := ficheros(ctx.carpeta, f"img_{k:02d}.*")):
            partes.append("Same place as the reference scene: keep its layout, objects, light "
                          "and color palette")  # fmt: skip
            refs.append(previa[0])
        partes += [f"Style: {c.estilo}", "Vertical 9:16 full-bleed composition", SIN_TEXTO]
        prompt = ". ".join(partes)
        # la referencia del lugar entra por su numero, no por su contenido: rehacer una imagen no
        # obliga a pagar de nuevo todas las de su lugar
        retrato_h = hash_artefacto(ctx.carpeta, "personaje.*") if foto in refs else ""
        h = sha_json([VERSION, prompt, k, retrato_h, c.modelo, c.proveedor])
        return prompt, refs, h

    def estado_escena(self, ctx: Contexto, g: Guion, i: int) -> tuple[bool, str]:
        """(pendiente, motivo) de la imagen de la frase i, segun su origen y su huella."""
        if not g.frases[i - 1].requiere_imagen:
            return False, "escena local"
        previas = ficheros(ctx.carpeta, f"img_{i:02d}.*")
        if ctx.meta.origen.get(f"imagen:{i}", "generado") != "generado":
            return (not previas, "falta el fichero de la pieza manual/fijada")
        if not previas:
            return True, "no existe"
        previa = ctx.meta.imagenes.get(f"{i:02d}")
        if previa is None:
            return True, "pendiente de regenerar"
        if previa != self.pedido(ctx, g, i, leer_revision(ctx))[2]:
            return True, "cambio su prompt, su ficha, su referencia o el modelo"
        return False, ""

    def pendientes(self, ctx: Contexto) -> list[int]:
        g = ctx.guion()
        return [i for i in range(1, len(g.frases) + 1) if self.estado_escena(ctx, g, i)[0]]

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if ctx.cfg.imagenes.proveedor == "fake" or ctx.cfg.guion.visual == "local":
            return 0.0
        n = 8 if incierto else len(self.pendientes(ctx))
        return n * ctx.cfg.precios.imagen_usd * (1.25 if ctx.cfg.imagenes.revisar else 1)

    def escenas_reutilizadas(
        self, ctx: Contexto
    ) -> Iterable[tuple[int, Literal["cache", "manual", "fijado"]]]:
        return (
            (i, self._origen_cache(ctx, i))
            for i, f in enumerate(ctx.guion().frases, 1)
            if f.requiere_imagen
        )

    @staticmethod
    def _origen_cache(ctx: Contexto, i: int) -> Literal["cache", "manual", "fijado"]:
        origen = ctx.meta.origen.get(f"imagen:{i}", "generado")
        return "cache" if origen == "generado" else origen

    def run(self, ctx: Contexto) -> Coste:
        g, c = ctx.guion(), ctx.cfg.imagenes
        exigir_direccion(g, ctx.cfg, ctx.carpeta)
        n = len(g.frases)
        for sobra in ficheros(ctx.carpeta, "img_*"):  # frases que ya no existen
            if int(sobra.stem.split("_")[1]) > n:
                sobra.unlink()
        pedidas = []
        for i, frase in enumerate(g.frases, 1):
            if not frase.requiere_imagen:
                continue
            if self.estado_escena(ctx, g, i)[0]:
                pedidas.append(i)
            else:
                ctx.reuso(self.nombre, escena=i, estado=self._origen_cache(ctx, i))
        hechas = self._generar(ctx, g, pedidas)
        total = hechas.usd
        if c.revisar and hechas.detalle:
            total += self._revisar(ctx, g, [int(x) for x in hechas.detalle.split(",")])
        return Coste(usd=total)

    def _generar(
        self, ctx: Contexto, g: Guion, pedidas: list[int], *, rehacer: bool = False
    ) -> Coste:
        """Genera las imagenes pedidas por oleadas: primero las que no usan como referencia otra
        imagen pendiente. `detalle` = numeros generados, separados por comas."""
        if not pedidas:
            return Coste()
        prov: ImageProvider = ctx.proveedor("images", ctx.cfg.imagenes.proveedor)
        rev = leer_revision(ctx)

        def una(i: int) -> float:
            clave = f"{i:02d}"
            origen = ctx.meta.origen.get(f"imagen:{i}", "generado")
            if origen != "generado":  # manual/fijada: nunca se regenera ni se sobrescribe
                if not ficheros(ctx.carpeta, f"img_{clave}.*"):
                    raise ConfigError(f"imagen:{i} es {origen} pero falta img_{clave}.*: usa "
                                      f"`reel soltar imagen:{i}` o `reel usar imagen:{i} <archivo>`")  # fmt: skip
                return 0.0
            prompt, refs, h = self.pedido(ctx, g, i, rev)
            for p in ficheros(ctx.carpeta, f"img_{clave}.*"):
                p.unlink()
            ctx.log.info("imagen %s: generando (%d referencias)", clave, len(refs))
            try:
                img = ctx.llamada(
                    self.nombre, prov.nombre, lambda: prov.generar(prompt, ctx.ruta(f"img_{clave}"), refs),
                    modelo=ctx.cfg.imagenes.modelo, escena=i, reintento=rehacer,
                )  # fmt: skip
            except ProviderError as e:
                raise ProviderError(f"Imagen de la frase {i}: {e}. Las ya generadas se conservan: "
                                    "vuelve a lanzar para reanudar") from e  # fmt: skip
            limpiar(img.ruta)
            with ctx.lock:  # se guarda ya: si otra falla, esta no se repite al reanudar
                ctx.meta.imagenes[clave] = h
                ctx.guardar_meta()
            return img.coste.usd

        generadas = [
            i for i in pedidas if ctx.meta.origen.get(f"imagen:{i}", "generado") == "generado"
        ]
        total = _por_oleadas(g, pedidas, una, ctx.cfg.imagenes.paralelo)
        return Coste(usd=total, detalle=",".join(map(str, generadas)))

    def _revisar(self, ctx: Contexto, g: Guion, nuevas: list[int]) -> float:
        rutas = [
            next(iter(ficheros(ctx.carpeta, f"img_{i:02d}.*")), None) if f.requiere_imagen else None
            for i, f in enumerate(g.frases, 1)
        ]
        hoja(rutas, ctx.ruta(".hoja_imagenes.png"))
        guion = "\n".join(f"{i}. {f.texto}" for i, f in enumerate(g.frases, 1))
        llm: LLMProvider = ctx.proveedor("llm", ctx.cfg.guion.proveedor)
        r = ctx.llamada(
            self.nombre, llm.nombre,
            lambda: llm.completar(
                REVISOR, f"Guion:\n{guion}\n\nImagenes nuevas: {nuevas}", ctx.ruta(".hoja_imagenes.png")
            ),
            modelo=ctx.cfg.guion.modelo_activo,
        )  # fmt: skip
        try:
            respuesta = Revision.model_validate(extraer_json(r.texto))
        except ValueError as e:
            ctx.log.warning("revision: respuesta no valida, sigo sin revisar (%s)", e)
            return r.coste.usd
        rev = leer_revision(ctx)
        pedidos = [p for p in respuesta.rehacer if p.n in nuevas]
        if respuesta.titular and 1 not in {p.n for p in pedidos}:
            rev.titular, rev.titular_img = (
                respuesta.titular,
                hash_artefacto(ctx.carpeta, "img_01.*"),
            )
            ctx.log.info("revision: titular en la franja %s", rev.titular)
        escribir_atomico(ctx.ruta("revision.json"), rev.model_dump_json(indent=1))
        if not pedidos:
            ctx.log.info("revision: imagenes correctas")
            return r.coste.usd
        for p in pedidos:
            ctx.log.info("revision: rehago la %d: %s", p.n, p.motivo)
            rev.rehacer.append(p)
            rev.prompts[f"{p.n:02d}"] = g.frases[p.n - 1].imagen
        escribir_atomico(ctx.ruta("revision.json"), rev.model_dump_json(indent=1))
        return r.coste.usd + self._generar(ctx, g, sorted(p.n for p in pedidos), rehacer=True).usd


def _por_oleadas(g: Guion, pedidas: list[int], una: Callable[[int], float], paralelo: int) -> float:
    pendientes, total = set(pedidas), 0.0
    with ThreadPoolExecutor(max_workers=paralelo, thread_name_prefix="img") as ex:
        while pendientes:
            listas = sorted(i for i in pendientes if referencia_lugar(g, i) not in pendientes)
            futuros = [ex.submit(una, i) for i in listas]
            try:
                total += sum(f.result() for f in futuros)
            except BaseException:
                for f in futuros:  # no se lanzan mas peticiones de pago tras el primer fallo
                    f.cancel()
                raise
            pendientes -= set(listas)
    return total
