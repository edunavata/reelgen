"""Fase 0/0.5: un reel con guion de una pasada (Opus), voz con timestamps y pausas recortadas,
imagenes Nano Banana revisadas por Opus, escenas animadas con imagen a video de OpenRouter y
montaje en Remotion. Script aparte: no toca el pipeline. Cada paso se salta si su salida existe.

uv run python scripts/reel2.py DIR "idea" --tono humor --estilo 3d --voz VOICE_ID --etiqueta adam
"""

import argparse
import base64
import json
import re
import shutil
import subprocess
import time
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
MODELO_VIDEO = "x-ai/grok-imagine-video-1.5-lite"  # elegido en la prueba de la fase 0.5
PRESUPUESTO_USD = 5.0
GASTO = RAIZ / "videos" / "fase05-gasto.json"  # acumulado de toda la fase
COSTE_REEL: Path | None = None  # coste.json del reel en curso
PLANO_QUIETO_MAX_S = 3.0  # un plano mas largo se anima
PAUSA_S = 0.2  # pausa maxima entre palabras tras el recorte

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
    if COSTE_REEL:
        c = json.loads(COSTE_REEL.read_text()) if COSTE_REEL.exists() else {}
        c[que] = round(c.get(que, 0) + usd, 4)
        COSTE_REEL.write_text(json.dumps(c, indent=1))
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
        partes = [(fr.get("imagen_revisada") or fr["imagen"]).rstrip(". ")]
        refs = []
        if fr.get("personaje") and ref:
            partes.append(f"The main character is the person in the reference image (same face, "
                          f"hair and build): {g['personaje']}")  # fmt: skip
            refs.append(ref)
        partes += [f"Style: {ESTILOS[estilo]}", "Vertical 9:16 full-bleed composition", SIN_TEXTO]
        imagen(http, ". ".join(partes), f, refs)
    return rutas


# --- revision ----------------------------------------------------------------------------
def opus_con_imagen(sistema: str, png: Path, texto: str) -> str:
    """claude -p con una imagen: por stream-json (con --tools "" no puede leer ficheros)."""
    msg = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(png.read_bytes()).decode()}},
        {"type": "text", "text": texto}]}}  # fmt: skip
    llm = ClaudeCLI(cfg=Config())
    llm.modelo = "opus"
    cmd = llm.comando(sistema)
    cmd[cmd.index("--output-format") + 1] = "stream-json"
    cmd += ["--input-format", "stream-json", "--verbose"]
    r = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True, text=True,
                       timeout=300, cwd=RAIZ / "videos")  # fmt: skip
    for linea in r.stdout.splitlines():
        d = json.loads(linea)
        if d.get("type") == "result" and not d.get("is_error"):
            return str(d["result"])
    raise SystemExit(f"Revision: claude -p fallo: {r.stderr[-300:]}")


def hoja_imagenes(rutas: list[Path], destino: Path) -> None:
    """Rejilla numerada de las imagenes (4 columnas) para que Opus las revise."""
    celdas = []
    for i, r in enumerate(rutas, 1):
        im = cv2.resize(cv2.imread(str(r)), (360, 640))
        cv2.rectangle(im, (0, 0), (90, 70), (0, 0, 0), -1)
        cv2.putText(im, str(i), (12, 56), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 4)
        celdas.append(im)
    while len(celdas) % 4:
        celdas.append(np.zeros_like(celdas[0]))
    filas = [np.hstack(celdas[k : k + 4]) for k in range(0, len(celdas), 4)]
    cv2.imwrite(str(destino), np.vstack(filas))


def revisar(http: Http, d: Path, g: dict, rutas: list[Path], estilo: str) -> None:
    """Opus mira la hoja y rehace las imagenes deformes o que no cuentan su frase (1 vez)."""
    f = d / "revision.json"
    if f.exists():
        return
    hoja_imagenes(rutas, d / "hoja_imagenes.png")
    frases = "\n".join(f"{i}. {fr['texto']}" for i, fr in enumerate(g["frases"], 1))
    sistema = (
        "Eres director de arte de reels. Revisas una hoja con las imagenes numeradas de un "
        "reel y su guion. Marca SOLO las imagenes con un fallo claro: anatomia deforme (cabezas, "
        "manos o patas de mas o de menos, caras rotas), texto legible, el personaje no es el "
        "mismo que en las demas, o la imagen no cuenta lo que dice su frase. No marques gustos. "
        "Para cada una escribe un prompt nuevo en ingles, concreto, que corrija el fallo. "
        'Devuelve SOLO JSON: {"rehacer": [{"n": 2, "motivo": "en espanol", "imagen": "..."}]}'
    )
    texto = opus_con_imagen(sistema, d / "hoja_imagenes.png", f"Guion:\n{frases}")
    datos = json.loads(texto[texto.index("{") : texto.rindex("}") + 1])
    for r in datos.get("rehacer", []):
        n = int(r["n"])
        print(f"  revision: rehago {n}: {r['motivo']}")
        g["frases"][n - 1]["imagen_revisada"] = r["imagen"]
        rutas[n - 1].unlink(missing_ok=True)
    (d / "guion.json").write_text(json.dumps(g, ensure_ascii=False, indent=2))
    imagenes(http, d, g, estilo, None)
    f.write_text(json.dumps(datos, ensure_ascii=False, indent=1))


