"""Modelos pydantic del dominio y validacion de las reglas del guion."""

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .config import GuionCfg


class Escena(BaseModel):
    texto: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


class Guion(BaseModel):
    titulo: str = Field(min_length=1)
    gancho: str = Field(min_length=1)
    estilo: str = Field(min_length=1)
    escenas: list[Escena] = Field(min_length=1)
    descripcion: str | None = None
    hashtags: list[str] = []
    aviso: str | None = None

    @property
    def texto(self) -> str:
        return " ".join(e.texto for e in self.escenas)


class Palabra(BaseModel):
    w: str
    ini: float
    fin: float


class PasoMeta(BaseModel):
    huella: str
    version: int
    duracion_s: float = 0.0
    coste_usd: float = 0.0
    proveedor: str = ""


class Meta(BaseModel):
    """Contenido de `meta.json`: huellas, tiempos, costes y modelos usados."""

    pasos: dict[str, PasoMeta] = {}
    imagenes: dict[str, str] = {}  # escena ("01") -> huella de esa imagen
    origen: dict[
        str, Literal["generado", "manual", "fijado"]
    ] = {}  # pieza -> origen; ausente = generado
    prompt_guion: str = ""  # hash del prompt usado, para comparar versiones
    coste_total_usd: float = 0.0


def palabras(texto: str) -> int:
    return len(texto.split())


def errores_de_guion(g: Guion, r: "GuionCfg") -> list[str]:
    """Reglas del guion. Los mensajes se devuelven tal cual al LLM en los reintentos."""
    e: list[str] = []
    total = palabras(g.texto)
    if not r.palabras_min <= total <= r.palabras_max:
        e.append(
            f"tienes {total} palabras en total, debe haber entre {r.palabras_min} y {r.palabras_max}"
        )
    n = len(g.escenas)
    if not r.escenas_min <= n <= r.escenas_max:
        e.append(f"tienes {n} escenas, debe haber entre {r.escenas_min} y {r.escenas_max}")
    if g.gancho.strip() != g.escenas[0].texto.strip():
        e.append("el gancho debe ser identico a escenas[0].texto")
    for i, esc in enumerate(g.escenas):
        n_pal = palabras(esc.texto)
        if i == 0:
            if n_pal > r.palabras_gancho_max:
                e.append(
                    f"el gancho (escena 1) tiene {n_pal} palabras, el maximo es {r.palabras_gancho_max}"
                )
        elif not r.palabras_escena_min <= n_pal <= r.palabras_escena_max:
            e.append(
                f"la escena {i + 1} tiene {n_pal} palabras, debe tener entre "
                f"{r.palabras_escena_min} y {r.palabras_escena_max}"
            )
    return e
