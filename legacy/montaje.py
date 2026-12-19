"""Monta el reel final: imagenes con zoom lento + voz + subtitulos quemados (+ musica opcional).

Necesita en out/: voz.mp3, palabras.json, subs.ass, img_01.* ... img_NN.*
Opcional: out/musica.mp3 (se mezcla bajita de fondo)

Uso:
    python3 pipeline/montaje.py
Resultado: out/reel.mp4 (1080x1920, 30 fps, H.264 + AAC)
"""
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OUT = RAIZ / "out"
GUION = RAIZ / "pipeline" / "guion.json"
FPS = 30
ZOOM = 0.12          # cuanto se acerca/aleja cada plano (12 %)
VOL_MUSICA = 0.12


def duracion(ruta: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
        capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def inicios_de_escena(escenas, palabras):
    """Cada escena empieza cuando Whisper oye su primera palabra.
    Como Whisper puede partir o juntar palabras distinto que el guion,
    mapeamos por proporcion: palabra k del guion -> palabra k*Nw/Ns de Whisper."""
    n_guion = sum(len(e["texto"].split()) for e in escenas)
    n_whisper = len(palabras)
    inicios, k = [], 0
    for e in escenas:
        j = min(round(k * n_whisper / n_guion), n_whisper - 1)
        inicios.append(palabras[j]["ini"])
        k += len(e["texto"].split())
    inicios[0] = 0.0
    return inicios


def main():
    guion = json.loads(GUION.read_text())
    escenas = guion["escenas"]
    palabras = json.loads((OUT / "palabras.json").read_text())
    voz = OUT / "voz.mp3"
    total = duracion(voz) + 0.5

    imagenes = []
    for i in range(1, len(escenas) + 1):
        f = sorted(OUT.glob(f"img_{i:02d}.*"))
        if not f:
            sys.exit(f"Falta la imagen de la escena {i} (out/img_{i:02d}.png)")
        imagenes.append(f[0])

    inicios = inicios_de_escena(escenas, palabras)
    finales = inicios[1:] + [total]

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-stats"]
    for img in imagenes:
        cmd += ["-i", img.name]
    cmd += ["-i", "voz.mp3"]
    musica = OUT / "musica.mp3"
    if musica.exists():
        cmd += ["-stream_loop", "-1", "-i", "musica.mp3"]

    filtros, etiquetas = [], []
    for i, (ini, fin) in enumerate(zip(inicios, finales)):
        frames = max(1, round((fin - ini) * FPS))
        # planos pares acercan, impares alejan: da sensacion de movimiento continuo
        z = f"1+{ZOOM}*on/{frames}" if i % 2 == 0 else f"{1 + ZOOM}-{ZOOM}*on/{frames}"
        filtros.append(
            f"[{i}:v]scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps={FPS},"
            f"setsar=1[v{i}]")
        etiquetas.append(f"[v{i}]")
    n = len(imagenes)
    filtros.append(f"{''.join(etiquetas)}concat=n={n}:v=1:a=0,subtitles=subs.ass,format=yuv420p[vout]")

    a_voz = f"[{n}:a]loudnorm=I=-14:TP=-1.5:LRA=11[voz]"
    if musica.exists():
        filtros.append(a_voz)
        filtros.append(f"[{n + 1}:a]volume={VOL_MUSICA}[mus]")
        filtros.append("[voz][mus]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        filtros.append(f"[{n}:a]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")

    cmd += ["-filter_complex", ";".join(filtros), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-t", f"{total:.2f}", "-movflags", "+faststart", "reel.mp4"]

    print("Escenas:")
    for i, (ini, fin) in enumerate(zip(inicios, finales), start=1):
        print(f"  {i:02d}  {ini:6.2f}s -> {fin:6.2f}s  ({fin - ini:4.1f}s)")
    subprocess.run(cmd, cwd=OUT, check=True)
    print("Listo:", OUT / "reel.mp4")


if __name__ == "__main__":
    main()
