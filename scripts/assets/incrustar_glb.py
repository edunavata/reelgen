"""Incrusta las texturas externas de un .glb (p. ej. Textures/colormap.png de Kenney) en el binario.

Remotion empaqueta cada .glb como un único archivo, así que no puede resolver rutas relativas.
Uso: uv run python scripts/assets/incrustar_glb.py ORIGEN.glb DESTINO.glb
"""

import json
import struct
import sys
from pathlib import Path


def incrustar(origen: Path, destino: Path) -> None:
    datos = origen.read_bytes()
    magia, version, _ = struct.unpack_from("<4sII", datos, 0)
    if magia != b"glTF" or version != 2:
        raise ValueError(f"{origen} no es un glTF binario v2")
    largo_json, _ = struct.unpack_from("<I4s", datos, 12)
    gltf = json.loads(datos[20 : 20 + largo_json])
    resto = datos[20 + largo_json :]
    binario = b""
    if resto:
        largo_bin, tipo = struct.unpack_from("<I4s", resto, 0)
        if tipo != b"BIN\x00":
            raise ValueError("segundo bloque inesperado")
        binario = resto[8 : 8 + largo_bin]
    for imagen in gltf.get("images", []):
        uri = imagen.pop("uri", None)
        if uri is None or uri.startswith("data:"):
            continue
        png = (origen.parent / uri).read_bytes()
        binario += b"\x00" * (-len(binario) % 4)
        gltf.setdefault("bufferViews", []).append(
            {"buffer": 0, "byteOffset": len(binario), "byteLength": len(png)}
        )
        binario += png
        imagen["bufferView"] = len(gltf["bufferViews"]) - 1
        imagen["mimeType"] = "image/png"
    binario += b"\x00" * (-len(binario) % 4)
    gltf["buffers"] = [{"byteLength": len(binario)}]
    texto = json.dumps(gltf, separators=(",", ":")).encode()
    texto += b" " * (-len(texto) % 4)
    total = 12 + 8 + len(texto) + 8 + len(binario)
    destino.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(texto), b"JSON") + texto
        + struct.pack("<I4s", len(binario), b"BIN\x00") + binario
    )  # fmt: skip


if __name__ == "__main__":
    incrustar(Path(sys.argv[1]), Path(sys.argv[2]))
