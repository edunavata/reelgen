"""Orden de pasos, dependencias, cache por huella y paralelismo."""

import re
import time
import unicodedata
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from typing import Any

import tomli_w

from .artefactos import escribir_atomico, sha_json
from .config import Config, Secretos, cargar, raiz
from .errores import ConfigError
from .http import Http
from .log import configurar
from .modelos import Meta, PasoMeta
from .pasos.base import Contexto, Paso
from .pasos.guion import PasoGuion
from .pasos.imagenes import PasoImagenes
from .pasos.montaje import PasoMontaje
from .pasos.subtitulos import PasoSubtitulos
from .pasos.voz import GuionLargo, PasoVoz

# El pipeline se declara aqui, en un solo sitio. El orden de ejecucion sale de entradas/salidas.
PASOS: list[Paso] = [PasoGuion(), PasoVoz(), PasoSubtitulos(), PasoImagenes(), PasoMontaje()]


def dependencias(pasos: list[Paso]) -> dict[str, set[str]]:
    return {
        p.nombre: {q.nombre for q in pasos if q is not p and set(q.salidas) & set(p.entradas)}
        for p in pasos
    }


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
    h = huella(paso, ctx)
    previo = ctx.meta.pasos.get(paso.nombre)
    if previo and previo.huella == h and paso.salida_valida(ctx):
        ctx.log.info("%s: saltado (huella igual)", paso.nombre)
        return "saltado"
    ctx.log.info("%s: ejecutando", paso.nombre)
    t0 = time.perf_counter()
    coste = paso.run(ctx)
    dur = time.perf_counter() - t0
    ctx.costes.anadir(paso.nombre, coste)
    with ctx.lock:
        ctx.meta.pasos[paso.nombre] = PasoMeta(
            huella=h,
            version=paso.version,
            duracion_s=round(dur, 2),
            coste_usd=round(coste.usd, 4),
            proveedor=paso.proveedor(ctx),
        )
        ctx.guardar_meta()
    ctx.log.info("%s: hecho en %.1fs", paso.nombre, dur)
    return "hecho"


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
    """Ejecuta los pasos; si la voz no cabe y `voz.si_excede = "regenerar"`, rehace el guion una vez."""
    try:
        return _ejecutar(ctx, pasos, hasta)
    except GuionLargo as e:
        ctx.log.warning("%s", e)
        return _ejecutar(ctx, pasos, hasta)


def _ejecutar(
    ctx: Contexto, pasos: list[Paso] | None = None, hasta: str | None = None
) -> dict[str, str]:
    """Ejecuta los pasos en cuanto sus dependencias terminan; los independientes van en paralelo."""
    pasos = pasos or PASOS
    if hasta:
        pasos = hasta_paso(pasos, hasta)
    deps = dependencias(pasos)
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
    meta_ruta = carpeta / "meta.json"
    meta = Meta.model_validate_json(meta_ruta.read_text()) if meta_ruta.exists() else Meta()
    log = configurar(carpeta, verboso)
    return Contexto(
        cfg=cfg,
        secretos=secretos,
        carpeta=carpeta,
        log=log,
        meta=meta,
        http=Http(),
        interactivo=interactivo,
    )


def abrir_carpeta(carpeta: Path) -> Path:
    if not (carpeta / "idea.txt").exists():
        raise ConfigError(f"{carpeta} no parece una carpeta de video (falta idea.txt)")
    return carpeta


__all__ = ["PASOS", "cargar", "ejecutar", "huella", "nueva_carpeta", "contexto", "abrir_carpeta"]
