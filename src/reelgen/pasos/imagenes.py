"""Paso: guion (+ storyboard) -> img_NN.* (una por escena, en paralelo, con huella por escena).

Con storyboard, cada prompt lleva la ficha del personaje y del escenario, identica en todas las
escenas, y la imagen se pide con referencias: el retrato del personaje (personaje.png) donde sale
y, si el escenario se repite, la primera imagen de ese escenario. Esas escenas esperan a que su
referencia exista (dos fases).
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from ..artefactos import ficheros, hash_artefacto, sha, sha_json
from ..costes import Coste
from ..errores import ConfigError, ProviderError
from ..modelos import Guion, Storyboard
from ..providers.base import ImageProvider
from .base import Contexto, Paso
from .guion import leer_storyboard

VERSION = 1

PLANOS = {
    "general": "wide establishing shot",
    "medio": "medium shot",
    "primer_plano": "close-up shot",
    "detalle": "extreme close-up detail shot",
}


def huella_escena(prompt: str, estilo: str, modelo: str, proveedor: str) -> str:
    """Huella de una escena sin storyboard (videos de antes: no cambia)."""
    return sha_json([VERSION, prompt, estilo, modelo, proveedor])


# el modelo de imagen tiende a rotular calendarios, pantallas y carteles: se pide en cada prompt
SIN_TEXTO = (
    "Absolutely no text anywhere: no letters, numbers, words, captions, labels, logos or signs; "
    "calendars, screens, books, packaging and signs are blank or seen from an angle where "
    "nothing is legible"
)


def ficha_personaje(sb: Storyboard) -> str:
    assert sb.personaje is not None
    return f"Main character, {sb.personaje.nombre} (identity): {sb.personaje.descripcion}"


def prompt_retrato(sb: Storyboard) -> str:
    return (
        f"Character identity reference: full body portrait, standing, facing the camera, neutral "
        f"expression, plain simple clothes, plain neutral background. {ficha_personaje(sb)}. "
        f"{sb.estilo}. {SIN_TEXTO}"
    )


def animada(sb: Storyboard | None, n: int, i: int) -> bool:
    """La escena i (desde 1) se dibuja con una plantilla de animacion: no lleva imagen."""
    return bool(sb and len(sb.escenas) == n and sb.escenas[i - 1].animacion)


def referencia_escenario(sb: Storyboard, i: int) -> int | None:
    """Escena (desde 1) donde aparece por primera vez el escenario de la escena i, si es otra."""
    e = sb.escenas[i - 1].escenario
    if not e:
        return None
    primera = next(k for k, p in enumerate(sb.escenas, 1) if p.escenario == e and not p.animacion)
    return primera if primera != i else None


def prompt_escena(
    esc_prompt: str, sb: Storyboard, i: int, con_personaje: bool, con_lugar: bool
) -> str:
    """Prompt final: lo que se ve + ficha (identica en cada escena) + plano + animo + capas +
    estilo + sin texto."""
    plan = sb.escenas[i - 1]
    partes = [esc_prompt.rstrip(". ")]
    if plan.personaje and sb.personaje:
        partes.append(ficha_personaje(sb))
    if plan.escenario:
        lugar = next(x for x in sb.escenarios if x.id == plan.escenario)
        partes.append(f"Setting: {lugar.descripcion}")
    partes.append(f"Framing: {PLANOS[plan.plano]}")
    if plan.animo:
        quien = "the character's facial expression and body posture, " if plan.personaje else ""
        partes.append(f"Mood: {plan.animo}, conveyed through {quien}the lighting and the colors")
    if plan.parallax:
        partes.append(
            "Layered composition with a clear foreground, a middle ground and a distant background"
        )
    refs = []
    if con_personaje:
        refs.append(
            "same person as the reference portrait (same face, hair and build); clothes, pose and "
            "expression as described for this scene"
        )
    if con_lugar:
        refs.append(
            "keep the setting identical to the reference scene (same place, same objects, same light)"
        )
        if not plan.personaje:  # la referencia del lugar puede traer al protagonista
            refs.append("no people or characters from the reference scene appear in this image")
    if refs:
        partes.append("Reference images: " + "; ".join(refs))
    partes += [sb.estilo, SIN_TEXTO]
    return ". ".join(partes)


def retrato(ctx: Contexto) -> Path | None:
    f = ficheros(ctx.carpeta, "personaje.*")
    return f[0] if f else None


class PasoPersonaje(Paso):
    """Retrato de referencia del protagonista (personaje.*), si el storyboard tiene uno."""

    nombre = "personaje"
    pieza = "personaje"
    version = 1
    entradas = ("storyboard.json",)
    salidas = ("personaje.*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.imagenes.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        sb = leer_storyboard(ctx)  # solo la ficha: cambiar el plan de una escena no lo rehace
        return {"prompt": prompt_retrato(sb) if sb and sb.personaje else None}

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        i = ctx.cfg.imagenes
        return {"proveedor": i.proveedor, "modelo": i.modelo}

    def _hace_falta(self, ctx: Contexto) -> bool:
        sb = leer_storyboard(ctx)
        return bool(sb and sb.personaje)

    def salida_valida(self, ctx: Contexto) -> bool:
        return not self._hace_falta(ctx) or retrato(ctx) is not None

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        return 0.0 if ctx.cfg.imagenes.proveedor == "fake" else ctx.cfg.precios.imagen_usd

    def run(self, ctx: Contexto) -> Coste:
        for viejo in ficheros(ctx.carpeta, "personaje.*"):
            viejo.unlink()
        sb = leer_storyboard(ctx)
        if not sb or not sb.personaje:
            ctx.log.info("personaje: la historia no tiene protagonista")
            return Coste()
        prov: ImageProvider = ctx.proveedor("images", ctx.cfg.imagenes.proveedor)
        ctx.log.info("personaje: retrato de %s", sb.personaje.nombre)
        try:
            return prov.generar(prompt_retrato(sb), ctx.ruta("personaje")).coste
        except ProviderError as e:
            raise ProviderError(f"Retrato del personaje: {e}") from e


class PasoImagenes(Paso):
    nombre = "imagenes"
    version = VERSION
    entradas = ("guion.json", "storyboard.json", "personaje.*")
    salidas = ("img_*",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.imagenes.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        g = ctx.guion()  # el texto narrado no afecta a las imagenes
        h: dict[str, Any] = {"estilo": g.estilo, "prompts": [e.prompt for e in g.escenas]}
        if sb := leer_storyboard(ctx):  # sin storyboard (videos de antes), la huella de siempre
            h |= {"storyboard": sb.model_dump(exclude={"premisa"}),
                  "personaje": hash_artefacto(ctx.carpeta, "personaje.*")}  # fmt: skip
        return h

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        i = ctx.cfg.imagenes
        return {"proveedor": i.proveedor, "modelo": i.modelo, "aspect": i.aspect_ratio}

    def _guion(self, ctx: Contexto) -> Guion:
        return Guion.model_validate_json(ctx.ruta("guion.json").read_text(encoding="utf-8"))

    def salida_valida(self, ctx: Contexto) -> bool:
        n, sb = len(self._guion(ctx).escenas), leer_storyboard(ctx)
        return all(
            animada(sb, n, i) or ficheros(ctx.carpeta, f"img_{i:02d}.*") for i in range(1, n + 1)
        )

    def pedido(
        self, ctx: Contexto, guion: Guion, sb: Storyboard | None, i: int
    ) -> tuple[str, list[Path], str] | int:
        """(prompt, referencias, huella) de la escena i, o la escena de la que depende si su
        imagen de referencia aun no existe."""
        c, esc = ctx.cfg.imagenes, guion.escenas[i - 1]
        if sb is None or len(sb.escenas) != len(guion.escenas):
            prompt = f"{esc.prompt}. {guion.estilo}"
            return prompt, [], huella_escena(esc.prompt, guion.estilo, c.modelo, c.proveedor)
        refs: list[Path] = []
        foto = retrato(ctx)
        con_personaje = bool(sb.escenas[i - 1].personaje and sb.personaje and foto)
        if con_personaje and foto:
            refs.append(foto)
        if (k := referencia_escenario(sb, i)) is not None:
            previa = ficheros(ctx.carpeta, f"img_{k:02d}.*")
            if not previa:
                return k
            refs.append(previa[0])
        prompt = prompt_escena(esc.prompt, sb, i, con_personaje, k is not None)
        h = sha_json([2, prompt, [sha(r.read_bytes()) for r in refs], c.modelo, c.proveedor])
        return prompt, refs, h

    def estado_escena(self, ctx: Contexto, guion: Guion, i: int) -> tuple[bool, str]:
        """(pendiente, motivo) de la imagen de la escena i, segun su origen y su huella."""
        previas = ficheros(ctx.carpeta, f"img_{i:02d}.*")
        if animada(leer_storyboard(ctx), len(guion.escenas), i):
            return False, ""  # la dibuja su plantilla en el montaje
        if ctx.meta.origen.get(f"imagen:{i}", "generado") != "generado":
            return (not previas, "falta el fichero de la pieza manual/fijada")
        if not previas:
            return True, "no existe"
        pedido = self.pedido(ctx, guion, leer_storyboard(ctx), i)
        if isinstance(pedido, int):
            return True, f"depende de imagen:{pedido}"
        previa = ctx.meta.imagenes.get(f"{i:02d}")
        if previa is None:
            return True, "pendiente de regenerar"
        if previa != pedido[2]:
            return True, "cambio su prompt, su ficha, su referencia o el modelo"
        return False, ""

    def escenas_pendientes(self, ctx: Contexto) -> list[int]:
        g, sb = self._guion(ctx), leer_storyboard(ctx)
        n = len(g.escenas)
        return [
            i for i in range(1, n + 1) if not animada(sb, n, i) and self.estado_escena(ctx, g, i)[0]
        ]

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if ctx.cfg.imagenes.proveedor == "fake":
            return 0.0
        g = ctx.cfg.guion
        n = (g.escenas_min + g.escenas_max) // 2 if incierto else len(self.escenas_pendientes(ctx))
        return n * ctx.cfg.precios.imagen_usd

    def run(self, ctx: Contexto) -> Coste:
        guion, c = self._guion(ctx), ctx.cfg.imagenes
        sb = leer_storyboard(ctx)
        prov: ImageProvider = ctx.proveedor("images", c.proveedor)
        n = len(guion.escenas)
        for sobra in ficheros(ctx.carpeta, "img_*"):  # escenas que ya no existen o son animadas
            k = int(sobra.stem.split("_")[1])
            if k > n or (animada(sb, n, k) and ctx.meta.origen.get(f"imagen:{k}") is None):
                sobra.unlink()

        def una(i: int) -> Coste:
            clave = f"{i:02d}"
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
            pedido = self.pedido(ctx, guion, sb, i)
            if isinstance(pedido, int):  # no pasa: su referencia es de la primera fase
                raise ProviderError(f"falta la imagen de referencia img_{pedido:02d}")
            prompt, refs, h = pedido
            if previas and ctx.meta.imagenes.get(clave) == h:
                ctx.log.info("imagen %s: saltada (huella igual)", clave)
                return Coste()
            for p in previas:
                p.unlink()
            ctx.log.info("imagen %s: generando (%d referencias)", clave, len(refs))
            img = prov.generar(prompt, ctx.ruta(f"img_{clave}"), refs)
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

        usa_sb = sb is not None and len(sb.escenas) == n
        segunda = {i for i in range(1, n + 1) if usa_sb and sb and referencia_escenario(sb, i)}
        dibujadas = {i for i in range(1, n + 1) if animada(sb, n, i)}
        total = 0.0
        with ThreadPoolExecutor(max_workers=c.paralelo, thread_name_prefix="img") as ex:
            # primero las que no dependen de otra imagen; luego las que la usan de referencia
            primera = [i for i in range(1, n + 1) if i not in segunda | dibujadas]
            for fase in (primera, sorted(segunda - dibujadas)):
                futuros = [ex.submit(con_contexto, i) for i in fase]
                try:
                    for f in as_completed(futuros):
                        total += f.result().usd
                except BaseException:
                    for f in futuros:  # no se lanzan mas peticiones de pago tras el primer fallo
                        f.cancel()
                    raise
        return Coste(usd=total)
