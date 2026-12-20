"""CLI `reel`. Sin subcomando, `reel "idea"` genera un reel."""

import functools
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, ParamSpec, TypeVar

import typer
from rich.console import Console
from rich.prompt import Confirm
from rich.table import Table
from typer.core import TyperGroup

from . import acciones, piezas, pipeline, videos
from .config import cargar, cargar_secretos
from .costes import EVENTOS, Resumen, formatear, leer_eventos
from .direccion import copiar_recursos
from .errores import ConfigError, ReelgenError
from .ffmpeg import duracion
from .modelos import Guion, Meta
from .pasos.montaje import musica

CAPAS_PROVEEDOR = ("guion", "voz", "subtitulos", "imagenes", "animacion")


class GrupoPorDefecto(TyperGroup):
    """`reel "idea"` equivale a `reel generar "idea"`; `reel estado` etc. siguen siendo subcomandos.

    Una sola palabra que no es un subcomando (`reel help`, `reel estdo`) muestra la ayuda en vez
    de crear un video: una idea de una palabra va con `reel generar palabra`.
    """

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        primero = args[0] if args else ""
        if primero == "help":
            if len(args) > 1 and args[1] in self.commands:  # reel help estado
                args = [args[1], "--help"]
            else:
                typer.echo(ctx.get_help())
                ctx.exit(0)
        elif primero and primero not in self.commands and not primero.startswith("-"):
            if len(primero.split()) == 1:
                typer.echo(ctx.get_help())
                err.print(
                    f"[red]Error: '{primero}' no es un subcomando. Para una idea de una sola "
                    f'palabra: reel generar "{primero}"[/red]',
                    highlight=False,
                )
                ctx.exit(2)
            args = ["generar", *args]
        elif primero.startswith("-") and primero != "--help":  # reel --dry-run "idea"
            args = ["generar", *args]
        return super().parse_args(ctx, args)


app = typer.Typer(cls=GrupoPorDefecto, add_completion=False, no_args_is_help=True)
consola = Console()
err = Console(stderr=True)

P = ParamSpec("P")
R = TypeVar("R")


def comando(fn: Callable[P, R]) -> Callable[P, R]:
    """Errores propios: una linea en rojo y salida 1. Traceback solo con --debug."""

    @functools.wraps(fn)
    def envoltura(*a: P.args, **k: P.kwargs) -> R:
        try:
            return fn(*a, **k)
        except ReelgenError as e:
            if k.get("debug"):
                raise
            linea = " ".join(str(e).split())
            err.print(
                f"[red]Error: {linea[:400]}{'…' if len(linea) > 400 else ''}[/red]", highlight=False
            )
            raise typer.Exit(1) from e

    return envoltura


Formato = Annotated[
    str | None, typer.Option("--formato", help="Preset de formatos/ (curiosidad, top5, humor...)")
]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Proveedores falsos: sin APIs ni GPU")]
Si = Annotated[bool, typer.Option("--si", help="No pedir confirmacion de coste")]
Debug = Annotated[bool, typer.Option("--debug", help="Mostrar el traceback de los errores")]
Video = Annotated[
    str | None, typer.Argument(help="Ruta o fragmento del slug; por defecto, el ultimo")
]


def _overrides(
    formato: str | None, llm: str | None, dry_run: bool, visual: str | None = None
) -> dict[str, Any]:
    o: dict[str, Any] = {}
    if formato:
        o["formato"] = formato
    if dry_run:
        for seccion in CAPAS_PROVEEDOR:
            o[seccion] = {"proveedor": "fake"}
    elif llm:
        o.setdefault("guion", {})["proveedor"] = llm
    if visual:
        o.setdefault("guion", {})["visual"] = visual
    return o


