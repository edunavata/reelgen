"""Reel de prueba de las piezas visuales sin gastar: guion fijado y proveedores falsos.

Uso: uv run python scripts/demo_piezas.py [carpeta] [demo]
demo: un guion de scripts/demos/ (negocio por defecto, ahorro).
"""

import sys
from pathlib import Path

import tomli_w

from reelgen import pipeline
from reelgen.artefactos import escribir_atomico
from reelgen.config import Secretos, cargar
from reelgen.modelos import Guion, Meta, errores_de_guion

RAIZ = Path(__file__).resolve().parents[1]


def main() -> None:
    demo = sys.argv[2] if len(sys.argv) > 2 else "negocio"
    carpeta = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "videos/demos-visuales" / demo
    ).resolve()
    carpeta.mkdir(parents=True, exist_ok=True)
    guion = Guion.model_validate_json((RAIZ / f"scripts/demos/{demo}.json").read_text())
    if errores := errores_de_guion(guion):
        raise ValueError(errores)
    escribir_atomico(carpeta / "guion.json", guion.model_dump_json(indent=2))
    escribir_atomico(carpeta / "idea.txt", f"{guion.titulo}.\n")
    opciones = {
        "guion": {"proveedor": "fake", "visual": "local"},
        "voz": {"proveedor": "fake"},
        "subtitulos": {"proveedor": "fake"},
        "imagenes": {"proveedor": "fake"},
        "animacion": {"proveedor": "fake"},
        "cli": {"abrir_al_terminar": False},
    }
    escribir_atomico(carpeta / "config.toml", tomli_w.dumps(opciones))
    meta = Meta.leer(carpeta)
    meta.origen.update(guion="fijado")
    escribir_atomico(carpeta / "meta.json", meta.model_dump_json(indent=2))
    cfg = cargar(carpeta_video=carpeta).cfg
    ctx = pipeline.contexto(carpeta, cfg, Secretos(_env_file=None), False, False)
    pipeline.ejecutar(ctx)
    print(carpeta / "reel.mp4")


if __name__ == "__main__":
    main()
