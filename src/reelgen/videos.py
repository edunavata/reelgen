"""Localizar un video: por defecto el ultimo creado. Orden: ruta existente, nombre exacto de
carpeta, fragmento del nombre (solo si es unico)."""

from pathlib import Path

from .config import raiz
from .errores import ConfigError


def listar(base: Path | None = None) -> list[Path]:
    """Carpetas de video (con idea.txt), de la mas antigua a la mas reciente."""
    base = base or raiz() / "videos"
    if not base.is_dir():
        return []
    carpetas = [c for c in base.iterdir() if (c / "idea.txt").is_file()]
    return sorted(carpetas, key=lambda c: ((c / "idea.txt").stat().st_mtime_ns, c.name))


def resolver(ref: str | None, base: Path | None = None) -> Path:
    if ref:
        ruta = Path(ref).expanduser()
        if ruta.is_dir() and (ruta / "idea.txt").is_file():
            return ruta
    todos = listar(base)
    if not ref:
        if not todos:
            raise ConfigError('No hay videos todavia: crea uno con reel "idea"')
        return todos[-1]
    exactos = [c for c in todos if c.name == ref]  # el nombre completo gana a un fragmento
    if exactos:
        return exactos[0]
    clave = ref.lower()
    coinciden = [c for c in todos if clave in c.name.lower()]
    if not coinciden:
        raise ConfigError(f"Ningun video coincide con '{ref}' (ni es una carpeta de video)")
    if len(coinciden) > 1:
        raise ConfigError(
            f"Varios videos coinciden con '{ref}': {', '.join(c.name for c in coinciden)}. "
            "Se mas especifico o pasa la ruta"
        )
    return coinciden[0]