def _video_y(args: list[str] | None, *, n: int, que: str) -> tuple[str | None, list[str]]:
    """Separa `[video] resto...` donde `resto` tiene `n` elementos."""
    a = args or []
    if len(a) == n:
        return None, a
    if len(a) == n + 1:
        return a[0], a[1:]
    raise ConfigError(f"Uso: reel {que}")


# --- crear ---------------------------------------------------------------------------------


@app.command()
@comando
def generar(
    idea: Annotated[str, typer.Argument(help="La idea del reel")],
    formato: Formato = None,
    llm: Annotated[
        str | None, typer.Option(help="Guion y revisión de imágenes con claude, codex u openrouter")
    ] = None,
    dry_run: DryRun = False,
    visual: Annotated[
        Literal["clasico", "local", "mixto"] | None,
        typer.Option(help="Dirección visual: clásica, procedural local o con presupuesto mixto"),
    ] = None,
    recursos: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            file_okay=False,
            readable=True,
            help="Carpeta de imágenes y vídeos locales para el guion",
        ),
    ] = None,
    hasta: Annotated[
        str | None,
        typer.Option(
            help="Parar tras este paso: guion, personaje, voz, subtitulos, imagenes, animacion, montaje"
        ),
    ] = None,
    revisar: Annotated[
        bool, typer.Option("--revisar", help="Para tras el guion, abre $EDITOR y sigue al cerrar")
    ] = False,
    si: Si = False,
    verboso: Annotated[bool, typer.Option("--verboso", "-v")] = False,
    debug: Debug = False,
) -> None:
    """Crea un video a partir de una idea."""
    cli = _overrides(formato, llm, dry_run, visual)
    if hasta:
        pipeline.hasta_paso(pipeline.PASOS, hasta)  # valida el nombre antes de crear carpeta
    if revisar and not acciones.es_tty():
        raise ConfigError("--revisar necesita una terminal para abrir el editor")
    carpeta = pipeline.nueva_carpeta(idea, cli)
    if recursos is not None:
        copiar_recursos(recursos, carpeta)
    res = cargar(cli=cli, carpeta_video=carpeta)
    ctx = pipeline.contexto(
        carpeta, res.cfg, cargar_secretos(), interactivo=acciones.es_tty(), verboso=verboso
    )
    if revisar:
        if acciones.reensamblar(ctx, si=si, hasta="guion") == "cancelado":
            return
        acciones.revisar_guion(ctx)
    acciones.terminar(ctx, acciones.reensamblar(ctx, si=si, hasta=hasta), hasta)


# --- ver -----------------------------------------------------------------------------------


@app.command()
@comando
def estado(video: Video = None, debug: Debug = False) -> None:
    """Piezas del video: origen, si estan al dia o se rehacen, y coste de lo pendiente."""
    ctx = acciones.abrir_contexto(video)
    plan = pipeline.calcular_plan(ctx)
    t = Table("pieza", "origen", "estado", title=ctx.carpeta.name)

    def fila(pieza: str, origen: str, pendiente: bool, motivo: str) -> None:
        t.add_row(
            pieza,
            origen,
            f"[yellow]se rehara[/yellow] ({motivo})" if pendiente else "[green]al dia[/green]",
        )

    # primero las piezas (lo que puedes cambiar), al final lo derivado
    for p in (x for x in plan.piezas if x.origen != "derivado"):
        fila(p.pieza, p.origen, p.pendiente, p.motivo)
    cancion = musica(ctx, ctx.guion()) if ctx.ruta("guion.json").exists() else None
    if ctx.ruta("musica.mp3").exists():
        t.add_row("musica", "manual", "[green]al dia[/green]")
    elif cancion:
        t.add_row("musica", "catalogo", f"[green]al dia[/green] ({cancion.name})")
    else:
        t.add_row("musica", "[dim]—[/dim]", "[dim]sin musica[/dim]")
    for p in (x for x in plan.piezas if x.origen == "derivado"):
        fila(p.pieza, p.origen, p.pendiente, p.motivo)
    consola.print(t)
    consola.print(f"Coste estimado de lo pendiente: {formatear(plan.coste_usd)}")


