"""Contrato declarativo compartido entre el guion y el catálogo de Remotion."""

from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .biblioteca import emoji_valido, modelos_3d
from .errores import ConfigError

Estrategia = Literal["estatica", "camara", "video", "procedural_2d", "procedural_3d", "hibrida"]
Paleta = Literal["crema", "tinta", "tomate", "lima"]
Corto = Annotated[str, Field(min_length=1, max_length=42)]
Items = Annotated[list[Corto], Field(min_length=1, max_length=5)]
Dias = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=5)]], Field(min_length=1, max_length=8)
]
Fraccion = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Declarativo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Tipografia(Declarativo):
    tipo: Literal["tipografia"]
    lineas: Annotated[list[Corto], Field(min_length=1, max_length=3)]
    etiqueta: Corto | None = None
    estilo: Literal["bloque", "impacto"] = "bloque"


class Contador(Declarativo):
    tipo: Literal["contador"]
    valor: int = Field(ge=-99999, le=99999)
    etiqueta: Corto
    unidad: Annotated[str, Field(max_length=8)] | None = None


class Dato(Declarativo):
    etiqueta: Corto
    valor: int = Field(ge=0, le=99999)


class Barras(Declarativo):
    tipo: Literal["barras"]
    datos: Annotated[list[Dato], Field(min_length=1, max_length=5)]


class Progreso(Declarativo):
    tipo: Literal["progreso"]
    valor: int = Field(ge=0, le=100)
    etiqueta: Corto


class Calendario(Declarativo):
    tipo: Literal["calendario"]
    dias: Dias
    etiqueta: Corto


class Lista(Declarativo):
    tipo: Literal["lista"]
    items: Items
    etiqueta: Corto | None = None
    marcadas: int | None = Field(default=None, ge=0, le=5)


class Sello(Declarativo):
    tipo: Literal["sello"]
    texto: Annotated[str, Field(min_length=1, max_length=18)]


class Recibo(Declarativo):
    tipo: Literal["recibo"]
    etiqueta: Corto
    items: Items
    total: Corto


class Pelota(Declarativo):
    """Juego "sigue la pelota": silueta de neón y pelotas que se cruzan. Ocupa toda la pantalla."""

    tipo: Literal["pelota"]
    senuelos: int = Field(default=2, ge=1, le=5)
    silueta: Literal["persona", "ninguna"] = "persona"
    rotulo: Corto = "SIGUE LA PELOTA ROJA"


class Pegatina(Declarativo):
    """Cartel tipo pegatina con borde blanco que entra con golpe. Para datos que conviene leer."""

    tipo: Literal["pegatina"]
    texto: Annotated[str, Field(min_length=1, max_length=28)]
    color: Literal["rojo", "azul", "amarillo", "verde", "blanco"] = "rojo"
    icono: Literal["check", "cruz"] | None = None
    giro: float = Field(default=-4, ge=-12, le=12)
    emoji: Annotated[str, Field(max_length=12)] | None = None

    @model_validator(mode="after")
    def comprobar_emoji(self) -> Self:
        if self.emoji and not emoji_valido(self.emoji):
            raise ValueError(f"emoji sin versión 3D disponible: {self.emoji}")
        return self


class Emoji(Declarativo):
    """Emoji 3D (Fluent Emoji) como icono o reacción; `lluvia` lo repite cayendo por toda la pantalla."""

    tipo: Literal["emoji"]
    emoji: Annotated[str, Field(min_length=1, max_length=12)]
    animacion: Literal["pop", "flota", "late", "gira", "lluvia"] = "pop"
    cantidad: int | None = Field(default=None, ge=4, le=30)

    @model_validator(mode="after")
    def comprobar_emoji(self) -> Self:
        if not emoji_valido(self.emoji):
            raise ValueError(f"emoji sin versión 3D disponible: {self.emoji}")
        return self


class Personaje2D(Declarativo):
    """Personaje plano 2D en SVG con pose y expresión; parpadea y mueve la boca si habla."""

    tipo: Literal["personaje2d"]
    pose: Literal["quieto", "saluda", "celebra", "piensa", "movil"] = "quieto"
    expresion: Literal["neutra", "feliz", "sorpresa", "triste", "enfado"] = "neutra"
    habla: bool = False
    pelo: Literal["corto", "largo", "rizado", "calvo"] = "corto"
    ropa: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#41507e"


class TresD(Declarativo):
    camara: Literal["orbita", "frontal", "detalle"] = "orbita"
    particulas: int = Field(default=0, ge=0, le=120)


