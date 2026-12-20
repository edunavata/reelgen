"""Reproduce el reel de Dani con Piper local, medios procedurales y proveedores simulados."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import tomli_w

from reelgen import pipeline
from reelgen.artefactos import escribir_atomico, sha
from reelgen.config import Secretos, cargar
from reelgen.ffmpeg import duracion
from reelgen.modelos import Guion, Meta, errores_de_guion
from reelgen.pasos.voz import TIEMPOS

RAIZ = Path(__file__).resolve().parents[1]
DEMO = RAIZ / "videos/demos-visuales"
DATOS = RAIZ / "scripts/demos"


def dibujar_gimnasio(destino: Path) -> None:
    """Fondo local de un gimnasio. Perspectiva, material y luz grabados en un PNG."""
    ancho, alto = 1080, 1920
    y, x = np.indices((alto, ancho), dtype=np.float32)
    luz = np.exp(-(((x - 340) / 610) ** 2) - ((y - 630) / 740) ** 2)
    ruido = np.random.default_rng(42).normal(0, 1.8, (alto, ancho))
    base = np.stack((35 + luz * 43, 26 + luz * 53, 26 + luz * 30), axis=-1)
    im = np.clip(base + ruido[..., None], 0, 255).astype(np.uint8)
    cv2.fillConvexPoly(
        im, np.array([(0, 1180), (1080, 958), (1080, 1920), (0, 1920)]), (50, 37, 45)
    )
    for j in range(10):
        cv2.line(im, (520, 1080), (j * 260 - 550, 1920), (69, 54, 59), 4, cv2.LINE_AA)
    for j in range(6):
        cv2.line(
            im, (28, 1180 + 34 * j * j), (1060, 975 + 34 * j * j), (64, 53, 60), 3, cv2.LINE_AA
        )
    # Ventanales, barra de entrenamiento y discos. El hueco derecho admite un clip insertado.
    cv2.rectangle(im, (110, 475), (650, 914), (106, 122, 91), -1)
    cv2.rectangle(im, (123, 487), (637, 899), (150, 164, 119), 9)
    cv2.line(im, (375, 482), (375, 907), (85, 109, 109), 12, cv2.LINE_AA)
    cv2.line(im, (122, 700), (637, 700), (85, 109, 109), 12, cv2.LINE_AA)
    cv2.ellipse(im, (386, 1120), (305, 62), -11, 0, 360, (33, 25, 30), -1, cv2.LINE_AA)
    cv2.line(im, (176, 875), (655, 1030), (200, 190, 170), 29, cv2.LINE_AA)
    for eje, radios in (((195, 875), (81, 132)), ((593, 1000), (99, 158))):
        cv2.ellipse(im, eje, radios, -21, 0, 360, (41, 28, 45), -1, cv2.LINE_AA)
        cv2.ellipse(
            im, eje, (radios[0] - 13, radios[1] - 13), -21, 0, 360, (111, 58, 108), 12, cv2.LINE_AA
        )
        cv2.ellipse(im, eje, (22, 38), -21, 0, 360, (143, 141, 171), -1, cv2.LINE_AA)
    cv2.imwrite(str(destino), im)


def ejecutar(*args: str) -> None:
    subprocess.run(args, cwd=RAIZ, stdin=subprocess.DEVNULL, check=True)


def voz_local(carpeta: Path, modelo: Path) -> None:
    ejecutar(
        "uv", "run", "--no-project", "--python", "3.13", "--with", "piper-tts[alignment]==1.9.2",
        "python", str(DATOS / "voz_piper.py"), str(carpeta), str(modelo),
    )  # fmt: skip
    wav = carpeta / ".voz.wav"
    mp3 = carpeta / "voz.mp3"
    ritmo = duracion(wav) / 30.0
    ejecutar(
        "ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", f"atempo={ritmo:.8f}",
        "-c:a", "libmp3lame", "-q:a", "2", str(mp3),
    )  # fmt: skip
    palabras = json.loads((carpeta / ".alineacion-demo.json").read_text())
    for p in palabras:
        p["ini"] = round(p["ini"] / ritmo, 3)
        p["fin"] = round(p["fin"] / ritmo, 3)
    escribir_atomico(carpeta / TIEMPOS, json.dumps(
        {"voz": sha(mp3.read_bytes()), "palabras": palabras}, ensure_ascii=False
    ))  # fmt: skip


def main() -> None:
    carpeta = (Path(sys.argv[1]) if len(sys.argv) > 1 else DEMO / "dani").resolve()
    carpeta.mkdir(parents=True, exist_ok=True)
    recursos = carpeta / "recursos"
    recursos.mkdir(exist_ok=True)
    guion = Guion.model_validate_json((DATOS / "dani.json").read_text())
    if errores := errores_de_guion(guion):
        raise ValueError(errores)
    escribir_atomico(carpeta / "guion.json", guion.model_dump_json(indent=2))
    escribir_atomico(carpeta / "idea.txt", "Dani empieza la dieta el lunes.\n")
    opciones = {
        "guion": {"proveedor": "fake", "visual": "local"},
        "voz": {"proveedor": "fake"},
        "subtitulos": {
            "proveedor": "fake",
            "tamano": 71,
            "combinar_ms": 720,
            "color_activo": "FFD168",
        },
        "imagenes": {"proveedor": "fake"},
        "animacion": {"proveedor": "fake"},
        "montaje": {"vol_musica": 0.10, "vol_whoosh": 0.08},
        "cli": {"abrir_al_terminar": False},
    }
    escribir_atomico(carpeta / "config.toml", tomli_w.dumps(opciones))
    dibujar_gimnasio(recursos / "gimnasio.png")
    ejecutar(
        "ffmpeg", "-y", "-v", "error", "-ss", "7.4", "-i", str(DEMO / "motion-3d.mp4"), "-t", "1.5",
        "-vf", "crop=482:674:119:235", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(recursos / "mancuerna.mp4"),
    )  # fmt: skip
    musica = RAIZ / "assets/musica/funny_1.mp3"
    if musica.exists():
        shutil.copyfile(musica, carpeta / "musica.mp3")
    voz_local(carpeta, DEMO / "voz-local/es_ES-sharvard-medium.onnx")
    meta = Meta.leer(carpeta)
    meta.origen.update(guion="fijado", voz="manual")
    escribir_atomico(carpeta / "meta.json", meta.model_dump_json(indent=2))
    cfg = cargar(carpeta_video=carpeta).cfg
    ctx = pipeline.contexto(carpeta, cfg, Secretos(_env_file=None), False, False)
    pipeline.ejecutar(ctx)
    print(carpeta / "reel.mp4")


if __name__ == "__main__":
    main()