@app.command()
@comando
def costes(video: Video = None, debug: Debug = False) -> None:
    """Consulta el consumo registrado por vídeo, etapa y escena."""
    carpeta = videos.resolver(video)
    eventos = list(leer_eventos(carpeta / EVENTOS))
    consola.print(carpeta.name, markup=False)
    if not eventos:
        ruta = carpeta / "meta.json"
        if not ruta.exists():
            consola.print("Aún no hay costes registrados.")
            return
        meta = Meta.leer(carpeta)
        consola.print(
            f"Saldo histórico sin desglose real/estimado: {formatear(meta.coste_total_usd)}"
        )
        tabla = Table("Etapa", "Último coste", "Tiempo", "Proveedor")
        for etapa, paso in meta.pasos.items():
            tabla.add_row(
                etapa, formatear(paso.coste_usd), f"{paso.duracion_s:.2f} s", paso.proveedor
            )
        if meta.pasos:
            consola.print(tabla)
        return

    total = Resumen()
    etapas: dict[str, Resumen] = {}
    escenas: dict[int, Resumen] = {}
    usos: dict[tuple[str, str, str], list[int | None]] = {}
    for evento in eventos:
        total.sumar(evento, medir_tiempo=evento.tipo == "ejecucion")
        if evento.tipo == "ejecucion":
            continue
        # La duración de cada etapa ya incluye sus llamadas y las escenas ejecutadas en paralelo.
        medir_tiempo = evento.tipo != "proveedor" and evento.escena is None
        etapas.setdefault(evento.etapa, Resumen()).sumar(evento, medir_tiempo=medir_tiempo)
        if evento.escena is not None:
            escenas.setdefault(evento.escena, Resumen()).sumar(evento)
        for consumo in evento.consumos:
            if evento.proveedor is None or evento.modalidad is None:
                continue
            clave = (evento.proveedor, consumo.modelo or evento.modelo or "—", evento.modalidad)
            suma = usos.setdefault(clave, [None] * 4)
            tokens = consumo.tokens
            if tokens:
                for i, n in enumerate(
                    (tokens.entrada, tokens.salida, tokens.total, tokens.cache_entrada)
                ):
                    if n is not None:
                        suma[i] = (suma[i] or 0) + n
        if (
            evento.tipo == "proveedor"
            and not evento.consumos
            and evento.proveedor
            and evento.modalidad
        ):
            usos.setdefault((evento.proveedor, evento.modelo or "—", evento.modalidad), [None] * 4)

    def usd(valor: float, faltan: int) -> str:
        if faltan:
            return f"{valor:.4f} + ?" if valor else "?"
        return f"{valor:.4f}"

    tabla = Table("Ámbito", "API real USD", "API est. USD", "Tiempo s", "Reintentos", "Caché")
    for nombre, datos in [
        ("Vídeo", total),
        *sorted(etapas.items()),
        *((f"Escena {i:02d}", datos) for i, datos in sorted(escenas.items())),
    ]:
        tabla.add_row(
            nombre, usd(datos.real_usd, datos.sin_real),
            usd(datos.estimado_usd, datos.sin_estimado), f"{datos.duracion_s:.2f}",
            str(datos.reintentos), str(datos.cache),
        )  # fmt: skip
    consola.print(tabla)
    if total.sin_real or total.sin_estimado:
        consola.print("? indica importes sin datos.")
    if saldo := eventos[0].saldo_anterior_usd:
        consola.print(f"Saldo histórico sin desglose real/estimado: {formatear(saldo)}")
    if usos:
        proveedores = Table("Proveedor", "Modelo", "Modalidad", "Tokens ent./sal./total/caché")
        for (proveedor, modelo, modo), cifras in sorted(usos.items()):
            proveedores.add_row(
                proveedor, modelo, modo, " / ".join("—" if n is None else str(n) for n in cifras)
            )
        consola.print(proveedores)
    if total.tarifa_suscripcion_usd:
        consola.print(
            f"Equivalente de tarifa de suscripción: {formatear(total.tarifa_suscripcion_usd)}"
        )


