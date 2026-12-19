"""Paso 5: imagenes + voz + subtitulos -> reel.mp4 (ffmpeg).

Planos cortos con movimientos variados, golpe de zoom en las palabras de enfasis, musica con
ducking y efectos de sonido. `construir_receta` decide TODO (planos, movimientos, efectos) de forma
pura y determinista; `construir_comando` solo la traduce a ffmpeg.
"""

import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..artefactos import ficheros, hash_artefacto, sha
from ..config import MontajeCfg, raiz
from ..costes import Coste
from ..errores import ProviderError
from ..ffmpeg import correr, duracion
from ..modelos import Escena, Palabra, palabras
from .base import Contexto, Paso

MOVIMIENTOS = ("zoom_in", "zoom_out", "pan_izq", "pan_der", "pan_arriba")
EXT_AUDIO = (".mp3", ".wav", ".ogg", ".flac", ".m4a")
CATEGORIAS_SFX = ("whoosh", "pop", "transicion")


def inicios_de_escena(textos: list[str], pals: list[Palabra]) -> list[float]:
    """Cada escena empieza cuando suena su primera palabra.

    Si el texto no coincide palabra a palabra con la transcripcion, se mapea por proporcion:
    palabra k del guion -> palabra k*Nw/Ns de la transcripcion.
    """
    n_guion = sum(palabras(t) for t in textos)
    n_pal = len(pals)
    inicios, k = [], 0
    for t in textos:
        j = min(round(k * n_pal / n_guion), n_pal - 1)
        inicios.append(pals[j].ini)
        k += palabras(t)
    inicios[0] = 0.0
    return inicios


# --- receta: que se monta (puro y determinista) ---------------------------------------------


@dataclass
class Plano:
    imagen: str
    escena: int  # indice desde 0
    f0: int  # frame de inicio en el reel
    frames: int
    mov: str
    ax: float  # ancla horizontal (0-1) del encuadre
    ay: float


@dataclass
class Sfx:
    archivo: str
    t: float
    vol: float


@dataclass
class Receta:
    planos: list[Plano]
    total: float
    enfasis: list[float] = field(default_factory=list)  # instantes de las palabras de enfasis
    musica: str | None = None
    sfx: list[Sfx] = field(default_factory=list)


@dataclass
class Recursos:
    """Musica y efectos disponibles (assets/ o la musica del video)."""

    musica: Path | None = None
    sfx: dict[str, list[Path]] = field(default_factory=dict)


def listar_audio(carpeta: Path, prefijo: str = "") -> list[Path]:
    if not carpeta.is_dir():
        return []
    return sorted(
        p
        for p in carpeta.iterdir()
        if p.is_file() and p.suffix.lower() in EXT_AUDIO and p.name.lower().startswith(prefijo)
    )


def semilla_de(ctx: Contexto) -> int:
    """Semilla del video: la de config o, si no, derivada de la idea (reproducible)."""
    if ctx.cfg.montaje.semilla is not None:
        return ctx.cfg.montaje.semilla
    return int(sha(ctx.ruta("idea.txt").read_text(encoding="utf-8").strip())[:8], 16)


def recursos(ctx: Contexto, home: Path | None = None) -> Recursos:
    home = home or raiz()
    c, r = ctx.cfg.montaje, Recursos()
    propia = ctx.ruta("musica.mp3")
    if propia.exists():  # `reel usar musica`: la del usuario manda
        r.musica = propia
    elif c.musica:
        disponibles = listar_audio(home / "assets" / "musica")
        if disponibles:
            r.musica = random.Random(semilla_de(ctx) ^ 0x6D75).choice(disponibles)
    if c.sfx:
        for cat in CATEGORIAS_SFX:
            if archivos := listar_audio(home / "assets" / "sfx", cat + "_"):
                r.sfx[cat] = archivos
    return r


