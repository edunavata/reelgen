"""Modelos pydantic del dominio: guion, palabras, revision y meta."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from .visual import Visual


class Frase(BaseModel):
    """Una frase narrada y la imagen que la acompana (un plano)."""

    texto: str = Field(min_length=1)
    imagen: str = ""  # en ingles: lo que se ve, si se necesita generar
    personaje: bool = False  # sale el protagonista (se manda su retrato de referencia)
    lugar: str = ""  # id corto del sitio; la imagen anterior del mismo lugar va de referencia
    animacion: str | None = None  # en ingles: la accion que se mueve; None = plano fijo
    visual: Visual | None = None

    @property
    def requiere_imagen(self) -> bool:
        return self.visual is None or self.visual.requiere_imagen

    @property
    def requiere_animacion(self) -> bool:
        return self.animacion is not None and (self.visual is None or self.visual.requiere_video)

    @model_validator(mode="after")
    def comprobar_imagen(self) -> Self:
        if self.requiere_imagen and not self.imagen:
            raise ValueError("la frase necesita un prompt de imagen")
        return self


class Guion(BaseModel):
    titulo: str = Field(min_length=1)
    titular: str = ""  # 2-5 palabras en pantalla durante la primera frase
    concepto: str = ""  # metafora visual del reel (modo visual): guia todas las tecnicas
    personaje: str | None = None  # en ingles: identidad fija del protagonista
    frases: list[Frase] = Field(min_length=1)
    clave: list[str] = []  # palabras literales con golpe de zoom
    musica: str = ""  # animo del catalogo de musica
    descripcion: str = ""
    hashtags: list[str] = []

    @property
    def texto(self) -> str:
        return " ".join(f.texto.strip() for f in self.frases)


def errores_de_guion(g: Guion) -> list[str]:
    """Lo minimo para que el reel se pueda montar. Los mensajes vuelven tal cual al LLM."""
    e: list[str] = []
    if not 3 <= len(g.frases) <= 14:
        e.append(f"tienes {len(g.frases)} frases, debe haber entre 3 y 14")
    if any(f.personaje and f.requiere_imagen for f in g.frases) and not (g.personaje or "").strip():
        e.append("hay frases con personaje pero falta la ficha `personaje`")
    for i, f in enumerate(g.frases, 1):
        if f.requiere_imagen and not f.imagen.strip():
            e.append(f"la frase {i} necesita un prompt de imagen")
        if f.visual and f.visual.requiere_video and not (f.animacion or "").strip():
            e.append(f"la frase {i} elige vídeo generativo pero falta la acción en animacion")
        if f.animacion is not None and not f.animacion.strip():
            e.append(f"la frase {i} tiene `animacion` vacia: escribe la accion o pon null")
    return e


class Palabra(BaseModel):
    w: str
    ini: float
    fin: float


class Rehacer(BaseModel):
    n: int = Field(ge=1)  # imagen (desde 1)
    motivo: str
    imagen: str = Field(min_length=1)  # prompt nuevo en ingles


class Revision(BaseModel):
    """Contenido de `revision.json`: lo que el LLM mando rehacer tras ver la hoja de imagenes.
    `prompts` guarda el prompt original de cada imagen rehecha: si el guion cambia esa frase,
    la correccion deja de aplicarse."""

    rehacer: list[Rehacer] = []
    prompts: dict[str, str] = {}  # "05" -> prompt original de la frase cuando se reviso
    titular: Literal["arriba", "medio", "abajo"] | None = None  # franja sin caras de la imagen 1
    titular_img: str = ""  # hash de la imagen 1 que vio la revision


class PasoMeta(BaseModel):
    huella: str
    version: int
    duracion_s: float = 0.0
    coste_usd: float = 0.0  # último importe real disponible o estimado; detalle en events.jsonl
    proveedor: str = ""


class Meta(BaseModel):
    """Contenido de `meta.json`: huellas, tiempos, costes y origen de las piezas."""

    pasos: dict[str, PasoMeta] = {}
    imagenes: dict[str, str] = {}  # escena ("01") -> huella de esa imagen
    visuales: dict[str, str] = {}  # escena -> huella del plano compuesto localmente
    animaciones: dict[str, str] = {}  # escena ("01") -> huella de su clip
    origen: dict[
        str, Literal["generado", "manual", "fijado"]
    ] = {}  # pieza -> origen; ausente = generado
    prompt_guion: str = ""  # hash del prompt usado, para comparar versiones
    coste_total_usd: float = 0.0  # saldo acumulado compatible con lectores anteriores

    @classmethod
    def leer(cls, carpeta: Path) -> Self:
        ruta = carpeta / "meta.json"
        return cls.model_validate_json(ruta.read_text(encoding="utf-8")) if ruta.exists() else cls()


def token(w: str) -> str:
    """Palabra sin puntuacion y en minusculas (conserva las tildes)."""
    return "".join(c for c in w.lower() if c.isalnum())