class Calendario3D(TresD):
    tipo: Literal["calendario3d"]
    dias: Dias
    etiqueta: Corto


class Apilado3D(TresD):
    tipo: Literal["apilado3d"]
    cantidad: int = Field(ge=1, le=12)


class Objeto3D(TresD):
    tipo: Literal["objeto3d"]
    objeto: Literal["pizza", "mancuerna", "croqueta"]


class Torre3D(TresD):
    """Torre por pasos sobre una ciudad de neón. Una frase por paso: `actual` sube de 1 en 1."""

    tipo: Literal["torre3d"]
    pisos: int = Field(ge=2, le=10)
    actual: int = Field(ge=1, le=10)
    llegada: Fraccion = 0.12

    @model_validator(mode="after")
    def comprobar_actual(self) -> Self:
        if self.actual > self.pisos:
            raise ValueError("actual no puede superar pisos")
        return self


class Personaje3D(TresD):
    """Personaje 3D low-poly animado (modelo CC0 empaquetado), con expresión opcional."""

    tipo: Literal["personaje3d"]
    accion: Literal[
        "espera", "saluda", "baila", "si", "no", "pulgar", "salta", "anda", "corre", "golpe", "cae"
    ]
    expresion: Literal["sorpresa", "enfado", "tristeza"] | None = None


class Escenario3D(TresD):
    """Maqueta de barrio con modelos de Kenney (CC0), a pantalla completa, con robot opcional."""

    tipo: Literal["escenario3d"]
    escena: Literal["barrio", "barrio_noche"] = "barrio"
    accion: (
        Literal[
            "espera",
            "saluda",
            "baila",
            "si",
            "no",
            "pulgar",
            "salta",
            "anda",
            "corre",
            "golpe",
            "cae",
        ]
        | None
    ) = None


class ObjetoEscena(Declarativo):
    modelo: Annotated[str, Field(min_length=1, max_length=40)]
    accion: Annotated[str, Field(max_length=40)] | None = None
    tamano: Literal["grande", "mediano", "pequeno"] | None = None

    @model_validator(mode="after")
    def comprobar_modelo(self) -> Self:
        modelos = modelos_3d()
        if self.modelo not in modelos:
            raise ValueError(f"modelo no está en la biblioteca: {self.modelo}")
        if self.accion and self.accion not in modelos[self.modelo]:
            raise ValueError(f"{self.modelo} no tiene la animación {self.accion}")
        return self


class Objetos3D(TresD):
    """Composición con modelos de la biblioteca (prompts/biblioteca.md): protagonista y secundarios."""

    tipo: Literal["objetos3d"]
    objetos: list[ObjetoEscena] = Field(min_length=1, max_length=5)
    fondo: Literal["estudio", "noche", "exterior", "neon"] = "estudio"
    movimiento: Literal["orbita", "acercar", "cenital"] = "orbita"
    entrada: Literal["pop", "caer"] = "pop"
    escala: Literal["igual", "real"] = "igual"


class Particulas3D(TresD):
    tipo: Literal["particulas3d"]
    cantidad: int = Field(ge=1, le=120)


Grafico = Annotated[
    Tipografia | Contador | Barras | Progreso | Calendario | Lista | Sello | Recibo | Pelota
    | Pegatina | Personaje2D | Emoji
    | Calendario3D | Apilado3D | Objeto3D | Particulas3D | Torre3D | Personaje3D | Escenario3D
    | Objetos3D,
    Field(discriminator="tipo"),
]  # fmt: skip


class CapaVisual(Declarativo):
    grafico: Grafico
    posicion: Literal["arriba", "centro", "abajo", "fondo"] | None = None
    desde: Fraccion = 0.0
    hasta: Fraccion = 1.0

    @model_validator(mode="after")
    def comprobar_tramo(self) -> Self:
        if self.desde >= self.hasta:
            raise ValueError("el tramo de una capa debe tener desde < hasta")
        if isinstance(self.grafico, TresD):
            if self.posicion not in (None, "fondo"):
                raise ValueError("usa la posición fondo para el escenario 3D")
            self.posicion = "fondo"
        elif isinstance(self.grafico, Pelota) or (
            isinstance(self.grafico, Emoji) and self.grafico.animacion == "lluvia"
        ):
            self.posicion = "fondo"  # ocupan toda la pantalla
        elif self.posicion == "fondo":
            raise ValueError("la posición fondo está reservada a 3D, pelota y lluvia de emoji")
        return self