def dividir_en_planos(
    inicios: list[float], total: float, cfg: MontajeCfg
) -> list[tuple[int, int, int]]:
    """(escena, frame inicial, frames) de cada plano. Ninguno dura mas de `plano_max_s`.

    Los limites se redondean de forma acumulada: no hay deriva entre video, subtitulos y sonido.
    """
    fps = cfg.fps
    bordes = [round(t * fps) for t in inicios] + [round(total * fps)]
    out: list[tuple[int, int, int]] = []
    for i in range(len(inicios)):
        f0, f1 = bordes[i], bordes[i + 1]
        dur = max(1, f1 - f0)
        n = min(dur, max(1, math.ceil(dur / fps / cfg.plano_max_s - 1e-9)))
        cortes = [f0 + round(dur * k / n) for k in range(n + 1)]
        out += [(i, cortes[k], max(1, cortes[k + 1] - cortes[k])) for k in range(n)]
    return out


def elegir_movimientos(n: int, rng: random.Random) -> list[tuple[str, float, float]]:
    """Movimiento y encuadre de cada plano; nunca el mismo movimiento dos veces seguidas."""
    out: list[tuple[str, float, float]] = []
    anterior = ""
    for _ in range(n):
        mov = rng.choice([m for m in MOVIMIENTOS if m != anterior])
        out.append((mov, rng.choice((0.3, 0.5, 0.7)), rng.choice((0.35, 0.5, 0.65))))
        anterior = mov
    return out


def construir_receta(
    cfg: MontajeCfg,
    escenas: list[Escena],
    reenganche: int,
    pals: list[Palabra],
    imagenes: list[str],
    total: float,
    seed: int,
    res: Recursos,
) -> Receta:
    inicios = inicios_de_escena([e.texto for e in escenas], pals)
    trozos = dividir_en_planos(inicios, total, cfg)
    rng = random.Random(seed)
    movs = elegir_movimientos(len(trozos), rng)
    planos = [
        Plano(imagenes[e], e, f0, fr, *m) for (e, f0, fr), m in zip(trozos, movs, strict=True)
    ]
    enfasis = [p.ini for p in pals if p.enfasis and p.ini < total] if cfg.punch else []
    receta = Receta(planos, total, enfasis, str(res.musica) if res.musica else None)
    if cfg.sfx:
        receta.sfx = _efectos(cfg, planos, enfasis, reenganche, res, rng)
    return receta


def _efectos(
    cfg: MontajeCfg,
    planos: list[Plano],
    enfasis: list[float],
    reenganche: int,
    res: Recursos,
    rng: random.Random,
) -> list[Sfx]:
    """whoosh en cada corte (salvo el del re-enganche, que lleva `transicion_*` si existe) y pop
    en cada palabra de enfasis."""
    out: list[Sfx] = []
    cortes = [(i, p) for i, p in enumerate(planos) if i > 0]
    corte_reenganche = next(
        (i for i, p in cortes if reenganche and p.escena == reenganche - 1), None
    )
    for i, p in cortes:
        t = p.f0 / cfg.fps
        if i == corte_reenganche and res.sfx.get("transicion"):
            out.append(Sfx(str(rng.choice(res.sfx["transicion"])), t, cfg.vol_transicion))
        elif res.sfx.get("whoosh"):
            out.append(Sfx(str(rng.choice(res.sfx["whoosh"])), t, cfg.vol_whoosh))
    if res.sfx.get("pop"):
        out += [Sfx(str(rng.choice(res.sfx["pop"])), t, cfg.vol_pop) for t in enfasis]
    return out


# --- ffmpeg ------------------------------------------------------------------------------------


