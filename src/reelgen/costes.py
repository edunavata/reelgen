"""Costes, medición de llamadas y diario de ejecución de un vídeo."""

import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, Field, ValidationError

from .errores import ConfigError

if sys.platform != "win32":
    import fcntl

EVENTOS = "events.jsonl"


def importe(valor: object) -> float | None:
    if (
        isinstance(valor, (float, int))
        and not isinstance(valor, bool)
        and 0 <= valor < float("inf")
    ):
        return float(valor)
    return None


class Tokens(BaseModel):
    entrada: int | None = None
    salida: int | None = None
    total: int | None = None
    cache_entrada: int | None = None

    @classmethod
    def desde(
        cls, uso: Mapping[str, object], entrada: str, salida: str, cache: object = None
    ) -> "Tokens | None":
        def valido(valor: object) -> int | None:
            return valor if type(valor) is int and valor >= 0 else None

        tokens = cls(
            entrada=valido(uso.get(entrada)),
            salida=valido(uso.get(salida)),
            total=valido(uso.get("total_tokens")),
            cache_entrada=valido(cache),
        )
        return tokens if tokens.model_dump(exclude_none=True) else None


class Coste(BaseModel):
    usd: float = 0.0  # importe usado por el acumulador anterior (real si llegó; estimado si no)
    detalle: str = ""
    real_usd: float | None = None
    estimado_usd: float | None = None
    tarifa_suscripcion_usd: float | None = None
    modelo: str | None = None
    tokens: Tokens | None = None

    @classmethod
    def api(
        cls,
        modelo: str,
        estimado: float | None,
        *,
        real: float | None = None,
        tokens: Tokens | None = None,
        detalle: str = "",
    ) -> "Coste":
        return cls(
            usd=real if real is not None else (estimado or 0.0),
            real_usd=real,
            estimado_usd=estimado,
            modelo=modelo or None,
            tokens=tokens,
            detalle=detalle,
        )


def coste_openrouter(
    datos: Mapping[str, object],
    modelo: str,
    estimado: float | None = None,
    *,
    precio_tokens: tuple[float, float] | None = None,
) -> Coste:
    uso = datos.get("usage")
    uso = uso if isinstance(uso, dict) else {}
    detalles = uso.get("prompt_tokens_details")
    cache = detalles.get("cached_tokens") if isinstance(detalles, dict) else None
    tokens = Tokens.desde(uso, "prompt_tokens", "completion_tokens", cache)
    if precio_tokens and tokens and (tokens.entrada is not None or tokens.salida is not None):
        estimado = (
            (tokens.entrada or 0) * precio_tokens[0] + (tokens.salida or 0) * precio_tokens[1]
        ) / 1e6
    modelo_real = datos.get("model")
    return Coste.api(
        modelo_real if isinstance(modelo_real, str) and modelo_real else modelo,
        estimado,
        real=importe(uso.get("cost")),
        tokens=tokens,
    )


Modalidad = Literal["api", "suscripcion", "local", "desconocida"]


def modalidad(proveedor: str) -> Modalidad:
    if proveedor in ("openrouter", "elevenlabs"):
        return "api"
    if proveedor in ("claude", "codex"):
        return "suscripcion"
    if proveedor in ("", "fake", "proporcional", "remotion"):
        return "local"
    return "desconocida"


class Evento(BaseModel):
    fecha: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tipo: Literal["ejecucion", "etapa", "proveedor", "reuso"]
    etapa: str
    escena: int | None = None
    estado: Literal["hecho", "error", "reintentar", "cache", "manual", "fijado"] = "hecho"
    duracion_s: float = 0.0
    reintentos: int = 0
    proveedor: str | None = None
    modalidad: Modalidad | None = None
    modelo: str | None = None
    consumos: list[Coste] = []
    saldo_anterior_usd: float | None = None
    estrategia: str | None = None
    componentes: dict[str, int] = {}


