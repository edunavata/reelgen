"""Paso montaje: todo -> reel.mp4 con Remotion (planos con movimiento, subtitulos palabra a
palabra, titular, golpes y musica) y la sonoridad normalizada con ffmpeg."""

import json
import math
import shutil
import subprocess
from collections.abc import Iterable
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Literal

import cv2
import numpy as np

from ..artefactos import escribir_atomico, ficheros, hash_artefacto, sha_archivo, sha_json
from ..biblioteca import preparar_emoji
from ..config import raiz
from ..costes import Coste, Evento
from ..errores import ConfigError, ProviderError
from ..ffmpeg import correr, duracion
from ..modelos import Guion, Palabra, token
from ..visual import COMPONENTES, Emoji, Pegatina, RecursoVisual, TresD, Visual
from .base import Contexto, Paso, semilla_de
from .imagenes import leer_revision
from .musica import elegir, listar_audio
from .subtitulos import cortes, leer_palabras

REMOTION = "remotion"
FRANJAS = {"arriba": 0.10, "medio": 0.40, "abajo": 0.80}  # top del titular (fraccion del alto)
ALTO_TITULAR = 0.15


def partir(desde: float, hasta: float, maximo: float) -> list[tuple[float, float]]:
    """Un plano fijo de mas de `maximo` s se parte en cortes iguales de la misma imagen."""
    n = max(1, math.ceil((hasta - desde) / maximo - 1e-9))
    paso = (hasta - desde) / n
    return [(desde + k * paso, desde + (k + 1) * paso) for k in range(n)]


def franja_libre(img: Path) -> str:
    """La franja con menos detalle (bordes) de la imagen: donde el titular tapa menos."""
    g = cv2.imread(str(img), cv2.IMREAD_GRAYSCALE)
    if g is None:
        return "arriba"
    bordes = cv2.Canny(cv2.resize(g, (270, 480)), 60, 160).astype(np.float32)
    h = bordes.shape[0]
    densidad = {
        k: bordes[int(y * h) : int((y + ALTO_TITULAR) * h)].mean() for k, y in FRANJAS.items()
    }
    return min(
        densidad, key=lambda k: densidad[k] * {"arriba": 1.0, "medio": 1.15, "abajo": 1.4}[k]
    )


def posicion_titular(ctx: Contexto) -> float:
    """La franja que dijo la revision si es de esta imagen 1; si no, la de menos detalle."""
    rev = leer_revision(ctx)
    if rev.titular and rev.titular_img == hash_artefacto(ctx.carpeta, "img_01.*"):
        return FRANJAS[rev.titular]
    imagen = next(iter(ficheros(ctx.carpeta, "img_01.*")), None)
    return FRANJAS[franja_libre(imagen)] if imagen else FRANJAS["arriba"]


def golpes(g: Guion, palabras: list[Palabra]) -> list[float]:
    """Instante de las 2 primeras palabras `clave` del guion."""
    claves = {token(c.split()[0]) for c in g.clave if c.split()}
    return [p.ini for p in palabras if token(p.w) in claves][:2]


def musica(ctx: Contexto, g: Guion) -> Path | None:
    """La tuya (`reel usar musica`) o una del catalogo con el animo del guion."""
    propia = ficheros(ctx.carpeta, "musica.*")
    if propia:
        return propia[0]
    if not ctx.cfg.montaje.musica:
        return None
    return elegir(g.musica, semilla_de(ctx) ^ 0x6D75)


def _fotogramas_medios(ctx: Contexto, recurso: RecursoVisual, n: int) -> int | None:
    if recurso.tipo != "video":
        return None
    largo = max(1, math.floor(duracion(recurso.resolver(ctx.carpeta)) * ctx.cfg.montaje.fps))
    return largo if largo < n else None


