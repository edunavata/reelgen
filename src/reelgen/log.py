"""Logging: consola legible con rich y `log.txt` por video."""

import logging
from pathlib import Path

from rich.logging import RichHandler

NOMBRE = "reelgen"


def configurar(carpeta: Path | None = None, verboso: bool = False) -> logging.Logger:
    log = logging.getLogger(NOMBRE)
    log.setLevel(logging.DEBUG)
    log.propagate = False
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    consola = RichHandler(show_path=False, markup=False, rich_tracebacks=False)
    consola.setLevel(logging.DEBUG if verboso else logging.INFO)
    consola.setFormatter(logging.Formatter("%(message)s", datefmt="[%X]"))
    log.addHandler(consola)
    if carpeta is not None:
        fichero = logging.FileHandler(carpeta / "log.txt", encoding="utf-8")
        fichero.setLevel(logging.DEBUG)
        fichero.setFormatter(
            logging.Formatter("%(asctime)s %(threadName)s %(levelname)s %(message)s")
        )
        log.addHandler(fichero)
    return log