def _fila_lista(carpeta: Path) -> tuple[str, str, str, str, str]:
    m = re.match(r"(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})", carpeta.name)
    fecha = f"{m[1]} {m[2]}:{m[3]}" if m else carpeta.name[:16]
    titulo = (carpeta / "idea.txt").read_text(encoding="utf-8").strip()
    if (carpeta / "guion.json").exists():
        try:
            titulo = Guion.model_validate_json(
                (carpeta / "guion.json").read_text(encoding="utf-8")
            ).titulo
        except ValueError:
            pass
    reel = carpeta / "reel.mp4"
    dur = f"{duracion(reel):.1f} s" if reel.exists() else "—"
    try:
        ctx = acciones.contexto_ligero(carpeta)
        pendiente = bool(pipeline.calcular_plan(ctx).pasos) or not reel.exists()
        coste = formatear(ctx.meta.coste_total_usd)
    except ReelgenError:
        return fecha, titulo, dur, "[red]error[/red]", "—"
    return (
        fecha,
        titulo,
        dur,
        "[yellow]pendiente[/yellow]" if pendiente else "[green]completo[/green]",
        coste,
    )


@app.command()
@comando
def lista(debug: Debug = False) -> None:
    """Tabla de videos: fecha, titulo, duracion, estado y coste acumulado (el mas reciente primero)."""
    carpetas = videos.listar()
    if not carpetas:
        raise ConfigError('No hay videos todavia: crea uno con reel "idea"')
    t = Table("fecha", "titulo", "duracion", "estado", "coste", "carpeta")
    for c in reversed(carpetas):
        t.add_row(*_fila_lista(c), c.name)
    consola.print(t)


@app.command()
@comando
def texto(video: Video = None, debug: Debug = False) -> None:
    """Narracion lista para pegar (y copiada con wl-copy si existe)."""
    ctx = acciones.abrir_contexto(video)
    if not ctx.ruta("guion.json").exists():
        raise ConfigError(
            f"Este video aun no tiene guion: reel reanudar {ctx.carpeta.name} --hasta guion"
        )
    narracion = ctx.guion().texto
    print(narracion)
    if acciones.copiar_al_portapapeles(narracion):
        err.print("[dim](copiado al portapapeles)[/dim]")


@app.command()
@comando
def abrir(video: Video = None, debug: Debug = False) -> None:
    """Abre el reel.mp4 con xdg-open."""
    ctx = acciones.abrir_contexto(video)
    if not ctx.ruta("reel.mp4").exists():
        raise ConfigError(f"{ctx.carpeta.name} aun no tiene reel.mp4: reel reanudar")
    acciones.abrir_archivo(ctx.ruta("reel.mp4"), estricto=True)


# --- cambiar piezas ------------------------------------------------------------------------


def _aplicar(ctx: Any, si: bool) -> None:
    ctx.guardar_meta()
    acciones.terminar(ctx, acciones.reensamblar(ctx, si=si))


@app.command()
@comando
def usar(
    args: Annotated[
        list[str] | None,
        typer.Argument(metavar="[VIDEO] PIEZA ARCHIVO", help="voz | imagen:N | personaje | musica"),
    ] = None,
    si: Si = False,
    debug: Debug = False,
) -> None:
    """Mete una pieza tuya (voz, imagen:N, musica) y reensambla."""
    video, (pieza, archivo) = _video_y(args, n=2, que="usar [video] voz|imagen:N|musica <archivo>")
    ruta = (
        Path(archivo).expanduser().resolve()
    )  # antes de nada: relativa al directorio actual del usuario
    if not ruta.is_file():
        raise ConfigError(f"No existe el fichero: {ruta}")
    ctx = acciones.abrir_contexto(video)
    p = piezas.parsear(pieza)
    piezas.guardar_manual(ctx.carpeta, ctx.meta, p, ruta, ctx.cfg.imagenes.aspect_ratio)
    consola.print(f"{p}: usando {ruta} (manual)")
    _aplicar(ctx, si)


