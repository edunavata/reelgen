"""Fase 0: un reel con guion de una pasada (Opus), voz con timestamps, imagenes Nano Banana y
montaje en Remotion. Script aparte: no toca el pipeline. Cada paso se salta si su salida existe.

uv run python scripts/reel2.py DIR "idea" --tono humor --estilo 3d --voz VOICE_ID --etiqueta adam
"""

import argparse
import base64
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import cv2
import httpx
import numpy as np
from jinja2 import Template

from reelgen.config import Config, cargar_secretos
from reelgen.http import Http
from reelgen.providers.images.openrouter import data_url, extraer_imagen
from reelgen.providers.llm.claude_cli import ClaudeCLI

RAIZ = Path(__file__).resolve().parents[1]
MODELO_IMAGEN = "google/gemini-3.1-flash-image"  # Nano Banana 2 (verificado en /api/v1/models)
PRESUPUESTO_USD = 5.0
GASTO = RAIZ / "videos" / "fase0-gasto.json"  # acumulado de toda la fase 0

TONOS = {
    "humor": "humor y vacile cariñoso entre amigos. Exagera hasta el absurdo, pero cuéntalo con "
    "toda la seriedad; la gracia sale del contraste. Nada que humille de verdad.",
    "curiosidad": "divulgación con asombro. Solo datos bien establecidos; si algo es dudoso, no lo "
    "cuentes. Cada frase deja una pregunta que la siguiente responde.",
}
ESTILOS = {
    "2d": "flat 2D vector illustration, bold clean shapes, thick consistent outlines, limited "
    "warm palette, subtle paper grain, editorial cartoon look",
    "3d": "3D animated feature film still, stylized character with expressive face, soft global "
    "illumination, rich saturated colors, cinematic lighting, shallow depth of field",
}
SIN_TEXTO = "No text, letters, captions, logos or signs anywhere in the image."


# --- gasto -------------------------------------------------------------------------------
def gasto() -> float:
    return json.loads(GASTO.read_text())["usd"] if GASTO.exists() else 0.0


def anotar(usd: float, que: str) -> None:
    total = gasto() + usd
    GASTO.write_text(json.dumps({"usd": round(total, 4)}))
    print(f"  {que}: {usd:.4f} USD (acumulado {total:.3f})")


def exigir_presupuesto(previsto: float) -> None:
    if gasto() + previsto > PRESUPUESTO_USD:
        raise SystemExit(f"Presupuesto: {gasto():.2f} + {previsto:.2f} > {PRESUPUESTO_USD} USD")


# --- guion -------------------------------------------------------------------------------
def animos() -> dict[str, str]:
    cat = tomllib.loads((RAIZ / "assets/musica/catalogo.toml").read_text())
    return {f: v["animo"] for f, v in cat.items() if (RAIZ / "assets/musica" / f).exists()}


def guion(d: Path, idea: str, tono: str) -> dict:
    f = d / "guion.json"
    if f.exists():
        return json.loads(f.read_text())
    sistema = Template((RAIZ / "prompts/fase0.md").read_text()).render(
        tono=TONOS[tono], animos=", ".join(sorted(set(animos().values())))
    )
    llm = ClaudeCLI(cfg=Config())
    llm.modelo = "opus"
    texto = llm.completar(sistema, idea).texto
    datos = json.loads(texto[texto.index("{") : texto.rindex("}") + 1])
    f.write_text(json.dumps(datos, ensure_ascii=False, indent=2))
    return datos


