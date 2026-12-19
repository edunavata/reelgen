"""Genera una imagen vertical por escena usando un modelo de imagen de OpenRouter.

Uso:
    export OPENROUTER_API_KEY=sk-or-...
    python3 pipeline/imagenes.py            # genera las que falten
    python3 pipeline/imagenes.py --solo 3   # regenera solo la escena 3

Solo usa la libreria estandar de Python.
"""
import argparse
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
GUION = RAIZ / "pipeline" / "guion.json"
OUT = RAIZ / "out"
URL = "https://openrouter.ai/api/v1/chat/completions"
MODELO = os.environ.get("IMG_MODEL", "google/gemini-2.5-flash-image")


def generar(prompt: str, clave: str) -> tuple[bytes, str]:
    cuerpo = {
        "model": MODELO,
        "messages": [{"role": "user", "content": f"Generate an image: {prompt}"}],
        "modalities": ["image", "text"],
        "image_config": {"aspect_ratio": "9:16"},
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(cuerpo).encode(),
        headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        resp = json.load(r)
    msg = resp["choices"][0]["message"]
    imagenes = msg.get("images") or []
    if not imagenes:
        raise RuntimeError(f"El modelo no devolvio imagen. Respuesta: {json.dumps(resp)[:500]}")
    data_url = imagenes[0]["image_url"]["url"]  # data:image/png;base64,....
    cabecera, b64 = data_url.split(",", 1)
    ext = "jpg" if "jpeg" in cabecera else "png"
    return base64.b64decode(b64), ext


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", type=int, help="numero de escena a regenerar (empieza en 1)")
    args = ap.parse_args()

    clave = os.environ.get("OPENROUTER_API_KEY")
    if not clave:
        sys.exit("Falta OPENROUTER_API_KEY")

    guion = json.loads(GUION.read_text())
    OUT.mkdir(exist_ok=True)
    for i, escena in enumerate(guion["escenas"], start=1):
        if args.solo and i != args.solo:
            continue
        existentes = list(OUT.glob(f"img_{i:02d}.*"))
        if existentes and not args.solo:
            print(f"[{i:02d}] ya existe, salto")
            continue
        for f in existentes:
            f.unlink()
        prompt = f"{escena['prompt']}. {guion['estilo']}"
        print(f"[{i:02d}] generando: {escena['prompt'][:60]}...")
        datos, ext = generar(prompt, clave)
        (OUT / f"img_{i:02d}.{ext}").write_bytes(datos)
    print("Imagenes listas en", OUT)


if __name__ == "__main__":
    main()