@app.command()
@comando
def fijar(
    args: Annotated[
        list[str] | None,
        typer.Argument(
            metavar="[VIDEO] PIEZA",
            help="guion | personaje | voz | imagen:N",
        ),
    ] = None,
    si: Si = False,
    debug: Debug = False,
) -> None:
    """Congela una pieza generada: no se vuelve a regenerar."""
    video, (pieza,) = _video_y(args, n=1, que="fijar [video] guion|personaje|voz|imagen:N")
    ctx = acciones.abrir_contexto(video)
    consola.print(piezas.fijar(ctx.carpeta, ctx.meta, piezas.parsear(pieza)))
    _aplicar(ctx, si)


@app.command()
@comando
def soltar(
    args: Annotated[list[str] | None, typer.Argument(metavar="[VIDEO] PIEZA")] = None,
    si: Si = False,
    debug: Debug = False,
) -> None:
    """Vuelve una pieza a origen generado (una manual se regenerara)."""
    video, (pieza,) = _video_y(args, n=1, que="soltar [video] <pieza>")
    ctx = acciones.abrir_contexto(video)
    consola.print(piezas.soltar(ctx.carpeta, ctx.meta, piezas.parsear(pieza)))
    _aplicar(ctx, si)


@app.command()
@comando
def rehacer(
    args: Annotated[
        list[str] | None,
        typer.Argument(
            metavar="[VIDEO] PIEZA",
            help="guion | personaje | voz | imagen:N | escena:N | imagenes | animacion | subtitulos | montaje",
        ),
    ] = None,
    si: Si = False,
    debug: Debug = False,
) -> None:
    """Regenera una pieza (si esta fijada o es manual, pide confirmacion)."""
    video, (pieza,) = _video_y(args, n=1, que="rehacer [video] <pieza>")
    ctx = acciones.abrir_contexto(video)
    p = piezas.parsear(pieza, admitir_pasos=True)
    perdidas = piezas.marcar_para_rehacer(ctx.carpeta, ctx.meta, p)
    if perdidas and not si:
        if not acciones.es_tty():
            raise ConfigError(
                f"{', '.join(perdidas)} esta fijada o es manual: usa --si para regenerarla igualmente"
            )
        if not Confirm.ask(
            f"{', '.join(perdidas)} esta fijada o es manual y se perdera. ¿Regenerarla?",
            default=False,
        ):
            consola.print("Cancelado: no se ha cambiado nada.")
            return
    _aplicar(ctx, si)


@app.command()
@comando
def reanudar(
    video: Video = None,
    hasta: Annotated[str | None, typer.Option(help="Parar tras este paso")] = None,
    si: Si = False,
    verboso: Annotated[bool, typer.Option("--verboso", "-v")] = False,
    debug: Debug = False,
) -> None:
    """Reejecuta el pipeline sobre un video, usando la cache."""
    ctx = acciones.abrir_contexto(video, verboso=verboso)
    acciones.terminar(ctx, acciones.reensamblar(ctx, si=si, hasta=hasta), hasta)


# --- config --------------------------------------------------------------------------------


@app.command()
@comando
def config(
    formato: Formato = None,
    dry_run: DryRun = False,
    video: Annotated[
        Path | None, typer.Option(help="Carpeta de un video: incluye su config.toml")
    ] = None,
    debug: Debug = False,
) -> None:
    """Muestra la config final y la capa de la que sale cada valor."""
    res = cargar(cli=_overrides(formato, None, dry_run), carpeta_video=video)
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
