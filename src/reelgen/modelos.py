"""Modelos pydantic del dominio y validacion de las reglas del guion."""

import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .config import GuionCfg


class Escena(BaseModel):
    texto: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    enfasis: list[str] = []  # 1-2 palabras clave, literalmente en `texto`
    emocion: str = ""  # etiqueta de voz para eleven_v3 (excited, sarcastic...), sin corchetes


class Guion(BaseModel):
    titulo: str = Field(min_length=1)
    gancho: str = Field(min_length=1)
    estilo: str = Field(min_length=1)
    escenas: list[Escena] = Field(min_length=1)
    descripcion: str | None = None
    hashtags: list[str] = []
    aviso: str | None = None
    titular: str = ""  # 2-5 palabras para la pantalla durante el gancho
    reenganche: int = 0  # escena (desde 1) hacia la mitad con el re-enganche

    @property
    def texto(self) -> str:
        return " ".join(e.texto for e in self.escenas)


class Palabra(BaseModel):
    w: str
    ini: float
    fin: float
    enfasis: bool = False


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
    profundidad: dict[str, str] = {}  # escena ("01") -> huella de su mapa de profundidad
    origen: dict[
        str, Literal["generado", "manual", "fijado"]
    ] = {}  # pieza -> origen; ausente = generado
    prompt_guion: str = ""  # hash del prompt usado, para comparar versiones
    coste_total_usd: float = 0.0


def palabras(texto: str) -> int:
    return len(texto.split())


def token(w: str) -> str:
    """Palabra sin puntuacion y en minusculas (conserva las tildes)."""
    return "".join(c for c in w.lower() if c.isalnum())


def rango_reenganche(n_escenas: int) -> tuple[int, int]:
    """Escenas (desde 1) que cuentan como 'hacia la mitad': entre el 30 % y el 70 % del reel."""
    validas = [i for i in range(1, n_escenas + 1) if 0.3 <= (i - 1) / n_escenas <= 0.7]
    return validas[0], validas[-1]


def indices_de_escena(textos: list[str], n_palabras: int) -> list[int]:
    """Indice (en palabras.json) de la primera palabra de cada escena.

    Si el texto no coincide palabra a palabra con la transcripcion, se mapea por proporcion.
    """
    total = sum(palabras(t) for t in textos)
    out, k = [], 0
    for t in textos:
        out.append(min(round(k * n_palabras / total), n_palabras - 1))
        k += palabras(t)
    out[0] = 0
    return out


MOVIMIENTOS = ("zoom_in", "zoom_out", "pan_izq", "pan_der", "pan_arriba", "fijo")


class EscenaEdicion(BaseModel):
    escena: int  # desde 1
    movimiento: Literal["zoom_in", "zoom_out", "pan_izq", "pan_der", "pan_arriba", "fijo"]
    intensidad: Literal["suave", "media"] = "suave"


class Evento(BaseModel):
    tipo: Literal["golpe_zoom", "pop", "whoosh", "transicion"]
    palabra: int = Field(ge=0)  # indice en palabras.json
    motivo: str = Field(min_length=5)  # obligatorio: cada efecto tiene intencion


class EleccionMusica(BaseModel):
    archivo: str = Field(min_length=1)  # nombre en assets/musica/ (una cancion del catalogo)
    motivo: str = Field(min_length=5)


class Edicion(BaseModel):
    """Contenido de `edicion.json`: movimiento por escena, efectos anclados a palabras y, si hay
    catalogo de musica, la cancion elegida para el tono del guion."""

    escenas: list[EscenaEdicion]
    eventos: list[Evento] = []
    musica: EleccionMusica | None = None


class Personaje(BaseModel):
    nombre: str = Field(min_length=1)
    descripcion: str = Field(min_length=10)  # en ingles: aspecto, ropa y rasgos fijos


class Escenario(BaseModel):
    id: str = Field(min_length=1)
    descripcion: str = Field(min_length=10)  # en ingles


