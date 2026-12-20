"""Piezas de un video (guion, voz, imagen:N, musica) y su origen: generado, manual o fijado."""

import json
import re
from pathlib import Path

from . import ritmo
from .artefactos import escribir_atomico, ficheros
from .errores import ConfigError
from .ffmpeg import correr, duracion, fotogramas
from .modelos import Edicion, Guion, Meta

PIEZA_RE = re.compile(r"^(storyboard|guion|personaje|voz|edicion|profundidad|musica|imagen:(\d+))$")
PASOS = (
    "storyboard", "guion", "personaje", "voz", "subtitulos", "edicion", "imagenes",
    "profundidad", "montaje",
)  # fmt: skip
# piezas con un paso propio; las imagenes se gestionan por escena
GENERABLES = ("storyboard", "guion", "personaje", "voz", "edicion", "profundidad")


def parsear(texto: str, *, admitir_pasos: bool = False) -> str:
    """Normaliza el nombre de una pieza (`imagen:05` -> `imagen:5`) o falla con la lista valida."""
    t = texto.strip().lower()
    if admitir_pasos and t in PASOS:
        return t
    m = PIEZA_RE.match(t)
    if not m:
        validas = "storyboard, guion, personaje, voz, edicion, profundidad, imagen:N, musica" + (
            ", " + ", ".join(p for p in PASOS if p not in GENERABLES) if admitir_pasos else ""
        )
        raise ConfigError(f"Pieza '{texto}' desconocida. Piezas: {validas}")
    if m.group(2):
        n = int(m.group(2))
        if n < 1:
            raise ConfigError("Las imagenes se numeran desde 1: imagen:1")
        return f"imagen:{n}"
    return t


def es_pieza(texto: str, *, admitir_pasos: bool = False) -> bool:
    t = texto.strip().lower()
    return bool(PIEZA_RE.match(t)) or (admitir_pasos and t in PASOS)


def origen(meta: Meta, pieza: str) -> str:
    return meta.origen.get(pieza, "generado")


def num_imagen(pieza: str) -> int:
    return int(pieza.split(":")[1])


def ficheros_de(carpeta: Path, pieza: str) -> list[Path]:
    if pieza in ("guion", "storyboard"):
        return ficheros(carpeta, f"{pieza}.json")
    if pieza == "personaje":
        return ficheros(carpeta, "personaje.*")
    if pieza == "voz":
        return ficheros(carpeta, "voz.mp3")
    if pieza == "musica":
        return ficheros(carpeta, "musica.mp3")
    if pieza == "edicion":
        return ficheros(carpeta, "edicion.json")
    if pieza == "profundidad":
        return ficheros(carpeta, "profundidad_*.png")
    return ficheros(carpeta, f"img_{num_imagen(pieza):02d}.*")


def _exigir_archivo(archivo: Path) -> Path:
    archivo = archivo.expanduser().resolve()  # ffmpeg corre en otra carpeta: ruta absoluta siempre
    if not archivo.is_file():
        raise ConfigError(f"No existe el fichero: {archivo}")
    return archivo


def convertir_audio(archivo: Path, destino: Path) -> None:
    """Cualquier audio que lea ffmpeg -> mp3, de forma atomica."""
    archivo = _exigir_archivo(archivo)
    tmp = destino.with_name(f".{destino.stem}.tmp.mp3")
    cmd = ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", str(archivo)]
    correr(
        [*cmd, "-vn", "-map_metadata", "-1", "-c:a", "libmp3lame", "-b:a", "192k", str(tmp)],
        destino.parent,
    )
    tmp.replace(destino)


def convertir_imagen(archivo: Path, destino: Path, aspecto: str = "9:16") -> None:
    """Imagen -> PNG recortada (centrada, sin reescalar) a la proporcion de los reels."""
    archivo = _exigir_archivo(archivo)
    if (n := fotogramas(archivo)) > 1:  # el montaje solo usa imagenes fijas
        raise ConfigError(f"{archivo.name} es animada ({n} fotogramas): usa una imagen fija")
    w, h = (int(x) for x in aspecto.split(":"))
    tmp = destino.with_name(f".{destino.stem}.tmp.png")
    vf = f"crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})'"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(archivo),
        "-vf",
        vf,
    ]
    correr([*cmd, "-frames:v", "1", "-update", "1", str(tmp)], destino.parent)
    tmp.replace(destino)