def _zoompan(p: Plano, cfg: MontajeCfg) -> str:
    """Expresiones z/x/y de zoompan para el movimiento del plano."""
    f, z = p.frames, cfg.zoom
    pan_z = 1 + 1.5 * z
    avance = f"(on/{f})"
    cx, cy = f"(iw-iw/zoom)*{p.ax}", f"(ih-ih/zoom)*{p.ay}"
    if p.mov == "zoom_in":
        zz, x, y = f"1+{z}*on/{f}", cx, cy
    elif p.mov == "zoom_out":
        zz, x, y = f"1+{z}-{z}*on/{f}", cx, cy
    elif p.mov == "pan_izq":  # la camara se desplaza hacia la izquierda
        zz, x, y = f"{pan_z}", f"(iw-iw/zoom)*(1-{avance})", cy
    elif p.mov == "pan_der":
        zz, x, y = f"{pan_z}", f"(iw-iw/zoom)*{avance}", cy
    else:  # pan_arriba
        zz, x, y = f"{pan_z}", cx, f"(ih-ih/zoom)*(1-{avance})"
    return f"z='{zz}':x='{x}':y='{y}'"


def _pulso(enfasis: list[float], cfg: MontajeCfg) -> str:
    """Suma de pulsos triangulares (0->1->0 en `punch_s`) en cada instante de enfasis."""
    d = cfg.punch_s
    return "+".join(
        f"between(t,{a:.3f},{a + d:.3f})*(1-abs(t-{a + d / 2:.4f})/{d / 2:.4f})" for a in enfasis
    )