def _plano_visual(
    ctx: Contexto, visual: Visual, escena: int, desde: float, hasta: float
) -> dict[str, Any]:
    img, clip = "", None
    fps = ctx.cfg.montaje.fps
    n = max(1, round(hasta * fps) - round(desde * fps))
    if visual.medio:
        visual.medio.resolver(ctx.carpeta)
        if visual.medio.tipo == "video":
            clip = visual.medio.archivo
        else:
            img = visual.medio.archivo
    elif visual.requiere_imagen:
        img = ficheros(ctx.carpeta, f"img_{escena:02d}.*")[0].name
        generado = ctx.ruta(f"anim_{escena:02d}.mp4")
        if visual.requiere_video and ctx.cfg.animacion.activa and generado.exists():
            clip = generado.name
    if visual.inserto:
        visual.inserto.resolver(ctx.carpeta)
    return {
        "img": img,
        "video": clip,
        "desde": desde,
        "hasta": hasta,
        "cerca": False,
        "escena": escena,
        "visual": visual.model_dump(mode="json", exclude_none=True, exclude={"medio"}),
        "bucleVideo": _fotogramas_medios(ctx, visual.medio, n) if visual.medio else None,
        "bucleInserto": _fotogramas_medios(ctx, visual.inserto, n) if visual.inserto else None,
    }


def construir_props(ctx: Contexto) -> dict[str, Any]:
    """Props de la composicion Reel. Las rutas son relativas a la carpeta del video."""
    c, g, pals = ctx.cfg.montaje, ctx.guion(), leer_palabras(ctx)
    tramos = cortes([f.texto for f in g.frases], pals, c.cola_s)
    planos: list[dict[str, Any]] = []
    for i, (d, h) in enumerate(tramos, 1):
        visual = g.frases[i - 1].visual
        if visual:
            planos.append(_plano_visual(ctx, visual, i, d, h))
            continue
        img = ficheros(ctx.carpeta, f"img_{i:02d}.*")[0].name
        clip = ctx.ruta(f"anim_{i:02d}.mp4")
        if clip.exists():
            planos.append({"img": img, "video": clip.name, "desde": d, "hasta": h, "cerca": False})
        else:  # cortes de la misma imagen: abierto, cerrado, abierto...
            planos += [{"img": img, "video": None, "desde": a, "hasta": b, "cerca": k % 2 == 1}
                       for k, (a, b) in enumerate(partir(d, h, c.plano_max_s))]  # fmt: skip
    media = ctx.ruta("media")
    media.mkdir(exist_ok=True)
    fuente = raiz() / "assets" / "fuentes" / "Montserrat-ExtraBold.otf"
    shutil.copy(fuente, media / "fuente.otf")
    pop = listar_audio(raiz() / "assets" / "sfx", "pop_") if c.sfx else []
    if pop:
        shutil.copy(pop[0], media / "pop.mp3")
    whoosh_src = raiz() / "assets" / "sfx" / "whoosh_1.mp3"
    whoosh = whoosh_src if c.sfx and whoosh_src.exists() else None
    if whoosh:
        shutil.copy(whoosh, media / "whoosh.mp3")
    cancion = musica(ctx, g)
    if cancion and cancion.parent != ctx.carpeta:
        shutil.copy(cancion, media / f"musica{cancion.suffix}")
    s = ctx.cfg.subtitulos
    return {
        "fps": c.fps,
        "duracion": math.ceil(tramos[-1][1] * c.fps),
        "voz": "voz.mp3",
        "musica": (
            cancion.name if cancion.parent == ctx.carpeta else f"media/musica{cancion.suffix}"
        )
        if cancion
        else None,
        "volMusica": c.vol_musica,
        "titular": g.titular if c.titular and not g.frases[0].visual else "",
        "titularY": posicion_titular(ctx),
        "planos": planos,
        "frases": [len(f.texto.split()) for f in g.frases]
        if len(pals) == len(g.texto.split())
        else [len(pals)],
        "palabras": [
            {
                "text": p.w,
                "startMs": round(p.ini * 1000),
                "endMs": round(p.fin * 1000),
                "timestampMs": None,
                "confidence": None,
            }
            for p in pals
        ],  # fmt: skip
        "golpes": golpes(g, pals) if pop else [],
        "pop": "media/pop.mp3" if pop else None,
        "volSfx": c.vol_sfx,
        "cambios": [d for d, _ in tramos[1:]] if whoosh else [],
        "whoosh": "media/whoosh.mp3" if whoosh else None,
        "volWhoosh": c.vol_whoosh,
        "subtitulos": {
            "tamano": s.tamano,
            "color": f"#{s.color_activo}",
            "mayusculas": s.mayusculas,
            "combinarMs": s.combinar_ms,
        },  # fmt: skip
    }


