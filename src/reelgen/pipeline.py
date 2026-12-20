"""Orden de pasos, dependencias, cache por huella y paralelismo."""

import re
import time
import unicodedata
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import tomli_w

from .artefactos import escribir_atomico, sha_json
from .config import Config, Secretos, cargar, raiz
from .costes import EVENTOS, Evento, coste_historico
from .errores import ConfigError
from .http import Http
from .log import configurar
from .modelos import Meta, PasoMeta
from .pasos.animacion import PasoAnimacion
from .pasos.base import Contexto, Paso
from .pasos.guion import PasoGuion
from .pasos.imagenes import PasoImagenes, PasoPersonaje
from .pasos.montaje import PasoMontaje
from .pasos.subtitulos import PasoSubtitulos
from .pasos.voz import GuionLargo, PasoVoz, puede_regenerar

# El pipeline se declara aqui, en un solo sitio. El orden de ejecucion sale de entradas/salidas.
PASOS: list[Paso] = [
    PasoGuion(),
    PasoVoz(),
    PasoPersonaje(),
    PasoSubtitulos(),
    PasoImagenes(),
    PasoAnimacion(),
    PasoMontaje(),
]


def dependencias(pasos: list[Paso]) -> dict[str, set[str]]:
    return {
        p.nombre: {q.nombre for q in pasos if q is not p and set(q.salidas) & set(p.entradas)}
        for p in pasos
    }


def _dependencias_ejecucion(ctx: Contexto, pasos: list[Paso]) -> dict[str, set[str]]:
    deps = dependencias(pasos)
    # Solo tras recortar por --hasta: pedir solo imagenes no debe sintetizar voz.
    if "voz" in deps and puede_regenerar(ctx):
        for nombre in ("personaje", "imagenes"):
            if nombre in deps:
                deps[nombre].add("voz")
    return deps


def huella(paso: Paso, ctx: Contexto) -> str:
    """Hash del contenido de las entradas + config relevante + version del paso."""
    return sha_json(
        {
            "paso": paso.nombre,
            "version": paso.version,
            "config": paso.config_relevante(ctx),
            "entradas": paso.huella_entradas(ctx),
        }
    )


def _ejecutar_uno(paso: Paso, ctx: Contexto) -> str:
    t0 = time.perf_counter()
    origen = ctx.meta.origen.get(paso.pieza, "generado") if paso.pieza else "generado"
    if origen != "generado":  # manual/fijada: es una entrada, nunca se regenera ni se sobrescribe
        if not paso.salida_valida(ctx):
            raise ConfigError(
                f"{paso.pieza} es {origen} pero su fichero falta o no es valido: usa "
                f"`reel soltar {paso.pieza}` para volver a generarla"
            )
        ctx.log.info("%s: %s, no se regenera", paso.nombre, origen)
        ctx.reuso(paso.nombre, estado=origen, duracion_s=round(time.perf_counter() - t0, 6))
        return origen
    h = huella(paso, ctx)
    previo = ctx.meta.pasos.get(paso.nombre)
    if previo and previo.huella == h and paso.salida_valida(ctx):
        ctx.log.info("%s: saltado (huella igual)", paso.nombre)
        _registrar_cache(paso, ctx, time.perf_counter() - t0)
        return "saltado"
    ctx.log.info("%s: ejecutando", paso.nombre)
    t0 = time.perf_counter()
    anterior = ctx.costes.de_paso(paso.nombre)
    proveedor = paso.proveedor(ctx)
    try:
        coste = paso.run(ctx)
    except BaseException as e:
        regenerar = isinstance(e, GuionLargo)
        ctx.registrar(Evento(
            tipo="etapa", etapa=paso.nombre, estado="reintentar" if regenerar else "error",
            proveedor=proveedor or None, duracion_s=round(time.perf_counter() - t0, 6),
            reintentos=int(regenerar),
        ))  # fmt: skip
        if ctx.costes.de_paso(paso.nombre) != anterior:
            ctx.guardar_meta()
        raise
    dur = time.perf_counter() - t0
    cobrado = ctx.costes.de_paso(paso.nombre) - anterior
    ctx.registrar(Evento(
        tipo="etapa", etapa=paso.nombre, duracion_s=round(dur, 6), proveedor=proveedor or None,
        consumos=[coste] if not cobrado and coste.usd else [],
    ))  # fmt: skip
    with ctx.lock:
        ctx.meta.pasos[paso.nombre] = PasoMeta(
            huella=h,
            version=paso.version,
            duracion_s=round(dur, 2),
            coste_usd=round(cobrado or coste.usd, 4),
            proveedor=proveedor,
        )
        ctx.guardar_meta()
    ctx.log.info("%s: hecho en %.1fs", paso.nombre, dur)
    return "hecho"