def construir_comando(cfg: MontajeCfg, receta: Receta, salida: str) -> list[str]:
    """Comando ffmpeg (se ejecuta con cwd = carpeta del video)."""
    w, h, fps = cfg.ancho, cfg.alto, cfg.fps
    ps = receta.planos
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    for p in ps:
        cmd += ["-i", p.imagen]  # una entrada por plano, aunque repita imagen
    n = len(ps)
    cmd += ["-i", "voz.mp3"]
    idx = n + 1
    i_mus = None
    if receta.musica:
        cmd += ["-stream_loop", "-1", "-i", receta.musica]
        i_mus, idx = idx, idx + 1
    por_archivo: dict[str, list[Sfx]] = {}
    for s in receta.sfx:
        por_archivo.setdefault(s.archivo, []).append(s)
    i_sfx: dict[str, int] = {}
    for archivo in por_archivo:
        cmd += ["-i", archivo]
        i_sfx[archivo], idx = idx, idx + 1

    # --- video ---
    filtros = []
    for k, p in enumerate(ps):
        filtros.append(
            f"[{k}:v]scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
            f"zoompan={_zoompan(p, cfg)}:d={p.frames}:s={w}x{h}:fps={fps},setsar=1[v{k}]"
        )
    cadena = f"{''.join(f'[v{k}]' for k in range(n))}concat=n={n}:v=1:a=0"
    if receta.enfasis:  # golpe de zoom: escala por fotograma y recorta al centro
        pulso = _pulso(receta.enfasis, cfg)
        ancho = f"trunc({w}*(1+{cfg.punch_zoom}*({pulso}))/2)*2"
        alto = f"trunc({h}*(1+{cfg.punch_zoom}*({pulso}))/2)*2"
        cadena += f",scale=w='{ancho}':h='{alto}':eval=frame,crop={w}:{h}"
    filtros.append(f"{cadena},subtitles=subs.ass,format=yuv420p[vout]")

    # --- audio: voz, musica con ducking y efectos ---
    mezcla = ["[voz]"]
    loud = f"[{n}:a]loudnorm=I={cfg.lufs}:TP=-1.5:LRA=11"
    if i_mus is not None:
        total = receta.total
        base = f"[{i_mus}:a]volume={cfg.vol_musica},afade=t=in:st=0:d={cfg.musica_fade_in_s}"
        base += f",afade=t=out:st={max(0.0, total - cfg.musica_fade_out_s):.2f}:d={cfg.musica_fade_out_s}"
        if cfg.ducking:
            filtros.append(f"{loud},asplit=2[voz][vozsc]")
            filtros.append(f"{base}[mus]")
            filtros.append(
                f"[mus][vozsc]sidechaincompress=threshold=0.04:ratio={cfg.ducking_ratio}"
                ":attack=20:release=400:makeup=1[musd]"
            )
            mezcla.append("[musd]")
        else:
            filtros.append(f"{loud}[voz]")
            filtros.append(f"{base}[musd]")
            mezcla.append("[musd]")
    else:
        filtros.append(f"{loud}[voz]")
    k = 0
    for archivo, eventos in por_archivo.items():
        entrada = f"[{i_sfx[archivo]}:a]"
        etiquetas = [f"[x{k + j}]" for j in range(len(eventos))]
        if len(eventos) > 1:
            filtros.append(f"{entrada}asplit={len(eventos)}{''.join(etiquetas)}")
        for j, ev in enumerate(eventos):
            ms = round(ev.t * 1000)
            origen = etiquetas[j] if len(eventos) > 1 else entrada
            filtros.append(f"{origen}adelay={ms}:all=1,volume={ev.vol}[s{k + j}]")
            mezcla.append(f"[s{k + j}]")
        k += len(eventos)
    if len(mezcla) > 1:
        filtros.append(
            f"{''.join(mezcla)}amix=inputs={len(mezcla)}:duration=longest:normalize=0,alimiter=limit=0.95[aout]"
        )
    else:
        filtros[-1] = filtros[-1].replace("[voz]", "[aout]")

    if cfg.codec == "h264_nvenc":
        video = ["-c:v", "h264_nvenc", "-preset", cfg.preset_nvenc, "-cq", str(cfg.crf)]
    else:
        video = ["-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf)]
    cmd += ["-filter_complex", ";".join(filtros), "-map", "[vout]", "-map", "[aout]", *video]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{receta.total:.2f}"]
    return [*cmd, "-movflags", "+faststart", salida]


class PasoMontaje(Paso):
    nombre = "montaje"
    version = 3
    entradas = ("guion.json", "voz.mp3", "palabras.json", "subs.ass", "img_*", "musica.mp3")
    salidas = ("reel.mp4",)

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        h = {e: hash_artefacto(ctx.carpeta, e) for e in self.entradas[1:]}
        g = ctx.guion()
        res = recursos(ctx)

        def hashes(ps: list[Path]) -> list[str]:
            return [sha(p.read_bytes()) for p in ps]

        return {
            **h,
            "textos": [e.texto for e in g.escenas],  # los prompts no afectan
            "reenganche": g.reenganche,
            "semilla": semilla_de(ctx),
            "musica_elegida": hashes([res.musica]) if res.musica else [],
            "sfx": {cat: hashes(ps) for cat, ps in sorted(res.sfx.items())},
        }

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        return ctx.cfg.montaje.model_dump()

    def run(self, ctx: Contexto) -> Coste:
        c = ctx.cfg.montaje
        guion = ctx.guion()
        pals = [
            Palabra(**p) for p in json.loads(ctx.ruta("palabras.json").read_text(encoding="utf-8"))
        ]
        imagenes: list[str] = []
        for i in range(1, len(guion.escenas) + 1):
            f: list[Path] = ficheros(ctx.carpeta, f"img_{i:02d}.*")
            if not f:
                raise ProviderError(
                    f"Falta la imagen de la escena {i}: reintenta con reel rehacer imagen:{i}"
                )
            imagenes.append(f[0].name)
        total = duracion(ctx.ruta("voz.mp3")) + c.cola_s
        res = recursos(ctx)
        receta = construir_receta(
            c, guion.escenas, guion.reenganche, pals, imagenes, total, semilla_de(ctx), res
        )
        ctx.log.info(
            "montaje: %d planos, %d golpes de zoom, %d efectos, musica: %s",
            len(receta.planos),
            len(receta.enfasis),
            len(receta.sfx),
            Path(receta.musica).name if receta.musica else "no",
        )
        tmp = ".reel.tmp.mp4"
        correr(construir_comando(c, receta, tmp), ctx.carpeta)
        ctx.ruta(tmp).replace(ctx.ruta("reel.mp4"))
        return Coste()