def _render_remotion(
    ctx: Contexto, props: dict[str, Any], destino: Path, composicion: str, *, webgl: bool = False
) -> None:
    dir_remotion = raiz() / REMOTION
    if not (dir_remotion / "node_modules").is_dir():
        raise ConfigError(f"Falta Remotion: ejecuta `npm ci --prefix {dir_remotion}` (Node 20+)")
    ruta_props = ctx.ruta(".props.json" if composicion == "Reel" else ".props.escena.json")
    escribir_atomico(ruta_props, json.dumps(props, ensure_ascii=False))
    c = ctx.cfg.montaje
    cmd = ["npx", "remotion", "render", "src/index.ts", composicion, str(destino),
           f"--props={ruta_props}", f"--public-dir={ctx.carpeta}", f"--crf={c.crf}",
           f"--width={c.ancho}", f"--height={c.alto}", "--log=error"]  # fmt: skip
    if webgl:
        cmd.extend(["--gl=swangle", "--concurrency=4"])
    r = subprocess.run(
        cmd, cwd=dir_remotion, capture_output=True, text=True, stdin=subprocess.DEVNULL
    )
    if r.returncode:
        raise ProviderError(f"Remotion fallo:\n{(r.stderr or r.stdout).strip()[-1500:]}")


def renderizar(ctx: Contexto, props: dict[str, Any], destino: Path) -> None:
    _render_remotion(ctx, props, destino, "Reel")


def renderizar_escena(ctx: Contexto, props: dict[str, Any], destino: Path, *, webgl: bool) -> Coste:
    _render_remotion(ctx, props, destino, "EscenaVisual", webgl=webgl)
    return Coste()


def _firma_visual(visual: Visual) -> dict[str, Any]:
    src = raiz() / REMOTION / "src"
    tipos = {c.grafico.tipo for c in visual.capas}
    codigo = {COMPONENTES[t][1] for t in tipos} | {"Grafica.tsx", "timing.ts"}
    if any(isinstance(c.grafico, TresD) for c in visual.capas):
        codigo.update(("tres/Escenario.tsx", "tres/Grafico3D.tsx"))
    return {
        "componentes": {t: COMPONENTES[t][0] for t in sorted(tipos)},
        "fuentes": {p: hash_artefacto(src / "visual", p) for p in sorted(codigo)},
        "composicion": hash_artefacto(src, "Reel.tsx"),
        "dependencias": hash_artefacto(src.parent, "package-lock.json"),
    }


def emojis_del_guion(guion: Guion) -> set[str]:
    return {
        e
        for f in guion.frases
        if f.visual
        for c in f.visual.capas
        if isinstance(c.grafico, Emoji | Pegatina) and (e := c.grafico.emoji)
    }


def materializar_planos(ctx: Contexto, props: dict[str, Any]) -> None:
    """Prepara clips sin subtítulos. El montaje final los combina con voz, música y efectos."""
    carpeta = ctx.ruta("escenas")
    fps = ctx.cfg.montaje.fps
    guion = ctx.guion()
    preparar_emoji(ctx.carpeta, emojis_del_guion(guion))
    for plano in props["planos"]:
        i: int | None = plano.get("escena")
        if i is None or (visual := guion.frases[i - 1].visual) is None:
            continue
        clave = f"{i:02d}"
        relativo = f"escenas/escena_{clave}.mp4"
        clip = ctx.ruta(relativo)
        n = max(1, round(plano["hasta"] * fps) - round(plano["desde"] * fps))
        # La posición de la frase en el reel no afecta al clip. Solo importa su duración.
        plano_local = {**plano, "desde": 0, "hasta": n / fps, "escena": None}
        entrada = {"plano": plano_local, "duracion": n, "fps": fps}
        firma = _firma_visual(visual)
        medios = [plano["img"], plano["video"], visual.inserto.archivo if visual.inserto else None]
        huella = sha_json(
            [
                entrada,
                firma,
                [sha_archivo(ctx.ruta(r)) for r in medios if r],
                [ctx.cfg.montaje.ancho, ctx.cfg.montaje.alto, ctx.cfg.montaje.crf],
            ]
        )
        if ctx.meta.visuales.get(clave) == huella and clip.is_file() and clip.stat().st_size:
            ctx.registrar(Evento(
                tipo="reuso", etapa="montaje", escena=i, estado="cache", proveedor="remotion",
                estrategia=visual.estrategia, componentes=firma["componentes"],
            ))  # fmt: skip
        else:
            carpeta.mkdir(exist_ok=True)
            with NamedTemporaryFile(suffix=".mp4", dir=carpeta, delete=False) as t:
                temporal = Path(t.name)
            try:
                webgl = any(isinstance(c.grafico, TresD) for c in visual.capas)
                ctx.llamada(
                    "montaje", "remotion",
                    partial(renderizar_escena, ctx, entrada, temporal, webgl=webgl),
                    escena=i, estrategia=visual.estrategia, componentes=firma["componentes"],
                )  # fmt: skip
                temporal.replace(clip)
            finally:
                temporal.unlink(missing_ok=True)
            ctx.meta.visuales[clave] = huella
            ctx.guardar_meta()
        plano.update(img="", video=relativo, visual=None, bucleVideo=None, compuesto=True)


