"""Sintetiza un guion por frases con Piper y guarda tiempos por fonema agrupados en palabras."""

import io
import json
import sys
import wave
from pathlib import Path

from piper_tts import PiperVoice, SynthesisConfig


def agrupar(alineacion):
    """Los espacios del fonemizador delimitan las palabras del guion."""
    grupos = []
    cursor = 0
    inicio = None
    for fonema in alineacion:
        if fonema.phoneme in (" ", "$"):
            if inicio is not None:
                grupos.append((inicio, cursor))
                inicio = None
        elif fonema.phoneme not in ("^", "_", ".", ",", ":", ";", "!", "?") and inicio is None:
            inicio = cursor
        cursor += int(fonema.num_samples)
    if inicio is not None:
        grupos.append((inicio, cursor))
    return grupos


def main(carpeta: Path, modelo: Path) -> None:
    voz = PiperVoice.load(modelo, include_alignments=True)
    config = SynthesisConfig(speaker_id=0, noise_scale=0, noise_w_scale=0, length_scale=0.94)
    frases = json.loads((carpeta / "guion.json").read_text(encoding="utf-8"))["frases"]
    palabras = []
    offset = 0
    audio_final = []
    frecuencia = voz.config.sample_rate
    for i, frase in enumerate(frases):
        texto = frase["texto"]
        datos = io.BytesIO()
        with wave.open(datos, "wb") as wav:
            alineacion = voz.synthesize_wav(texto, wav, syn_config=config, include_alignments=True)
        datos.seek(0)
        with wave.open(datos, "rb") as wav:
            muestras = wav.getnframes()
            audio_final.append(wav.readframes(muestras))
        marcadas = agrupar(alineacion or [])
        escritos = texto.split()
        if len(escritos) != len(marcadas):
            raise ValueError(f"Frase {i + 1}: {len(escritos)} palabras y {len(marcadas)} marcas")
        for palabra, (d, h) in zip(escritos, marcadas, strict=True):
            palabras.append(
                {"w": palabra, "ini": (offset + d) / frecuencia, "fin": (offset + h) / frecuencia}
            )
        pausa = round(frecuencia * (0.25 if i < len(frases) - 1 else 0.12))
        audio_final.append(bytes(2 * pausa))
        offset += muestras + pausa
    with wave.open(str(carpeta / ".voz.wav"), "wb") as wav:
        wav.setparams((1, 2, frecuencia, 0, "NONE", "not compressed"))
        wav.writeframes(b"".join(audio_final))
    (carpeta / ".alineacion-demo.json").write_text(
        json.dumps(palabras, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