def _registrar_cache(paso: Paso, ctx: Contexto, duracion_s: float = 0.0) -> None:
    ctx.reuso(paso.nombre, duracion_s=round(duracion_s, 6))
    for escena, estado in paso.escenas_reutilizadas(ctx):
        ctx.reuso(paso.nombre, escena=escena, estado=estado)


def registrar_al_dia(ctx: Contexto, pasos: list[Paso]) -> None:
    """Registra el plan vacío que la CLI ya comprobó, sin ejecutar pasos."""
    for paso in pasos:
        origen = ctx.meta.origen.get(paso.pieza, "generado") if paso.pieza else "generado"
        if origen == "generado":
            _registrar_cache(paso, ctx)
        else:
            ctx.reuso(paso.nombre, estado=origen)


def hasta_paso(pasos: list[Paso], destino: str) -> list[Paso]:
    """El paso `destino` y todo lo que necesita (sus dependencias, de forma transitiva)."""
    deps = dependencias(pasos)
    if destino not in deps:
        raise ConfigError(f"Paso '{destino}' desconocido. Pasos: {', '.join(deps)}")
    pendientes, necesarios = [destino], set[str]()
    while pendientes:
        n = pendientes.pop()
        if n not in necesarios:
            necesarios.add(n)
            pendientes.extend(deps[n])
    return [p for p in pasos if p.nombre in necesarios]


def ejecutar(
    ctx: Contexto, pasos: list[Paso] | None = None, hasta: str | None = None
) -> dict[str, str]:
    """Ejecuta los pasos; si la voz supera `duracion_max_s` y `si_excede = "regenerar"`,
    rehace el guion una vez."""
    inicio = time.perf_counter()
    evento = Evento(tipo="ejecucion", etapa="pipeline")
    try:
        try:
            return _ejecutar(ctx, pasos, hasta)
        except GuionLargo as e:
            ctx.log.warning("%s", e)
            return _ejecutar(ctx, pasos, hasta)
    except BaseException:
        evento.estado = "error"
        raise
    finally:
        evento.duracion_s = round(time.perf_counter() - inicio, 6)
        ctx.registrar(evento)


def _ejecutar(
    ctx: Contexto, pasos: list[Paso] | None = None, hasta: str | None = None
) -> dict[str, str]:
    """Ejecuta los pasos en cuanto sus dependencias terminan; los independientes van en paralelo."""
    pasos = pasos or PASOS
    if hasta:
        pasos = hasta_paso(pasos, hasta)
    deps = _dependencias_ejecucion(ctx, pasos)
    por_nombre = {p.nombre: p for p in pasos}
    pendientes, hechos = set(por_nombre), set[str]()
    en_curso: dict[Future[str], str] = {}
    estado: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=len(pasos), thread_name_prefix="paso") as ex:
        while pendientes or en_curso:
            for n in sorted(n for n in pendientes if deps[n] <= hechos):
                pendientes.discard(n)
                en_curso[ex.submit(_ejecutar_uno, por_nombre[n], ctx)] = n
            hecho, _ = wait(en_curso, return_when=FIRST_COMPLETED)
            for f in hecho:
                n = en_curso.pop(f)
                estado[n] = f.result()  # relanza el error del paso
                hechos.add(n)
    return estado


# --- plan: que se rehara y cuanto cuesta ---------------------------------------------------


@dataclass
class EstadoPieza:
    pieza: str
    origen: str
    pendiente: bool
    motivo: str = ""


@dataclass
class Plan:
    piezas: list[EstadoPieza] = field(default_factory=list)
    pasos: list[str] = field(default_factory=list)  # pasos con algo que hacer
    coste_usd: float = 0.0

    def pendientes(self) -> list[EstadoPieza]:
        return [p for p in self.piezas if p.pendiente]


