"""CLI `reel`. Sin subcomando, `reel "idea"` genera un reel."""

import json
import sys
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table
from typer.core import TyperGroup

from . import pipeline
from .config import cargar, cargar_secretos
from .costes import formatear
from .errores import ReelgenError
from .ffmpeg import duracion
from .modelos import Guion

CAPAS_PROVEEDOR = ("guion", "voz", "subtitulos", "imagenes")


class GrupoPorDefecto(TyperGroup):
    """`reel "idea"` equivale a `reel generar "idea"`; `reel config` sigue siendo un subcomando."""

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        if args and args[0] not in self.commands and args[0] not in ("--help",):
            args = ["generar", *args]
        return super().parse_args(ctx, args)


app = typer.Typer(cls=GrupoPorDefecto, add_completion=False, no_args_is_help=True)
consola = Console()


def _overrides(formato: str | None, llm: str | None, dry_run: bool) -> dict[str, Any]:
    o: dict[str, Any] = {}
    if formato:
        o["formato"] = formato
    if dry_run:
        for seccion in CAPAS_PROVEEDOR:
            o[seccion] = {"proveedor": "fake"}
    if llm:
        o.setdefault("guion", {})["proveedor"] = llm
    return o


Formato = Annotated[
    str | None, typer.Option("--formato", help="Preset de formatos/ (curiosidad, top5...)")
]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Proveedores falsos: sin APIs ni GPU")]


@app.command()
def generar(
    idea: Annotated[str, typer.Argument(help="La idea del reel")],
    formato: Formato = None,
    llm: Annotated[str | None, typer.Option(help="Backend del guion: claude u openrouter")] = None,
    dry_run: DryRun = False,
    hasta: Annotated[
        str | None,
        typer.Option(help="Parar tras este paso: guion, voz, subtitulos, imagenes, montaje"),
    ] = None,
    verboso: Annotated[bool, typer.Option("--verboso", "-v")] = False,
) -> None:
    """Genera un reel a partir de una idea."""
    try:
        cli = _overrides(formato, llm, dry_run)
        carpeta = pipeline.nueva_carpeta(idea, cli)
        res = cargar(cli=cli, carpeta_video=carpeta)
        ctx = pipeline.contexto(
            carpeta, res.cfg, cargar_secretos(), interactivo=sys.stdin.isatty(), verboso=verboso
        )
        pipeline.ejecutar(ctx, hasta=hasta)
    except ReelgenError as e:
        consola.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from e
    if hasta and not (carpeta / "reel.mp4").exists():
        consola.print(f"\n[bold green]Listo hasta '{hasta}':[/bold green] {carpeta}")
        consola.print(f"coste {formatear(ctx.costes.total)}")
        return
    guion = Guion.model_validate_json((carpeta / "guion.json").read_text(encoding="utf-8"))
    consola.print(f"\n[bold green]Listo:[/bold green] {carpeta / 'reel.mp4'}")
    consola.print(
        f"{duracion(carpeta / 'reel.mp4'):.1f} s · {len(guion.escenas)} escenas · "
        f"coste {formatear(ctx.costes.total)}"
    )


@app.command()
def config(
    formato: Formato = None,
    dry_run: DryRun = False,
    video: Annotated[
        Path | None, typer.Option(help="Carpeta de un video: incluye su config.toml")
    ] = None,
) -> None:
    """Muestra la config final y la capa de la que sale cada valor."""
    try:
        res = cargar(cli=_overrides(formato, None, dry_run), carpeta_video=video)
    except ReelgenError as e:
        consola.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from e
    t = Table("clave", "valor", "origen")
    plano = _plano(json.loads(res.cfg.model_dump_json()))
    for k, v in plano.items():
        t.add_row(k, str(v), res.origen.get(k, "defecto"))
    consola.print(t)
    s = cargar_secretos()
    for nombre in ("openrouter_api_key", "elevenlabs_api_key", "elevenlabs_voice_id"):
        consola.print(f"{nombre.upper()}: {'definida' if getattr(s, nombre) else 'FALTA'}")


def _plano(d: dict[str, Any], pref: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        out.update(_plano(v, f"{pref}{k}.") if isinstance(v, dict) else {f"{pref}{k}": v})
    return out
