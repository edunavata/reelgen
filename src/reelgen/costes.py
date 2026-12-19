"""Coste estimado. Los precios son aproximados y viven en config (`precios`)."""

import threading

from pydantic import BaseModel


class Coste(BaseModel):
    usd: float = 0.0
    detalle: str = ""


class Acumulador:
    """Suma costes por paso; seguro entre hilos."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.por_paso: dict[str, float] = {}

    def anadir(self, paso: str, coste: Coste) -> None:
        with self._lock:
            self.por_paso[paso] = self.por_paso.get(paso, 0.0) + coste.usd

    @property
    def total(self) -> float:
        return sum(self.por_paso.values())


def formatear(usd: float) -> str:
    return f"~{usd:.3f} USD"