# --- video -------------------------------------------------------------------------------
def video(http: Http, img: Path, prompt: str, dur: int, destino: Path,
          modelo: str = MODELO_VIDEO, res: str = "720p") -> None:  # fmt: skip
    """Imagen a video en OpenRouter: la imagen es el primer fotograma."""
    if destino.exists():
        return
    exigir_presupuesto(0.03 * dur + 0.02)
    clave = cargar_secretos().exigir("OPENROUTER_API_KEY")
    h = {"Authorization": f"Bearer {clave}"}
    cuerpo = {
        "model": modelo,
        "prompt": f"{prompt}. Keep the same character, style and framing. No text.",
        "frame_images": [
            {"type": "image_url", "image_url": {"url": data_url(img)}, "frame_type": "first_frame"}
        ],  # fmt: skip
        "duration": dur,
        "resolution": res,
        "aspect_ratio": "9:16",
        "generate_audio": False,
    }
    trabajo = http.post("https://openrouter.ai/api/v1/videos", headers=h, json=cuerpo).json()
    url = trabajo["polling_url"]
    assert url.startswith("https://openrouter.ai/api/v1/videos/"), url  # la clave solo va a OR
    for _ in range(80):
        time.sleep(10)
        e = httpx.get(url, headers=h, timeout=60).json()
        if e["status"] == "completed":
            break
        if e["status"] in ("failed", "cancelled", "expired"):
            raise SystemExit(f"{destino.name}: {e['status']} {e.get('error')}")
    else:
        raise SystemExit(f"{destino.name}: no termino en 800 s")
    datos = httpx.get(e["unsigned_urls"][0], headers=h, timeout=120).content
    destino.write_bytes(datos)
    anotar(float((e.get("usage") or {}).get("cost") or 0.03 * dur), destino.name)


def animar(http: Http, d: Path, g: dict, rutas: list[Path], cortes: list[float],
           fin: float) -> list[Path | None]:  # fmt: skip
    """Anima las frases que Opus marco y las que duran mas de PLANO_QUIETO_MAX_S."""
    videos: list[Path | None] = []
    for i, fr in enumerate(g["frases"]):
        dur = (cortes[i + 1] if i + 1 < len(cortes) else fin) - cortes[i]
        mov = fr.get("animacion")
        if not mov and dur > PLANO_QUIETO_MAX_S:
            mov = "subtle natural motion: the subject moves slightly, gentle slow camera push-in"
        if not mov:
            videos.append(None)
            continue
        v = rutas[i].with_suffix(".mp4")
        video(http, rutas[i], mov, max(2, int(np.ceil(dur + 0.3))), v)
        videos.append(v)
    return videos


# --- voz ---------------------------------------------------------------------------------
def silencios(mp3: Path, min_s: float) -> list[tuple[float, float]]:
    """(inicio, fin) de los silencios del audio de al menos min_s."""
    r = subprocess.run(["ffmpeg", "-i", str(mp3), "-af", f"silencedetect=n=-38dB:d={min_s}",
                        "-f", "null", "-"], capture_output=True, text=True)  # fmt: skip
    ini = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    fin = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(ini, fin, strict=False))


def tramos_sin_pausas(sil: list[tuple[float, float]], total: float) -> list[tuple[float, float]]:
    """Tramos que se conservan: cada silencio queda en PAUSA_S (mitad a cada lado)."""
    m, tramos, t = PAUSA_S / 2, [], 0.0
    for a, b in sil:
        a2, b2 = (
            (max(t, a + m), b - m) if a > 0.01 else (t, b - 0.05)
        )  # el del principio, casi entero
        if b2 > a2:
            if a2 > t:
                tramos.append((t, a2))
            t = b2
    tramos.append((t, total))
    return tramos


def mover(x: float, tramos: list[tuple[float, float]]) -> float:
    """Tiempo x del audio original en el recortado (dentro de un corte, al final del corte)."""
    acum = 0.0
    for a, b in tramos:
        if x < a:
            return acum
        if x <= b:
            return acum + x - a
        acum += b - a
    return acum