# --- imagenes ----------------------------------------------------------------------------
def recortar_bordes(img: np.ndarray) -> np.ndarray:
    """Quita marcos uniformes (blancos o negros) que el modelo a veces dibuja alrededor."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

    def plano(linea: np.ndarray) -> bool:
        return bool(linea.std() < 6 and (linea.mean() > 235 or linea.mean() < 15))

    h, w = g.shape
    t, b, iz, r = 0, h, 0, w
    while t < h // 8 and plano(g[t, iz:r]):
        t += 1
    while b > h - h // 8 and plano(g[b - 1, iz:r]):
        b -= 1
    while iz < w // 8 and plano(g[t:b, iz]):
        iz += 1
    while r > w - w // 8 and plano(g[t:b, r - 1]):
        r -= 1
    return img[t:b, iz:r]


assert recortar_bordes(np.pad(np.zeros((40, 20, 3), np.uint8) + 128, ((3, 3), (2, 2), (0, 0)),
                              constant_values=255)).shape == (40, 20, 3)  # fmt: skip


def imagen(http: Http, prompt: str, destino: Path, refs: list[Path]) -> None:
    if destino.exists():
        return
    exigir_presupuesto(0.1)
    clave = cargar_secretos().exigir("OPENROUTER_API_KEY")
    contenido = [{"type": "text", "text": f"Generate an image: {prompt}"}] + [
        {"type": "image_url", "image_url": {"url": data_url(r)}} for r in refs
    ]
    cuerpo = {
        "model": MODELO_IMAGEN,
        "messages": [{"role": "user", "content": contenido}],
        "modalities": ["image", "text"],
        "image_config": {"aspect_ratio": "9:16"},
        "usage": {"include": True},
    }
    for _ in range(3):
        r = http.post("https://openrouter.ai/api/v1/chat/completions",
                      headers={"Authorization": f"Bearer {clave}"}, json=cuerpo)  # fmt: skip
        resp = r.json()
        anotar(float((resp.get("usage") or {}).get("cost") or 0.07), destino.name)
        try:
            datos, _ = extraer_imagen(resp)
            break
        except Exception as e:  # el modelo a veces contesta solo texto
            print("  sin imagen, reintento:", e)
    else:
        raise SystemExit(f"{destino.name}: el modelo no devolvio imagen")
    img = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_COLOR)
    cv2.imwrite(str(destino), recortar_bordes(img))


def retrato(http: Http, d: Path, g: dict, estilo: str) -> Path | None:
    if not g.get("personaje"):
        return None
    f = d / f"retrato_{estilo}.png"
    imagen(http, f"Character reference sheet: one person, full body, standing, facing the "
           f"camera, relaxed expression, on a plain flat light grey background. {g['personaje']}. "
           f"Style: {ESTILOS[estilo]}. {SIN_TEXTO}", f, [])  # fmt: skip
    return f


def imagenes(http: Http, d: Path, g: dict, estilo: str, solo: set[int] | None) -> list[Path]:
    ref = retrato(http, d, g, estilo)
    rutas = []
    for i, fr in enumerate(g["frases"], 1):
        f = d / f"img_{estilo}_{i:02d}.png"
        rutas.append(f)
        if solo and i not in solo:
            continue
        partes = [fr["imagen"].rstrip(". ")]
        refs = []
        if fr.get("personaje") and ref:
            partes.append(f"The main character is the person in the reference image (same face, "
                          f"hair and build): {g['personaje']}")  # fmt: skip
            refs.append(ref)
        partes += [f"Style: {ESTILOS[estilo]}", "Vertical 9:16 full-bleed composition", SIN_TEXTO]
        imagen(http, ". ".join(partes), f, refs)
    return rutas


# --- voz ---------------------------------------------------------------------------------
def voz(d: Path, g: dict, voice_id: str, etiqueta: str) -> list[dict]:
    """Voz del texto seguido (sin <break>) y palabras con tiempos de ElevenLabs."""
    mp3, pal = d / f"voz_{etiqueta}.mp3", d / f"palabras_{etiqueta}.json"
    if pal.exists():
        return json.loads(pal.read_text())
    texto = " ".join(fr["texto"].strip() for fr in g["frases"])
    r = httpx.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": cargar_secretos().exigir("ELEVENLABS_API_KEY")},
        json={
            "text": texto,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "style": 0.3,
                "use_speaker_boost": True,
            },
        },  # fmt: skip
        timeout=120,
    )
    r.raise_for_status()
    datos = r.json()
    mp3.write_bytes(base64.b64decode(datos["audio_base64"]))
    anotar(len(texto) / 1000 * 0.08, mp3.name)  # estimado: ElevenLabs cobra en creditos
    a = datos["alignment"]
    palabras, actual = [], None
    for c, ini, fin in zip(a["characters"], a["character_start_times_seconds"],
                           a["character_end_times_seconds"], strict=True):  # fmt: skip
        if c.isspace():
            actual = None
            continue
        if actual is None:
            actual = {"w": "", "ini": ini, "fin": fin}
            palabras.append(actual)
        actual["w"] += c
        actual["fin"] = fin
    assert len(palabras) == len(texto.split()), "las palabras no cuadran con el texto"
    pal.write_text(json.dumps(palabras, ensure_ascii=False))
    print(f"  voz {etiqueta}: {len(texto)} caracteres, {palabras[-1]['fin']:.1f} s")
    return palabras


# --- montaje -----------------------------------------------------------------------------
def norm(w: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", w.lower())


def props(d: Path, g: dict, rutas: list[Path], palabras: list[dict], etiqueta: str) -> Path:
    fps, cola = 30, 0.6
    cortes, k = [], 0
    for fr in g["frases"]:  # cada frase empieza en su primera palabra
        cortes.append(0.0 if k == 0 else palabras[k]["ini"])
        k += len(fr["texto"].split())
    fin = palabras[-1]["fin"] + cola
    claves = {norm(c.split()[0]) for c in g.get("clave") or [] if c.strip()}
    golpes = [p["ini"] for p in palabras if norm(p["w"]) in claves][:2]
    musica = next((f for f, a in animos().items() if a == g.get("musica")), None)
    media = d / "media"
    media.mkdir(exist_ok=True)
    for f in [RAIZ / "assets/sfx/whoosh_1.mp3", RAIZ / "assets/sfx/pop_1.mp3",
              Path("/usr/share/fonts/julietaula-montserrat-fonts/Montserrat-ExtraBold.otf")]:  # fmt: skip
        shutil.copy(f, media / f.name)
    if musica:
        shutil.copy(RAIZ / "assets/musica" / musica, media / "musica.mp3")
    p = {
        "fps": fps,
        "duracion": round(fin * fps),
        "voz": f"voz_{etiqueta}.mp3",
        "musica": "media/musica.mp3" if musica else None,
        "titular": g.get("titular", ""),
        "planos": [
            {"img": r.name, "desde": c, "hasta": cortes[i + 1] if i + 1 < len(cortes) else fin}
            for i, (r, c) in enumerate(zip(rutas, cortes, strict=True))
        ],  # fmt: skip
        "frases": [len(fr["texto"].split()) for fr in g["frases"]],
        "palabras": [
            {
                "text": w["w"],
                "startMs": w["ini"] * 1000,
                "endMs": w["fin"] * 1000,
                "timestampMs": None,
                "confidence": None,
            }
            for w in palabras
        ],  # fmt: skip
        "golpes": golpes,
    }
    f = d / f"props_{etiqueta}.json"
    f.write_text(json.dumps(p, ensure_ascii=False))
    return f


def render(d: Path, fprops: Path, etiqueta: str) -> Path:
    crudo, final = d / f".crudo_{etiqueta}.mp4", d / f"reel_{etiqueta}.mp4"
    rem = RAIZ / "remotion"
    subprocess.run(["npx", "remotion", "render", "src/index.ts", "Reel", str(crudo),
                    f"--props={fprops}", f"--public-dir={d}", "--crf=18", "--log=error"],
                   cwd=rem, check=True)  # fmt: skip
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(crudo), "-c:v", "copy",
                    "-af", "loudnorm=I=-14:TP=-1.0:LRA=11", "-c:a", "aac", "-b:a", "192k",
                    str(final)], check=True)  # fmt: skip
    crudo.unlink()
    hoja(final, d / f"hoja_{etiqueta}.png")
    return final


def hoja(video: Path, destino: Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
                    "fps=1,scale=270:-1,tile=6x6", "-frames:v", "1", str(destino)],
                   check=True)  # fmt: skip


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("dir", type=Path)
    a.add_argument("idea")
    a.add_argument("--tono", choices=TONOS, default="humor")
    a.add_argument("--estilo", choices=ESTILOS, default="3d")
    a.add_argument("--voz", default="tPj27q4aRdkqwcZ2tKGY")
    a.add_argument("--etiqueta", default="adam")
    a.add_argument("--hasta", choices=["guion", "imagenes", "voz"])
    a.add_argument("--solo", help="escenas a generar, p. ej. 1,3 (prueba de estilo)")
    x = a.parse_args()
    d = x.dir.resolve()
    d.mkdir(parents=True, exist_ok=True)
    (d / "idea.txt").write_text(x.idea)
    g = guion(d, x.idea, x.tono)
    print(json.dumps([f["texto"] for f in g["frases"]], ensure_ascii=False, indent=1))
    if x.hasta == "guion":
        return
    solo = {int(n) for n in x.solo.split(",")} if x.solo else None
    rutas = imagenes(Http(), d, g, x.estilo, solo)
    if x.hasta == "imagenes" or solo:
        return
    palabras = voz(d, g, x.voz, x.etiqueta)
    if x.hasta == "voz":
        return
    print(render(d, props(d, g, rutas, palabras, x.etiqueta), x.etiqueta))


if __name__ == "__main__":
    main()
