"""Paso 5: imagenes + voz + subtitulos -> reel.mp4 (ffmpeg). Portado de legacy/montaje.py."""

import json
from pathlib import Path
from typing import Any

from ..artefactos import ficheros, hash_artefacto
from ..config import MontajeCfg
from ..costes import Coste
from ..errores import ProviderError
from ..ffmpeg import correr, duracion
from ..modelos import Palabra, palabras
from .base import Contexto, Paso


def inicios_de_escena(textos: list[str], pals: list[Palabra]) -> list[float]:
    """Cada escena empieza cuando suena su primera palabra.

    Whisper puede partir o juntar palabras distinto que el guion, asi que se mapea por
    proporcion: palabra k del guion -> palabra k*Nw/Ns de la transcripcion.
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


def construir_comando(
    cfg: MontajeCfg,
    imagenes: list[str],
    inicios: list[float],
    total: float,
    salida: str,
    musica: bool = False,
) -> list[str]:
    """Comando ffmpeg (se ejecuta con cwd = carpeta del video)."""
    finales = inicios[1:] + [total]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    for img in imagenes:
        cmd += ["-i", img]
    cmd += ["-i", "voz.mp3"]
    if musica:  # en bucle hasta que acabe la voz
        cmd += ["-stream_loop", "-1", "-i", "musica.mp3"]

    w, h = cfg.ancho, cfg.alto
    filtros, etiquetas = [], []
    for i, (ini, fin) in enumerate(zip(inicios, finales, strict=True)):
        frames = max(1, round((fin - ini) * cfg.fps))
        # planos pares acercan, impares alejan: sensacion de movimiento continuo
        z = f"1+{cfg.zoom}*on/{frames}" if i % 2 == 0 else f"{1 + cfg.zoom}-{cfg.zoom}*on/{frames}"
        filtros.append(
            f"[{i}:v]scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={cfg.fps},"
            f"setsar=1[v{i}]"
        )
        etiquetas.append(f"[v{i}]")
    n = len(imagenes)
    filtros.append(
        f"{''.join(etiquetas)}concat=n={n}:v=1:a=0,subtitles=subs.ass,format=yuv420p[vout]"
    )
    loud = f"loudnorm=I={cfg.lufs}:TP=-1.5:LRA=11"
    if musica:
        filtros.append(f"[{n}:a]{loud}[voz]")
        filtros.append(f"[{n + 1}:a]volume={cfg.vol_musica}[mus]")
        filtros.append("[voz][mus]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        filtros.append(f"[{n}:a]{loud}[aout]")

    if cfg.codec == "h264_nvenc":
        video = ["-c:v", "h264_nvenc", "-preset", cfg.preset_nvenc, "-cq", str(cfg.crf)]
    else:
        video = ["-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf)]
    cmd += ["-filter_complex", ";".join(filtros), "-map", "[vout]", "-map", "[aout]", *video]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{total:.2f}"]
    return [*cmd, "-movflags", "+faststart", salida]


class PasoMontaje(Paso):
    nombre = "montaje"
    version = 2
    entradas = ("guion.json", "voz.mp3", "palabras.json", "subs.ass", "img_*", "musica.mp3")
    salidas = ("reel.mp4",)

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        h = {
            e: hash_artefacto(ctx.carpeta, e)
            for e in ("voz.mp3", "palabras.json", "subs.ass", "img_*", "musica.mp3")
        }
        return {**h, "textos": [e.texto for e in ctx.guion().escenas]}  # los prompts no afectan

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
                    f"Falta la imagen de la escena {i}: reintenta con --rehacer imagenes"
                )
            imagenes.append(f[0].name)
        total = duracion(ctx.ruta("voz.mp3")) + c.cola_s
        inicios = inicios_de_escena([e.texto for e in guion.escenas], pals)
        for i, (ini, fin) in enumerate(zip(inicios, [*inicios[1:], total], strict=True), start=1):
            ctx.log.info("escena %02d  %6.2fs -> %6.2fs  (%.1fs)", i, ini, fin, fin - ini)
        tmp = ".reel.tmp.mp4"
        correr(
            construir_comando(
                c, imagenes, inicios, total, tmp, musica=ctx.ruta("musica.mp3").exists()
            ),
            ctx.carpeta,
        )
        ctx.ruta(tmp).replace(ctx.ruta("reel.mp4"))
        return Coste()
