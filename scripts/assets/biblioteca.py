"""Monta la biblioteca de modelos 3D a partir de scripts/assets/biblioteca.toml.

Clona cada fuente (commit fijado) en una carpeta temporal, copia los modelos elegidos a
remotion/src/visual/tres/biblioteca/ como .glb autocontenidos y genera:

- remotion/src/visual/tres/biblioteca/catalogo.ts (y .json para Python): nombre -> url, grupo,
  animaciones, alto real.
- prompts/biblioteca.md: la lista que ve el LLM, agrupada y con las animaciones.

Uso: uv run python scripts/assets/biblioteca.py [--fuentes DIR]
(--fuentes reutiliza clones ya hechos: DIR/<fuente>.)
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MANIFIESTO = RAIZ / "scripts/assets/biblioteca.toml"
DESTINO = RAIZ / "remotion/src/visual/tres/biblioteca"
PROMPT = RAIZ / "prompts/biblioteca.md"

sys.path.insert(0, str(Path(__file__).parent))
from incrustar_glb import incrustar  # noqa: E402


def clonar(repo: str, commit: str, carpeta: Path) -> None:
    if carpeta.exists():
        return
    subprocess.run(["git", "clone", "-q", "--filter=blob:none", repo, str(carpeta)], check=True)
    if commit != "HEAD":
        subprocess.run(["git", "-C", str(carpeta), "checkout", "-q", commit], check=True)


def gltf_a_glb(origen: Path) -> bytes:
    """Empaqueta un .gltf con su .bin externo en un único .glb."""
    gltf = json.loads(origen.read_text())
    binario = b""
    for buffer in gltf.get("buffers", []):
        uri = buffer.pop("uri")
        binario += (origen.parent / uri).read_bytes()
    if len(gltf.get("buffers", [])) > 1:
        raise ValueError(f"{origen}: más de un buffer no soportado")
    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(binario)
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    binario += b"\0" * (-len(binario) % 4)
    cuerpo = struct.pack("<I4s", len(js), b"JSON") + js
    if binario:
        cuerpo += struct.pack("<I4s", len(binario), b"BIN\x00") + binario
    return struct.pack("<4sII", b"glTF", 2, 12 + len(cuerpo)) + cuerpo


def leer_json(glb: bytes) -> dict:
    largo = struct.unpack_from("<I", glb, 12)[0]
    return json.loads(glb[20 : 20 + largo])


def nombre_animacion(nombre: str) -> str:
    return nombre.split("|")[-1]


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--fuentes", type=Path)
    a = args.parse_args()
    manifiesto = tomllib.loads(MANIFIESTO.read_text())
    temporal = a.fuentes or Path(tempfile.mkdtemp(prefix="biblioteca-"))
    DESTINO.mkdir(parents=True, exist_ok=True)
    for viejo in DESTINO.glob("*.glb"):
        viejo.unlink()

    entradas: list[dict] = []
    for grupo, datos in manifiesto["grupos"].items():
        fuente = manifiesto["fuentes"][datos["fuente"]]
        carpeta = temporal / datos["fuente"]
        clonar(fuente["repo"], fuente["commit"], carpeta)
        for nombre, (ruta, metros) in datos["modelos"].items():
            origen = carpeta / fuente["base"] / ruta
            destino = DESTINO / f"{nombre}.glb"
            if origen.suffix == ".gltf":
                destino.write_bytes(gltf_a_glb(origen))
            else:
                incrustar(origen, destino)
            gltf = leer_json(destino.read_bytes())
            animaciones = sorted({nombre_animacion(x["name"]) for x in gltf.get("animations", [])})
            entradas.append(
                {
                    "nombre": nombre,
                    "grupo": grupo,
                    "animaciones": animaciones,
                    "metros": metros,
                    "kb": destino.stat().st_size // 1024,
                }
            )

    escribir_catalogo(entradas)
    escribir_prompt(manifiesto, entradas)
    escribir_licencia(manifiesto)
    total = sum(e["kb"] for e in entradas)
    print(f"{len(entradas)} modelos, {total / 1024:.1f} MB en {DESTINO.relative_to(RAIZ)}")


def ident(nombre: str) -> str:
    return "m_" + re.sub(r"\W", "_", nombre)


def escribir_catalogo(entradas: list[dict]) -> None:
    lineas = ["// Generado por scripts/assets/biblioteca.py. No editar a mano.", ""]
    lineas += [f'import {ident(e["nombre"])} from "./{e["nombre"]}.glb";' for e in entradas]
    lineas += [
        "",
        "export type EntradaBiblioteca = {",
        "  url: string;",
        "  grupo: string;",
        "  animaciones: readonly string[];",
        "  metros: number; // alto real aproximado",
        "};",
        "",
        "export const BIBLIOTECA: Record<string, EntradaBiblioteca> = {",
    ]
    for e in entradas:
        anim = json.dumps(e["animaciones"], ensure_ascii=False)
        lineas.append(
            f'  {e["nombre"]}: {{ url: {ident(e["nombre"])}, grupo: "{e["grupo"]}", animaciones: {anim}, metros: {e["metros"]} }},'
        )
    lineas += ["};", ""]
    (DESTINO / "catalogo.ts").write_text("\n".join(lineas))
    # La misma lista para Python (validación del guion).
    datos = [{k: e[k] for k in ("nombre", "grupo", "animaciones", "metros")} for e in entradas]
    (DESTINO / "catalogo.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n")


def escribir_prompt(manifiesto: dict, entradas: list[dict]) -> None:
    lineas = [
        "<!-- Generado por scripts/assets/biblioteca.py. No editar a mano. -->",
        "Modelos 3D disponibles (usa el nombre exacto en `objetos3d`):",
        "",
    ]
    for grupo, datos in manifiesto["grupos"].items():
        nombres = [e for e in entradas if e["grupo"] == grupo]
        lineas.append(
            f"- {grupo} ({datos['descripcion']}): " + ", ".join(e["nombre"] for e in nombres)
        )
    animados = [e for e in entradas if e["animaciones"]]
    if animados:
        lineas += ["", "Animaciones (campo `accion`, el nombre exacto):"]
        vistas: dict[tuple[str, ...], list[str]] = {}
        for e in animados:
            vistas.setdefault(tuple(e["animaciones"]), []).append(e["nombre"])
        for anims, nombres in vistas.items():
            lineas.append(f"- {', '.join(nombres)}: {', '.join(anims)}")
    PROMPT.write_text("\n".join(lineas) + "\n")


def escribir_licencia(manifiesto: dict) -> None:
    lineas = ["# Biblioteca de modelos", "", "Generada por `scripts/assets/biblioteca.py`.", ""]
    for nombre, f in manifiesto["fuentes"].items():
        lineas.append(f"- `{nombre}`: {f['repo']} ({f['commit']}). {f['licencia']}")
    (DESTINO / "LICENCIA.md").write_text("\n".join(lineas) + "\n")


if __name__ == "__main__":
    main()
