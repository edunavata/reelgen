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
from .modelos import Guion, Meta, Storyboard
from .pasos.base import Contexto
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
    n = len(Guion.model_validate_json(ctx.ruta("guion.json").read_text(encoding="utf-8")).escenas)
    consola.print(f"\n[bold green]Listo:[/bold green] {reel}")
    consola.print(f"{duracion(reel):.1f} s · {n} escenas · coste {formatear(ctx.costes.total)}")
    if resultado == "hecho" and ctx.cfg.cli.abrir_al_terminar and es_tty():
        abrir_archivo(reel, estricto=False)


def mostrar_storyboard(sb: Storyboard) -> None:
    p = sb.personaje
    consola.print(f"[bold]Personaje:[/bold] {p.nombre}: {p.descripcion}" if p else "Sin personaje")
    for e in sb.escenarios:
        consola.print(f"[bold]Escenario {e.id}:[/bold] {e.descripcion}")
    for i, x in enumerate(sb.escenas, 1):
        extra = " · parallax" if x.parallax else ""
        extra += "" if x.personaje or x.animacion else " · sin personaje"
        extra += "".join(f" · cartel {c.texto!r}" for c in x.carteles)
        extra += f" · animacion {x.animacion.plantilla}" if x.animacion else ""
        animo = f"[italic]{x.animo}[/italic] · " if x.animo else ""
        consola.print(
            f"{i:2d}. {animo}{x.plano} · {x.camara}{extra} · {x.que_pasa} [dim]({x.motivo})[/dim]"
        )


def revisar_guion(ctx: Contexto) -> None:
    """Muestra el storyboard y abre $EDITOR con guion.json (y storyboard.json si existe). Lo que
    cambie se valida y se fija (no se regenera); si solo cambia el storyboard, el guion se
    reescribe a partir de el."""
    rutas = [r for r in (ctx.ruta("guion.json"), ctx.ruta("storyboard.json")) if r.exists()]
    editor = shlex.split(os.environ.get("EDITOR") or "vi")
    if not editor or shutil.which(editor[0]) is None:
        raise ConfigError(f"No encuentro el editor {editor[0] if editor else ''!r}: define $EDITOR")
    if len(rutas) > 1:
        mostrar_storyboard(Storyboard.model_validate_json(rutas[1].read_text(encoding="utf-8")))
    antes = [r.read_bytes() for r in rutas]
    subprocess.run([*editor, *map(str, rutas)], check=False)  # hereda stdin: usa la terminal
    cambiadas = [r for r, a in zip(rutas, antes, strict=True) if r.read_bytes() != a]
    if not cambiadas:
        consola.print("Guion sin cambios: sigo.")
        return
    for ruta in cambiadas:
        pieza, modelo = (ruta.stem, Guion if ruta.stem == "guion" else Storyboard)
        try:
            modelo.model_validate_json(ruta.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ConfigError(
                f"{ruta.name} no es valido tras editarlo: {e}\n"
                f"Corrigelo y sigue con: reel fijar {ctx.carpeta.name} {pieza}"
            ) from e
        if ctx.meta.origen.get(pieza, "generado") == "generado":
            ctx.meta.origen[pieza] = "fijado"  # tus cambios no se pierden al reanudar
    ctx.guardar_meta()
    consola.print(
        f"{' y '.join(r.stem.capitalize() for r in cambiadas)} editado y fijado: sigo con el resto."
    )


def copiar_al_portapapeles(texto: str) -> bool:
    exe = shutil.which("wl-copy")
    if exe is None:
        return False
    subprocess.run([exe], input=texto, text=True, check=False)
    return True