class PlanEscena(BaseModel):
    que_pasa: str = Field(min_length=1)
    que_se_ve: str = Field(min_length=1)  # en ingles
    escenario: str = ""  # id de `escenarios`; "" si no es ninguno recurrente
    personaje: bool = False  # sale el protagonista
    plano: Literal["general", "medio", "primer_plano", "detalle"]
    camara: Literal["push_in", "pull_out", "pan_lateral", "estatico"]
    motivo: str = Field(min_length=3)  # por que esa camara
    parallax: bool = False


class Storyboard(BaseModel):
    """Contenido de `storyboard.json`: ficha visual comun y plan de cada escena."""

    premisa: str = ""
    personaje: Personaje | None = None
    escenarios: list[Escenario] = []
    estilo: str = Field(min_length=1)
    escenas: list[PlanEscena] = Field(min_length=1)


def errores_de_storyboard(sb: Storyboard, r: "GuionCfg") -> list[str]:
    e: list[str] = []
    n = len(sb.escenas)
    if not r.escenas_min <= n <= r.escenas_max:
        e.append(f"tienes {n} escenas, debe haber entre {r.escenas_min} y {r.escenas_max}")
    ids = {x.id for x in sb.escenarios}
    for i, p in enumerate(sb.escenas, 1):
        if p.escenario and p.escenario not in ids:
            e.append(
                f"la escena {i} usa el escenario {p.escenario!r}, que no esta en {sorted(ids)}"
            )
        if p.personaje and sb.personaje is None:
            e.append(f"la escena {i} tiene personaje pero no hay ficha de `personaje`")
        if p.parallax and p.plano == "detalle":
            e.append(f"la escena {i} es un plano detalle: el parallax no funciona ahi")
        if p.parallax and p.camara == "estatico":
            e.append(
                f"la escena {i} es estatica: el parallax solo se ve con la camara en movimiento"
            )
    return e


def errores_de_guion(
    g: Guion, r: "GuionCfg", wps: float | None = None, n_escenas: int | None = None
) -> list[str]:
    """Reglas del guion. Los mensajes se devuelven tal cual al LLM en los reintentos.

    `n_escenas`: las que fija el storyboard (en vez del rango de la config)."""
    e: list[str] = []
    lo, hi = r.limites_palabras(wps)
    total = palabras(g.texto)
    if not lo <= total <= hi:
        e.append(f"tienes {total} palabras en total, debe haber entre {lo} y {hi}")
    n = len(g.escenas)
    if n_escenas is not None:
        if n != n_escenas:
            e.append(f"tienes {n} escenas y el storyboard tiene {n_escenas}: una por cada plan")
    elif not r.escenas_min <= n <= r.escenas_max:
        e.append(f"tienes {n} escenas, debe haber entre {r.escenas_min} y {r.escenas_max}")
    if g.gancho.strip() != g.escenas[0].texto.strip():
        e.append("el gancho debe ser identico a escenas[0].texto")
    if not 2 <= palabras(g.titular) <= 5:
        e.append(f"el titular tiene {palabras(g.titular)} palabras, debe tener entre 2 y 5")
    if n >= 3:
        a, b = rango_reenganche(n)
        if not a <= g.reenganche <= b:
            e.append(
                f"reenganche es {g.reenganche}: debe ser el numero (desde 1) de una escena hacia la "
                f'mitad, entre la {a} y la {b}, con un re-enganche ("pero espera...")'
            )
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
        if not 1 <= len(esc.enfasis) <= 2:
            e.append(
                f"la escena {i + 1} tiene {len(esc.enfasis)} palabras de enfasis, debe tener 1 o 2"
            )
        if re.search(r"[()\[\]<>{}]", esc.texto):
            e.append(
                f"la escena {i + 1} tiene parentesis, corchetes o llaves: se escribe para el oido, "
                "sin incisos (la emocion de la voz va en `emocion`)"
            )
        en_texto = {token(w) for w in esc.texto.split()}
        for p in esc.enfasis:
            if len(p.split()) != 1 or token(p) not in en_texto:
                e.append(
                    f"el enfasis '{p}' de la escena {i + 1} debe ser UNA palabra que aparezca literalmente en su texto"
                )
    return e
