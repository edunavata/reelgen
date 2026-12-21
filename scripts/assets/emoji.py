"""Genera el índice de Fluent Emoji 3D (Microsoft, MIT) que usa la pieza `emoji`.

Las imágenes no se copian al repo: Remotion las carga de raw.githubusercontent.com en el commit
fijado. El índice asocia cada emoji (el carácter) con su PNG 3D.

Uso: uv run python scripts/assets/emoji.py [--fuente DIR]   (DIR: clon de microsoft/fluentui-emoji)
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

REPO = "https://github.com/microsoft/fluentui-emoji"
RAIZ = Path(__file__).resolve().parents[2]
DESTINO = RAIZ / "remotion/src/visual/emoji/indice.json"


def normalizar(glifo: str) -> str:
    return glifo.replace("\ufe0f", "")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--fuente", type=Path)
    args = a.parse_args()
    fuente = args.fuente
    if fuente is None:
        fuente = Path(tempfile.mkdtemp()) / "fe"
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--depth",
                "1",
                "--filter=blob:none",
                "--no-checkout",
                REPO,
                str(fuente),
            ],
            check=True,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(fuente),
                "sparse-checkout",
                "set",
                "--no-cone",
                "/assets/*/metadata.json",
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(fuente), "checkout", "-q", "HEAD"], check=True)
    commit = subprocess.run(
        ["git", "-C", str(fuente), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    rutas = subprocess.run(
        ["git", "-C", str(fuente), "ls-tree", "-r", "--name-only", "HEAD", "assets"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    pngs: dict[str, str] = {}
    for r in rutas:
        partes = r.split("/")
        if r.endswith(".png") and "3D" in partes and ("Default" in partes or len(partes) == 4):
            pngs[partes[1]] = r
    indice: dict[str, str] = {}
    for meta in sorted((fuente / "assets").glob("*/metadata.json")):
        carpeta = meta.parent.name
        if carpeta in pngs:
            indice[normalizar(json.loads(meta.read_text())["glyph"])] = pngs[carpeta]
    DESTINO.write_text(
        json.dumps({"commit": commit, "emoji": indice}, ensure_ascii=False, separators=(",", ":"))
    )
    print(f"{len(indice)} emoji en {DESTINO.relative_to(RAIZ)} (commit {commit[:7]})")


if __name__ == "__main__":
    main()