def generar_hoja(video: Path, destino: Path, seg: float) -> None:
    """Genera la hoja de contactos del reel: 1 fps, 8 columnas y 240 px de ancho por celda."""
    filas = max(1, math.ceil(seg / 8))
    correr(
        ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
         "-vf", f"fps=1,scale=240:-1,tile=8x{filas}", "-frames:v", "1", str(destino)],
        video.parent,
    )  # fmt: skip


class PasoMontaje(Paso):
    nombre = "montaje"
    version = 10
    entradas = ("guion.json", "voz.mp3", "palabras.json", "img_*", "anim_*", "musica.*")
    salidas = ("reel.mp4",)

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        h: dict[str, Any] = {e: hash_artefacto(ctx.carpeta, e) for e in self.entradas}
        rev = leer_revision(ctx)
        h["titular"] = [rev.titular, rev.titular_img]
        h["remotion"] = hash_artefacto(raiz() / REMOTION / "src", "*.tsx")
        if any(f.visual for f in ctx.guion().frases):
            h["recursos_locales"] = {
                r.archivo: sha_archivo(r.resolver(ctx.carpeta))
                for f in ctx.guion().frases
                if f.visual
                for r in (f.visual.medio, f.visual.inserto)
                if r
            }
            h["graficos"] = [_firma_visual(f.visual) for f in ctx.guion().frases if f.visual]
        if ctx.cfg.montaje.sfx:
            sfx = raiz() / "assets" / "sfx"
            h["whoosh"] = hash_artefacto(sfx, "whoosh_1.mp3")
            h["pop"] = hash_artefacto(sfx, "pop_*.mp3")
        h["musica_catalogo"] = (
            None if ficheros(ctx.carpeta, "musica.*") else str(musica(ctx, ctx.guion()))
        )
        return h

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        return {
            "montaje": ctx.cfg.montaje.model_dump(),
            "subtitulos": ctx.cfg.subtitulos.model_dump(),
        }

    def escenas_reutilizadas(self, ctx: Contexto) -> Iterable[tuple[int, Literal["cache"]]]:
        return ((i, "cache") for i, frase in enumerate(ctx.guion().frases, 1) if frase.visual)

    def run(self, ctx: Contexto) -> Coste:
        props = construir_props(ctx)
        if any(plano.get("visual") for plano in props["planos"]):
            materializar_planos(ctx, props)
        crudo = ctx.ruta(".reel_crudo.mp4")
        ctx.log.info("montaje: %d planos, %.1f s, renderizando con Remotion", len(props["planos"]),
                     props["duracion"] / props["fps"])  # fmt: skip
        renderizar(ctx, props, crudo)
        lufs = ctx.cfg.montaje.lufs
        correr(["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", crudo.name,
                "-c:v", "copy", "-af", f"loudnorm=I={lufs}:TP=-1.0:LRA=11", "-c:a", "aac",
                "-b:a", "192k", ".reel.tmp.mp4"], ctx.carpeta)  # fmt: skip
        ctx.ruta(".reel.tmp.mp4").replace(ctx.ruta("reel.mp4"))
        crudo.unlink()
        seg = duracion(ctx.ruta("reel.mp4"))
        ctx.log.info("montaje: reel.mp4 (%.1f s)", seg)
        try:
            ctx.ruta("hoja.png").unlink(missing_ok=True)
            generar_hoja(ctx.ruta("reel.mp4"), ctx.ruta("hoja.png"), seg)
        except Exception as e:  # el reel ya esta hecho: un fallo aqui no debe abortar el paso
            ctx.log.warning("montaje: no se pudo generar hoja.png (%s)", e)
        return Coste()
