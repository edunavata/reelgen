"""Contrato comun de los pasos y contexto de ejecucion."""

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal

import pydantic

from ..artefactos import escribir_atomico, existe, hash_artefacto, sha
from ..config import Config, Secretos
from ..costes import EVENTOS, Acumulador, Coste, Evento, R, medir_llamada, modalidad
from ..errores import ConfigError
from ..http import Http
from ..modelos import Guion, Meta
from ..providers import crear


def leer_guion(ruta: Path) -> Guion:
    texto = ruta.read_text(encoding="utf-8")
    try:
        return Guion.model_validate_json(texto)
    except pydantic.ValidationError as e:
        if '"escenas"' in texto:
            raise ConfigError(
                f"{ruta.parent.name} es de la version anterior de reelgen (guion por escenas): su "
                "reel.mp4 sigue valido, pero no se puede reanudar. Crea uno nuevo con la misma idea"
            ) from e
        raise ConfigError(f"{ruta} no es un guion valido: {e}") from e


@dataclass
class Contexto:
    cfg: Config
    secretos: Secretos
    carpeta: Path
    log: logging.Logger
    meta: Meta = field(default_factory=Meta)
    costes: Acumulador = field(default_factory=Acumulador)
    http: Http = field(default_factory=Http)
    interactivo: bool = False
    coste_previo: float = 0.0  # lo gastado en ejecuciones anteriores de este video
    lock: threading.RLock = field(default_factory=threading.RLock)
    _proveedores: dict[tuple[str, str], Any] = field(default_factory=dict)

    def ruta(self, nombre: str) -> Path:
        return self.carpeta / nombre

    def proveedor(self, capacidad: str, nombre: str, cfg: Config | None = None) -> Any:
        """Resuelve (y cachea) el proveedor de una capacidad a partir de la config.

        `cfg` permite a un paso darle otra config (el editor o una etapa del guion usan su propio
        modelo de LLM): la cache distingue por modelo.
        """
        with self.lock:
            clave = (capacidad, nombre)
            if cfg is not None:
                clave = (capacidad, f"{nombre}/{cfg.guion.modelo_activo}")
            if clave not in self._proveedores:
                self._proveedores[clave] = crear(
                    capacidad, nombre, cfg=cfg or self.cfg, secretos=self.secretos, http=self.http
                )
            return self._proveedores[clave]

    def guion(self) -> Guion:
        return leer_guion(self.ruta("guion.json"))

    def registrar(self, evento: Evento) -> None:
        self.costes.registrar(self.ruta(EVENTOS), self.coste_previo, evento)

    def llamada(
        self,
        etapa: str,
        proveedor: str,
        operacion: Callable[[], R],
        *,
        modelo: str | None = None,
        escena: int | None = None,
        reintento: bool = False,
        estrategia: str | None = None,
        componentes: dict[str, int] | None = None,
    ) -> R:
        modo = modalidad(proveedor)
        evento = Evento(
            tipo="proveedor", etapa=etapa, escena=escena, proveedor=proveedor,
            modalidad=modo, modelo=(modelo or None) if modo != "local" else None,
            reintentos=int(reintento), estrategia=estrategia, componentes=componentes or {},
        )  # fmt: skip
        return medir_llamada(evento, operacion, self.registrar)

    def reuso(
        self,
        etapa: str,
        *,
        estado: Literal["cache", "manual", "fijado"] = "cache",
        escena: int | None = None,
        duracion_s: float = 0.0,
    ) -> None:
        self.registrar(Evento(
            tipo="reuso", etapa=etapa, escena=escena, estado=estado, duracion_s=duracion_s,
        ))  # fmt: skip

    def guardar_meta(self) -> None:
        with self.lock:
            self.meta.coste_total_usd = round(self.coste_previo + self.costes.total, 4)
            escribir_atomico(self.ruta("meta.json"), self.meta.model_dump_json(indent=2))


def semilla_de(ctx: Contexto) -> int:
    """Semilla del video: la de config o, si no, derivada de la idea (reproducible)."""
    if ctx.cfg.montaje.semilla is not None:
        return ctx.cfg.montaje.semilla
    return int(sha(ctx.ruta("idea.txt").read_text(encoding="utf-8").strip())[:8], 16)


class Paso:
    """Un paso del pipeline. Las dependencias salen de `entradas` y `salidas`.

    Entradas y salidas son patrones glob relativos a la carpeta del video.
    Sube `version` cuando cambies la logica del paso: invalida su cache aunque
    las entradas no cambien.
    """

    nombre: ClassVar[str]
    version: ClassVar[int]
    entradas: ClassVar[tuple[str, ...]]
    salidas: ClassVar[tuple[str, ...]]
    pieza: ClassVar[str | None] = None  # pieza con origen (guion, voz); None si es un paso derivado

    def proveedor(self, ctx: Contexto) -> str:
        return ""

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        """Parte de la config que afecta a la salida de este paso."""
        return {}

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        """Contenido de lo que el paso lee. Por defecto, el hash de cada artefacto.

        Un paso que solo usa una parte de un artefacto (la voz solo lee el texto del guion)
        lo sobrescribe para no rehacerse por cambios que no le afectan.
        """
        return {e: hash_artefacto(ctx.carpeta, e) for e in self.entradas}

    def salida_valida(self, ctx: Contexto) -> bool:
        return all(existe(ctx.carpeta, s) for s in self.salidas)

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        """USD aproximados de ejecutarlo. `incierto`: el guion aun no existe y se estima."""
        return 0.0

    def escenas_reutilizadas(
        self, ctx: Contexto
    ) -> Iterable[tuple[int, Literal["cache", "manual", "fijado"]]]:
        return ()

    def run(self, ctx: Contexto) -> Coste:
        raise NotImplementedError