@dataclass
class Resumen:
    real_usd: float = 0.0
    estimado_usd: float = 0.0
    tarifa_suscripcion_usd: float = 0.0
    sin_real: int = 0
    sin_estimado: int = 0
    duracion_s: float = 0.0
    reintentos: int = 0
    cache: int = 0

    def sumar(self, evento: Evento, *, medir_tiempo: bool = True) -> None:
        if medir_tiempo:
            self.duracion_s += evento.duracion_s
        self.reintentos += evento.reintentos
        self.cache += evento.estado == "cache"
        if evento.modalidad == "api":
            for coste in evento.consumos or [Coste()]:
                self.real_usd += coste.real_usd or 0.0
                self.estimado_usd += coste.estimado_usd or 0.0
                self.sin_real += coste.real_usd is None
                self.sin_estimado += coste.estimado_usd is None
        elif evento.modalidad == "suscripcion":
            self.tarifa_suscripcion_usd += sum(
                c.tarifa_suscripcion_usd or 0.0 for c in evento.consumos
            )


def leer_eventos(ruta: Path) -> Iterator[Evento]:
    try:
        archivo = ruta.open("rb")
    except FileNotFoundError:
        return
    with archivo:
        if sys.platform != "win32":
            fcntl.flock(archivo, fcntl.LOCK_SH)
        for n, linea in enumerate(archivo, 1):
            if not linea.endswith(b"\n"):  # escritura interrumpida
                break
            try:
                yield Evento.model_validate_json(linea)
            except ValidationError as e:
                raise ConfigError(f"{ruta}: evento invalido en la linea {n}") from e


def coste_historico(ruta: Path, saldo_meta: float) -> float:
    saldo: float | None = None
    for evento in leer_eventos(ruta):
        if saldo is None:
            saldo = evento.saldo_anterior_usd or 0.0
        saldo += sum(c.usd for c in evento.consumos)
    return saldo_meta if saldo is None else saldo


class Acumulador:
    """Suma costes de esta ejecución y escribe los eventos de los pasos en paralelo."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.por_paso: dict[str, float] = {}

    def registrar(self, ruta: Path, saldo_previo: float, evento: Evento) -> None:
        with self._lock, ruta.open("a+b") as archivo:
            if sys.platform != "win32":
                fcntl.flock(archivo, fcntl.LOCK_EX)
            fin = archivo.seek(0, 2)
            if fin:
                archivo.seek(-1, 2)
                if archivo.read(1) != b"\n":
                    archivo.seek(0)
                    fin = archivo.read().rfind(b"\n") + 1
                    archivo.truncate(fin)
            if not fin:
                evento.saldo_anterior_usd = saldo_previo
            linea = evento.model_dump_json(
                exclude_none=True, exclude={"consumos": {"__all__": {"detalle"}}}
            )
            archivo.write(linea.encode() + b"\n")
            archivo.flush()
            if evento.consumos:
                etapa = evento.etapa
                self.por_paso[etapa] = self.por_paso.get(etapa, 0.0) + sum(
                    c.usd for c in evento.consumos
                )

    def de_paso(self, paso: str) -> float:
        with self._lock:
            return self.por_paso.get(paso, 0.0)

    @property
    def total(self) -> float:
        with self._lock:
            return sum(self.por_paso.values())


_llamada_activa: ContextVar[Evento | None] = ContextVar("llamada_activa", default=None)


def anotar_consumo(coste: Coste) -> Coste:
    """Conserva el consumo recibido aunque falle después la operación."""
    evento = _llamada_activa.get()
    if evento is not None:
        evento.consumos.append(coste)
    return coste


def anotar_reintento() -> None:
    evento = _llamada_activa.get()
    if evento is not None:
        evento.reintentos += 1


class ConCoste(Protocol):
    coste: Coste


R = TypeVar("R", bound=Coste | ConCoste)


def medir_llamada(
    evento: Evento, operacion: Callable[[], R], registrar: Callable[[Evento], None]
) -> R:
    inicio = time.perf_counter()
    token = _llamada_activa.set(evento)
    try:
        resultado = operacion()
        if not evento.consumos:
            coste = resultado if isinstance(resultado, Coste) else resultado.coste
            if evento.modalidad == "local":
                coste = coste.model_copy(update={"real_usd": 0.0, "estimado_usd": 0.0})
            evento.consumos.append(coste)
        return resultado
    except BaseException:
        evento.estado = "error"
        raise
    finally:
        _llamada_activa.reset(token)
        evento.duracion_s = round(time.perf_counter() - inicio, 6)
        registrar(evento)


def formatear(usd: float) -> str:
    return f"~{usd:.3f} USD"
