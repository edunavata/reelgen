"""Acciones de la CLI sobre un video: abrir, planificar, confirmar gasto, reensamblar y terminar."""

import logging
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.prompt import Confirm

from . import pipeline, videos
from .config import Config, cargar, cargar_secretos
from .costes import formatear
from .errores import ConfigError
from .ffmpeg import duracion
from .modelos import Meta, errores_de_guion
from .pasos.base import Contexto, leer_guion
from .pipeline import Plan

consola = Console()


def es_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def abrir_contexto(
    ref: str | None, cli: dict[str, Any] | None = None, verboso: bool = False
) -> Contexto:
    carpeta = videos.resolver(ref)
    res = cargar(cli=cli, carpeta_video=carpeta)
    return pipeline.contexto(
        carpeta, res.cfg, cargar_secretos(), interactivo=es_tty(), verboso=verboso
    )


def contexto_ligero(carpeta: Path) -> Contexto:
    """Contexto de solo lectura (sin tocar logs) para listar o calcular planes."""
    res = cargar(carpeta_video=carpeta)
    ruta = carpeta / "meta.json"
    meta = Meta.model_validate_json(ruta.read_text()) if ruta.exists() else Meta()
    return Contexto(
        cfg=res.cfg,
        secretos=cargar_secretos(),
        carpeta=carpeta,
        log=logging.getLogger("reelgen.lista"),
        meta=meta,
    )


def mostrar_plan(plan: Plan) -> None:
    consola.print("[bold]Se rehara:[/bold]")
    for p in plan.pendientes():
        consola.print(f"  {p.pieza}  [dim]({p.motivo})[/dim]")
    if plan.coste_usd > 0:
        consola.print(f"Coste estimado: {formatear(plan.coste_usd)}")


def confirmar_coste(plan: Plan, cfg: Config, *, si: bool, tty: bool) -> bool:
    """En TTY pide confirmacion si el coste supera el umbral; `--si` o sin TTY no preguntan."""
    if plan.coste_usd > cfg.cli.confirmar_si_coste_usd and tty and not si:
        return Confirm.ask(f"Esto gastara {formatear(plan.coste_usd)}. ¿Continuar?", default=False)
    return True


def reensamblar(ctx: Contexto, *, si: bool = False, hasta: str | None = None) -> str:
    """Rehace lo pendiente. Devuelve "hecho", "al dia" o "cancelado"."""
    pasos = pipeline.hasta_paso(pipeline.PASOS, hasta) if hasta else pipeline.PASOS
    plan = pipeline.calcular_plan(ctx, pasos)
    if not plan.pasos:
        consola.print("Todo al dia: no hay nada que rehacer.")
        return "al dia"
    mostrar_plan(plan)
    limite = ctx.cfg.cli.max_coste_sin_tty_usd
    if plan.coste_usd > limite and not si and not es_tty():
        raise ConfigError(
            f"El coste estimado ({formatear(plan.coste_usd)}) supera cli.max_coste_sin_tty_usd "
            f"({limite:.2f}) y no hay terminal para confirmar: usa --si si es lo que quieres"
        )
    if not confirmar_coste(plan, ctx.cfg, si=si, tty=es_tty()):
        consola.print(f"Cancelado. Retomalo cuando quieras con: reel reanudar {ctx.carpeta.name}")
        return "cancelado"
    pipeline.ejecutar(ctx, hasta=hasta)
    return "hecho"


def abrir_archivo(ruta: Path, *, estricto: bool) -> None:
    exe = shutil.which("xdg-open")
    if exe is None:
        if estricto:
            raise ConfigError("No encuentro xdg-open: abre el video a mano")
        return
    subprocess.Popen(
        [exe, str(ruta)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def terminar(ctx: Contexto, resultado: str, hasta: str | None = None) -> None:
    """Resumen final y, si procede, abre el video."""
    if resultado == "cancelado":
        return
    reel = ctx.ruta("reel.mp4")
    if hasta and (hasta != "montaje" or not reel.exists()):  # el reel que haya es de antes
        consola.print(f"\n[bold green]Listo hasta '{hasta}':[/bold green] {ctx.carpeta}")
        consola.print(f"coste {formatear(ctx.costes.total)}")
        return
    if not reel.exists():
        return
    n = len(ctx.guion().frases)
    consola.print(f"\n[bold green]Listo:[/bold green] {reel}")
    consola.print(f"{duracion(reel):.1f} s · {n} frases · coste {formatear(ctx.costes.total)}")
    if resultado == "hecho" and ctx.cfg.cli.abrir_al_terminar and es_tty():
        abrir_archivo(reel, estricto=False)


def mostrar_guion(ctx: Contexto) -> None:
    g = ctx.guion()
    consola.print(f"[bold]{g.titulo}[/bold] · titular {g.titular!r} · musica {g.musica or '-'}")
    consola.print(f"[bold]Personaje:[/bold] {g.personaje}" if g.personaje else "Sin personaje")
    for i, f in enumerate(g.frases, 1):
        extra = f" · [cyan]anima: {f.animacion}[/cyan]" if f.animacion else ""
        consola.print(f"{i:2d}. [dim]{f.lugar or '-'}[/dim] {f.texto}{extra}")


def revisar_guion(ctx: Contexto) -> None:
    """Muestra el guion y abre $EDITOR con guion.json. Si cambia, se valida y se fija (no se
    regenera al reanudar)."""
    ruta = ctx.ruta("guion.json")
    editor = shlex.split(os.environ.get("EDITOR") or "vi")
    if not editor or shutil.which(editor[0]) is None:
        raise ConfigError(f"No encuentro el editor {editor[0] if editor else ''!r}: define $EDITOR")
    mostrar_guion(ctx)
    antes = ruta.read_bytes()
    subprocess.run([*editor, str(ruta)], check=False)  # hereda stdin: usa la terminal
    if ruta.read_bytes() == antes:
        consola.print("Guion sin cambios: sigo.")
        return
    try:
        errores = errores_de_guion(leer_guion(ruta))
    except ConfigError as e:
        errores = [str(e)]
    if errores:
        raise ConfigError(f"guion.json no es valido tras editarlo: {'; '.join(errores)}\n"
                          f"Corrigelo y sigue con: reel fijar {ctx.carpeta.name} guion")  # fmt: skip
    if ctx.meta.origen.get("guion", "generado") == "generado":
        ctx.meta.origen["guion"] = "fijado"  # tus cambios no se pierden al reanudar
    ctx.guardar_meta()
    consola.print("Guion editado y fijado: sigo con el resto.")


def copiar_al_portapapeles(texto: str) -> bool:
    exe = shutil.which("wl-copy")
    if exe is None:
        return False
    subprocess.run([exe], input=texto, text=True, check=False)
    return True
