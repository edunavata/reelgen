"""Transcribe out/voz.mp3 con Whisper y saca:
  - out/palabras.json : cada palabra con su inicio y fin en segundos
  - out/subs.ass      : subtitulos estilo reel (grupos de 3 palabras, la activa en amarillo)

Uso (con el entorno de tts, que ya tiene PyTorch con CUDA):
    uv pip install openai-whisper          # una sola vez, dentro de tts/.venv
    tts/.venv/bin/python pipeline/subtitulos.py
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OUT = RAIZ / "out"
AUDIO = OUT / "voz.mp3"

PALABRAS_POR_GRUPO = 3
FUENTE = "DejaVu Sans"   # cambiala por "Montserrat ExtraBold" u otra si la tienes instalada


def transcribir():
    import whisper  # openai-whisper
    print("Cargando Whisper (turbo)...")
    modelo = whisper.load_model("turbo", device="cuda")
    res = modelo.transcribe(str(AUDIO), language="es", word_timestamps=True)
    palabras = []
    for seg in res["segments"]:
        for w in seg.get("words", []):
            texto = w["word"].strip()
            if texto:
                palabras.append({"w": texto, "ini": round(w["start"], 3), "fin": round(w["end"], 3)})
    return palabras


def t_ass(seg: float) -> str:
    h = int(seg // 3600)
    m = int(seg % 3600 // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def generar_ass(palabras) -> str:
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Reel,{FUENTE},84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,620,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lineas = []
    grupos = [palabras[i:i + PALABRAS_POR_GRUPO] for i in range(0, len(palabras), PALABRAS_POR_GRUPO)]
    for gi, grupo in enumerate(grupos):
        fin_grupo = grupos[gi + 1][0]["ini"] if gi + 1 < len(grupos) else grupo[-1]["fin"] + 0.4
        for k, w in enumerate(grupo):
            ini = w["ini"]
            fin = grupo[k + 1]["ini"] if k + 1 < len(grupo) else fin_grupo
            partes = []
            for j, x in enumerate(grupo):
                t = x["w"].upper()
                if j == k:
                    # palabra activa: amarilla y un poco mas grande
                    partes.append(r"{\c&H00FFFF&\fscx112\fscy112}" + t + r"{\c&HFFFFFF&\fscx100\fscy100}")
                else:
                    partes.append(t)
            lineas.append(f"Dialogue: 0,{t_ass(ini)},{t_ass(fin)},Reel,,0,0,0,,{' '.join(partes)}")
    return cab + "\n".join(lineas) + "\n"


def main():
    if "--solo-ass" in sys.argv:
        palabras = json.loads((OUT / "palabras.json").read_text())
    else:
        if not AUDIO.exists():
            sys.exit(f"No encuentro {AUDIO}")
        palabras = transcribir()
        (OUT / "palabras.json").write_text(json.dumps(palabras, ensure_ascii=False, indent=1))
    (OUT / "subs.ass").write_text(generar_ass(palabras))
    print(f"{len(palabras)} palabras -> out/palabras.json y out/subs.ass")


if __name__ == "__main__":
    main()