class RecursoVisual(Declarativo):
    tipo: Literal["imagen", "video"]
    archivo: str = Field(min_length=1, max_length=180)

    @model_validator(mode="after")
    def comprobar_ruta(self) -> Self:
        ruta = PurePosixPath(self.archivo)
        extensiones = (
            (".png", ".jpg", ".jpeg", ".webp") if self.tipo == "imagen" else (".mp4", ".webm")
        )
        if (
            ruta.is_absolute()
            or ruta.suffix.lower() not in extensiones
            or ".." in ruta.parts
            or "\\" in self.archivo
            or ":" in self.archivo
            or any(p.startswith(".") for p in ruta.parts)
        ):
            raise ValueError("el recurso debe ser una imagen o vídeo local dentro de la carpeta")
        return self

    def resolver(self, carpeta: Path) -> Path:
        ruta = carpeta / self.archivo
        if not ruta.resolve().is_relative_to(carpeta.resolve()) or not ruta.is_file():
            raise ConfigError(f"Recurso visual no disponible dentro del vídeo: {self.archivo}")
        return ruta


class Visual(Declarativo):
    estrategia: Estrategia
    intencion: Annotated[str, Field(max_length=20)] | None = None  # id de prompts/tecnicas.toml
    capas: list[CapaVisual] = Field(default_factory=list, max_length=6)
    paleta: Paleta = "crema"
    transicion: Literal["barrido", "destello"] | None = None
    medio: RecursoVisual | None = None
    inserto: RecursoVisual | None = None

    @model_validator(mode="after")
    def comprobar_estrategia(self) -> Self:
        modo = self.estrategia
        es_procedural = modo in ("procedural_2d", "procedural_3d")
        if es_procedural and self.medio:
            raise ValueError("usa hibrida para superponer gráficos a un recurso")
        if modo in ("estatica", "camara") and self.medio and self.medio.tipo != "imagen":
            raise ValueError("estatica y camara requieren una imagen")
        if modo == "video" and self.medio and self.medio.tipo != "video":
            raise ValueError("video requiere un vídeo local o una acción generativa")
        if self.inserto and modo != "hibrida":
            raise ValueError("solo hibrida admite un segundo recurso")
        if self.capas and not (es_procedural or modo == "hibrida"):
            raise ValueError("usa hibrida para añadir capas a la imagen o al vídeo")
        if (es_procedural or modo == "hibrida") and not self.capas:
            raise ValueError("la estrategia necesita al menos una capa procedural")
        graficos_3d = [c.grafico for c in self.capas if isinstance(c.grafico, TresD)]
        if (modo == "procedural_2d" and graficos_3d) or (
            modo == "procedural_3d" and not graficos_3d
        ):
            raise ValueError("las capas deben corresponder a la dimensión de la estrategia")
        if len(graficos_3d) > 1:
            raise ValueError("combina como máximo un escenario 3D con las capas 2D")
        return self

    @property
    def requiere_imagen(self) -> bool:
        return self.medio is None and self.estrategia in ("estatica", "camara", "video", "hibrida")

    @property
    def requiere_video(self) -> bool:
        return self.medio is None and self.estrategia == "video"


# Un cambio de contrato o de apariencia puede versionarse sin invalidar otros gráficos.
COMPONENTES: dict[str, tuple[int, str]] = {
    "tipografia": (1, "Tipo.tsx"),
    "contador": (1, "Datos.tsx"),
    "barras": (1, "Datos.tsx"),
    "progreso": (1, "Datos.tsx"),
    "calendario": (1, "Papel.tsx"),
    "lista": (2, "Papel.tsx"),
    "sello": (1, "Papel.tsx"),
    "recibo": (1, "Papel.tsx"),
    "calendario3d": (2, "tres/Modelos.tsx"),
    "apilado3d": (2, "tres/Modelos.tsx"),
    "objeto3d": (1, "tres/Modelos.tsx"),
    "particulas3d": (1, "tres/Grafico3D.tsx"),
    "torre3d": (1, "tres/Torre.tsx"),
    "pelota": (1, "Pelota.tsx"),
    "personaje3d": (2, "tres/Personaje3D.tsx"),
    "pegatina": (1, "Pegatina.tsx"),
    "personaje2d": (1, "Personaje2D.tsx"),
    "escenario3d": (1, "tres/Escenario3D.tsx"),
    "objetos3d": (1, "tres/Objetos3D.tsx"),
    "emoji": (1, "Emoji.tsx"),
}