def calcular_plan(ctx: Contexto, pasos: list[Paso] | None = None) -> Plan:
    """Que se rehara (sin ejecutar nada) y su coste estimado.

    Un paso pendiente hace pendientes a sus dependientes: no se sabe aun si su entrada cambiara.
    """
    pasos = pasos or PASOS
    deps = _dependencias_ejecucion(ctx, pasos)
    plan = Plan()
    motivo_de: dict[str, str] = {}
    for paso in pasos:
        n = paso.nombre
        pendiente_dep = next((d for d in deps[n] if d in motivo_de), None)
        incierto = pendiente_dep is not None
        if paso.pieza:
            origen = ctx.meta.origen.get(paso.pieza, "generado")
            if origen != "generado":
                ok = paso.salida_valida(ctx)
                plan.piezas.append(
                    EstadoPieza(paso.pieza, origen, not ok, "" if ok else "falta su fichero")
                )
                if not ok:
                    motivo_de[n] = "falta su fichero"
                continue
        if isinstance(paso, PasoImagenes):
            _plan_imagenes(ctx, paso, plan, incierto, pendiente_dep)
            if any(p.pendiente for p in plan.piezas if p.pieza.startswith("imagen:")):
                motivo_de[n] = "imagenes"
        else:
            motivo = _motivo_paso(ctx, paso, pendiente_dep)
            if paso.pieza or n in ("subtitulos", "animacion", "montaje"):
                plan.piezas.append(
                    EstadoPieza(
                        paso.pieza or n,
                        "generado" if paso.pieza else "derivado",
                        bool(motivo),
                        motivo,
                    )
                )
            if motivo:
                motivo_de[n] = motivo
        if n in motivo_de:
            plan.pasos.append(n)
            plan.coste_usd += paso.coste_estimado(ctx, incierto)
    if "voz" in plan.pasos and puede_regenerar(ctx):
        # Reservar el segundo intento antes de confirmar el gasto.
        plan.coste_usd += sum(
            p.coste_estimado(ctx, True) for p in pasos if isinstance(p, (PasoGuion, PasoVoz))
        )
    return plan


def _motivo_paso(ctx: Contexto, paso: Paso, pendiente_dep: str | None) -> str:
    if pendiente_dep:
        return f"depende de {pendiente_dep}"
    previo = ctx.meta.pasos.get(paso.nombre)
    if previo is None:
        return "no existe todavia"
    if previo.huella != huella(paso, ctx):
        return "cambio una entrada, la config o la version del paso"
    if not paso.salida_valida(ctx):
        return "falta su salida"
    return ""


def _plan_imagenes(
    ctx: Contexto, paso: PasoImagenes, plan: Plan, incierto: bool, pendiente_dep: str | None
) -> None:
    if ctx.cfg.guion.visual == "local":
        return
    if incierto or not ctx.ruta("guion.json").exists():
        for i in range(1, 9):  # aun sin guion: unas 8 frases
            o = ctx.meta.origen.get(f"imagen:{i}", "generado")
            if o == "generado":
                plan.piezas.append(
                    EstadoPieza(f"imagen:{i}", o, True, f"depende de {pendiente_dep or 'guion'}")
                )
            else:
                plan.piezas.append(EstadoPieza(f"imagen:{i}", o, False))
        return
    guion = ctx.guion()
    for i, frase in enumerate(guion.frases, 1):
        if not frase.requiere_imagen:
            continue
        pend, motivo = paso.estado_escena(ctx, guion, i)
        o = ctx.meta.origen.get(f"imagen:{i}", "generado")
        plan.piezas.append(EstadoPieza(f"imagen:{i}", o, pend, motivo))


# --- videos --------------------------------------------------------------------------------


def slug(texto: str, largo: int = 40) -> str:
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:largo].strip("-") or "reel"


def nueva_carpeta(idea: str, cli: dict[str, Any], base: Path | None = None) -> Path:
    base = base or raiz() / "videos"
    carpeta = base / f"{datetime.now():%Y-%m-%d-%H%M}-{slug(idea)}"
    n = 2
    while carpeta.exists():
        carpeta = carpeta.with_name(
            f"{carpeta.name.rsplit('-', 1)[0] if n > 2 else carpeta.name}-{n}"
        )
        n += 1
    carpeta.mkdir(parents=True)
    escribir_atomico(carpeta / "idea.txt", idea.strip() + "\n")
    # los overrides de CLI que afectan al resultado se guardan: reanudar lo reproduce igual
    escribir_atomico(carpeta / "config.toml", tomli_w.dumps(cli))
    return carpeta


def contexto(
    carpeta: Path, cfg: Config, secretos: Secretos, interactivo: bool, verboso: bool
) -> Contexto:
    carpeta = carpeta.resolve()
    meta = Meta.leer(carpeta)
    log = configurar(carpeta, verboso)
    return Contexto(
        cfg=cfg,
        secretos=secretos,
        carpeta=carpeta,
        log=log,
        meta=meta,
        http=Http(),
        interactivo=interactivo,
        coste_previo=coste_historico(carpeta / EVENTOS, meta.coste_total_usd),
    )


def abrir_carpeta(carpeta: Path) -> Path:
    if not (carpeta / "idea.txt").exists():
        raise ConfigError(f"{carpeta} no parece una carpeta de video (falta idea.txt)")
    return carpeta


__all__ = ["PASOS", "cargar", "ejecutar", "huella", "nueva_carpeta", "contexto", "abrir_carpeta"]