def guardar_edicion(carpeta: Path, archivo: Path) -> None:
    """Valida el JSON del usuario (esquema y palabras existentes) y lo copia como edicion.json."""
    archivo = _exigir_archivo(archivo)
    try:
        ed = Edicion.model_validate_json(archivo.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        raise ConfigError(f"{archivo} no es una edicion valida: {e}") from e
    if (carpeta / "palabras.json").exists():
        n = len(json.loads((carpeta / "palabras.json").read_text(encoding="utf-8")))
        malas = [v.palabra for v in ed.eventos if v.palabra >= n]
        if malas:
            raise ConfigError(f"La edicion usa palabras que no existen (hay {n}): {malas}")
    escribir_atomico(carpeta / "edicion.json", ed.model_dump_json(indent=2))


def guardar_manual(
    carpeta: Path, meta: Meta, pieza: str, archivo: Path, aspecto: str = "9:16"
) -> None:
    """Copia/convierte el archivo del usuario dentro del video y marca la pieza como manual."""
    if pieza in ("guion", "storyboard"):
        raise ConfigError(
            f"El {pieza} no se sustituye con un archivo: editalo en {pieza}.json y usa "
            f"reel fijar {pieza}"
        )
    if pieza == "profundidad":
        raise ConfigError(
            "La profundidad es un mapa por imagen: sustituye profundidad_NN.png y usa "
            "reel fijar profundidad"
        )
    if pieza == "voz":
        convertir_audio(archivo, carpeta / "voz.mp3")
        if (carpeta / "guion.json").exists():  # ritmo de esta voz, por video
            gv = Guion.model_validate_json((carpeta / "guion.json").read_text(encoding="utf-8"))
            ritmo.registrar(
                ritmo.clave_manual(carpeta), len(gv.texto.split()) / duracion(carpeta / "voz.mp3")
            )
    elif pieza == "musica":
        convertir_audio(archivo, carpeta / "musica.mp3")
    elif pieza == "edicion":
        guardar_edicion(carpeta, archivo)
    elif pieza == "personaje":
        destino = carpeta / "personaje.png"
        convertir_imagen(archivo, destino, aspecto)
        for vieja in ficheros_de(carpeta, pieza):
            if vieja != destino:
                vieja.unlink()
    else:
        n = num_imagen(pieza)
        g = (
            Guion.model_validate_json((carpeta / "guion.json").read_text(encoding="utf-8"))
            if (carpeta / "guion.json").exists()
            else None
        )
        if g is None:
            raise ConfigError('Genera primero el guion: reel "idea" --hasta guion')
        if n > len(g.escenas):
            raise ConfigError(f"El guion tiene {len(g.escenas)} escenas: no existe {pieza}")
        destino = carpeta / f"img_{n:02d}.png"
        convertir_imagen(archivo, destino, aspecto)
        for vieja in ficheros_de(carpeta, pieza):
            if vieja != destino:
                vieja.unlink()
        meta.imagenes.pop(f"{n:02d}", None)
    meta.origen[pieza] = "manual"


def invalidar(carpeta: Path, meta: Meta, pieza: str) -> None:
    """Hace que el pipeline vuelva a generar la pieza (borra la huella con la que se dio por buena)."""
    if pieza in ("guion", "personaje", "voz", "edicion", "subtitulos", "montaje"):
        meta.pasos.pop(pieza, None)
    elif pieza == "storyboard":  # el guion sale de el: se reescribe (salvo si esta fijado)
        meta.pasos.pop(pieza, None)
        meta.pasos.pop("guion", None)
    elif pieza == "profundidad":
        meta.profundidad.clear()
        meta.pasos.pop(pieza, None)
    elif pieza == "imagenes":
        meta.imagenes.clear()
        meta.pasos.pop("imagenes", None)
    elif pieza == "musica":
        for f in ficheros_de(carpeta, "musica"):
            f.unlink()
    else:
        meta.imagenes.pop(f"{num_imagen(pieza):02d}", None)
        meta.pasos.pop("imagenes", None)


def fijar(carpeta: Path, meta: Meta, pieza: str) -> str:
    if pieza == "musica" or (pieza in PASOS and pieza not in GENERABLES):
        raise ConfigError(
            "Solo se pueden fijar storyboard, guion, personaje, voz, edicion, profundidad e imagen:N"
        )
    actual = origen(meta, pieza)
    if actual != "generado":
        return f"{pieza} ya es {actual}: no se toca"
    if not ficheros_de(carpeta, pieza):
        raise ConfigError(f"{pieza} todavia no existe: no hay nada que fijar")
    meta.origen[pieza] = "fijado"
    return f"{pieza} fijada"


def soltar(carpeta: Path, meta: Meta, pieza: str) -> str:
    actual = origen(meta, pieza)
    if pieza == "musica":
        invalidar(carpeta, meta, pieza)
        meta.origen.pop(pieza, None)
        return "musica quitada"
    if actual == "generado":
        return f"{pieza} ya es generado"
    meta.origen.pop(pieza, None)
    if actual == "manual":  # su contenido no es el que genero el pipeline: hay que regenerarlo
        invalidar(carpeta, meta, pieza)
        return f"{pieza} vuelve a generado: se regenerara"
    return f"{pieza} vuelve a generado"


def marcar_para_rehacer(carpeta: Path, meta: Meta, pieza: str) -> list[str]:
    """Prepara `rehacer`; devuelve las piezas no generadas que se perderian (para confirmar)."""
    if pieza == "musica":
        raise ConfigError(
            "La musica no se genera: usa reel usar musica <archivo> o reel soltar musica"
        )
    if pieza == "imagenes":  # todas las generadas; las fijadas/manuales no se tocan
        n = len(
            Guion.model_validate_json((carpeta / "guion.json").read_text(encoding="utf-8")).escenas
        )
        for i in range(1, n + 1):
            if origen(meta, f"imagen:{i}") == "generado":
                meta.imagenes.pop(f"{i:02d}", None)
        meta.pasos.pop("imagenes", None)
        return []
    perdidas = [pieza] if origen(meta, pieza) != "generado" else []
    meta.origen.pop(pieza, None)
    invalidar(carpeta, meta, pieza)
    return perdidas