assert mover(5.0, [(0.0, 2.0), (3.0, 6.0)]) == 4.0 and mover(2.5, [(0.0, 2.0), (3.0, 6.0)]) == 2.0


def recortar_pausas(mp3: Path, palabras: list[dict], destino: Path) -> list[dict]:
    """Acorta los silencios del audio a PAUSA_S y desplaza los tiempos de las palabras."""
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                  "-of", "csv=p=0", str(mp3)], capture_output=True, text=True,
                                 check=True).stdout)  # fmt: skip
    tramos = tramos_sin_pausas(silencios(mp3, PAUSA_S), total)
    filtro = "".join(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS[s{k}];"
                     for k, (a, b) in enumerate(tramos))  # fmt: skip
    filtro += "".join(f"[s{k}]" for k in range(len(tramos))) + f"concat=n={len(tramos)}:v=0:a=1"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-filter_complex", filtro,
                    "-c:a", "libmp3lame", "-q:a", "2", str(destino)], check=True)  # fmt: skip
    return [{**p, "ini": round(mover(p["ini"], tramos), 3), "fin": round(mover(p["fin"], tramos), 3)}
            for p in palabras]  # fmt: skip


def voz(d: Path, g: dict, voice_id: str, etiqueta: str) -> list[dict]:
    """Voz del texto seguido (sin <break>) y palabras con tiempos de ElevenLabs."""
    mp3, pal = d / f"voz_{etiqueta}.mp3", d / f"palabras_{etiqueta}.json"
    bruta = d / f"voz_{etiqueta}_bruta.mp3"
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
    bruta.write_bytes(base64.b64decode(datos["audio_base64"]))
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
        if c.isalnum():
            actual["fin"] = fin
    assert len(palabras) == len(texto.split()), "las palabras no cuadran con el texto"
    antes = palabras[-1]["fin"]
    palabras = recortar_pausas(bruta, palabras, mp3)
    print(f"  pausas recortadas: {antes:.1f} s -> {palabras[-1]['fin']:.1f} s")
    pal.write_text(json.dumps(palabras, ensure_ascii=False))
    print(f"  voz {etiqueta}: {len(texto)} caracteres, {palabras[-1]['fin']:.1f} s")
    return palabras


# --- montaje -----------------------------------------------------------------------------
def norm(w: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", w.lower())


def cortes_de(g: dict, palabras: list[dict]) -> tuple[list[float], float]:
    """Inicio de cada frase (su primera palabra) y fin del reel."""
    cortes, k = [], 0
    for fr in g["frases"]:
        cortes.append(0.0 if k == 0 else palabras[k]["ini"])
        k += len(fr["texto"].split())
    return cortes, palabras[-1]["fin"] + 0.6


def props(d: Path, g: dict, rutas: list[Path], videos: list[Path | None],
          palabras: list[dict], etiqueta: str) -> Path:  # fmt: skip
    fps = 30
    cortes, fin = cortes_de(g, palabras)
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
            {
                "img": r.name,
                "video": v.name if v else None,
                "desde": c,
                "hasta": cortes[i + 1] if i + 1 < len(cortes) else fin,
            }
            for i, (r, v, c) in enumerate(zip(rutas, videos, cortes, strict=True))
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
    a.add_argument("--hasta", choices=["guion", "imagenes", "revision", "voz", "animacion"])
    a.add_argument("--solo", help="escenas a generar, p. ej. 1,3 (prueba de estilo)")
    x = a.parse_args()
    d = x.dir.resolve()
    d.mkdir(parents=True, exist_ok=True)
    global COSTE_REEL
    COSTE_REEL = d / "coste.json"
    (d / "idea.txt").write_text(x.idea)
    g = guion(d, x.idea, x.tono)
    print(json.dumps([f["texto"] for f in g["frases"]], ensure_ascii=False, indent=1))
    if x.hasta == "guion":
        return
    solo = {int(n) for n in x.solo.split(",")} if x.solo else None
    http = Http()
    rutas = imagenes(http, d, g, x.estilo, solo)
    if x.hasta == "imagenes" or solo:
        return
    revisar(http, d, g, rutas, x.estilo)
    if x.hasta == "revision":
        return
    palabras = voz(d, g, x.voz, x.etiqueta)
    if x.hasta == "voz":
        return
    videos = animar(http, d, g, rutas, *cortes_de(g, palabras))
    if x.hasta == "animacion":
        return
    print(render(d, props(d, g, rutas, videos, palabras, x.etiqueta), x.etiqueta))
    c = json.loads(COSTE_REEL.read_text())
    print(f"coste del reel: {sum(c.values()):.3f} USD")


if __name__ == "__main__":
    main()
