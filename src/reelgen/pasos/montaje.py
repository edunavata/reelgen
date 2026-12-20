"""Paso 5: imagenes + profundidad + voz + subtitulos -> reel.mp4.

Planos cortos con movimientos variados (con parallax si hay mapa de profundidad), golpe de zoom
en las palabras de enfasis, musica con ducking y efectos de sonido. `construir_receta` decide TODO
(planos, movimientos, efectos) de forma pura y determinista. Cada plano se renderiza aparte con el
motor propio (`render.py`) en un clip cacheado por su huella; la pasada final (`construir_comando`)
concatena los clips sin recodificarlos y anade golpes de zoom, subtitulos, barra, titular y audio,
que usan el tiempo global.
"""

import json
import math
import os
import random
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..artefactos import escribir_atomico, ficheros, hash_artefacto, sha, sha_json
from ..config import MontajeCfg, ParallaxCfg, raiz
from ..costes import Coste
from ..errores import ConfigError, ProviderError
from ..ffmpeg import correr, duracion
from ..ffmpeg import fotogramas as contar_fotogramas
from ..modelos import Edicion, EleccionMusica, Escena, Evento, Palabra, indices_de_escena
from ..render import Camara, cargar_imagen, cargar_mapa, escribir_clip, retocar
from .base import Contexto, Paso, semilla_de
from .guion import leer_storyboard
from .profundidad import ruta_mapa

EXT_AUDIO = (".mp3", ".wav", ".ogg", ".flac", ".m4a")
CATEGORIAS_SFX = ("whoosh", "pop", "transicion")


def inicios_de_escena(textos: list[str], pals: list[Palabra]) -> list[float]:
    """Cada escena empieza cuando suena su primera palabra (mapeo por proporcion si no coincide)."""
    return [pals[i].ini if i else 0.0 for i in indices_de_escena(textos, len(pals))]


# --- receta: que se monta (puro y determinista) ---------------------------------------------


@dataclass(kw_only=True)
class Plano(Camara):
    """Camara (frames, mov, ancla ax/ay, tramo p0-p1 del recorrido de la escena, fuerza) + que
    imagen y que mapa de profundidad usa y donde cae en el reel."""

    imagen: str
    escena: int  # indice desde 0
    f0: int  # frame de inicio en el reel
    mapa: str | None = None  # profundidad_NN.png; None = movimiento plano


FUERZA_MEDIA = 1.6


@dataclass
class Sfx:
    archivo: str
    t: float
    vol: float


@dataclass
class Receta:
    planos: list[Plano]
    total: float
    golpes: list[float] = field(default_factory=list)  # instantes de los golpes de zoom
    musica: str | None = None
    sfx: list[Sfx] = field(default_factory=list)


@dataclass
class Recursos:
    """Musica y efectos disponibles (assets/ o la musica del video)."""

    musica: Path | None = None
    motivo: str = ""  # por que se eligio la musica ("" = la tuya o al azar)
    sfx: dict[str, list[Path]] = field(default_factory=dict)


def listar_audio(carpeta: Path, prefijo: str = "") -> list[Path]:
    if not carpeta.is_dir():
        return []
    return sorted(
        p
        for p in carpeta.iterdir()
        if p.is_file() and p.suffix.lower() in EXT_AUDIO and p.name.lower().startswith(prefijo)
    )


def catalogo_musica(home: Path | None = None) -> dict[str, dict[str, Any]]:
    """`assets/musica/catalogo.toml` (opcional): animo y energia por cancion, solo de las que existen.

    Cada tabla es una cancion: `["archivo.mp3"]` con `animo = "..."` y `energia = "..."`.
    """
    carpeta = (home or raiz()) / "assets" / "musica"
    ruta = carpeta / "catalogo.toml"
    if not ruta.exists():
        return {}
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{ruta} no es TOML valido: {e}") from e
    existen = {p.name for p in listar_audio(carpeta)}
    malas = [k for k, v in datos.items() if not isinstance(v, dict)]
    if malas:
        raise ConfigError(f'{ruta}: cada cancion es una tabla ["archivo.mp3"]; revisa {malas}')
    return {k: v for k, v in sorted(datos.items()) if k in existen}


def del_animo(catalogo: dict[str, dict[str, Any]], animo: str) -> dict[str, dict[str, Any]]:
    a = animo.strip().lower()
    return {k: v for k, v in catalogo.items() if a and str(v.get("animo", "")).strip().lower() == a}


def preferidas(catalogo: dict[str, dict[str, Any]], animo: str) -> dict[str, dict[str, Any]]:
    """Las canciones del catalogo con ese `animo`; si no hay ninguna (o no hay animo), todas."""
    return del_animo(catalogo, animo) or catalogo


def recursos(ctx: Contexto, home: Path | None = None) -> Recursos:
    """Musica: la tuya (`reel usar musica`) > la elegida por la edicion del catalogo > al azar."""
    home = home or raiz()
    c, r = ctx.cfg.montaje, Recursos()
    propia = ctx.ruta("musica.mp3")
    if propia.exists():  # `reel usar musica`: la del usuario manda
        r.musica = propia
    elif c.musica:
        disponibles = listar_audio(home / "assets" / "musica")
        e = _musica_de_la_edicion(ctx)
        nombre = e.archivo if e and e.archivo in catalogo_musica(home) else None
        if elegida := next((p for p in disponibles if p.name == nombre), None):
            r.musica, r.motivo = elegida, e.motivo if e else ""
        elif disponibles:  # al azar; entre las del animo preferido si las hay
            pref = ctx.cfg.edicion.animo_preferido
            suyas = del_animo(catalogo_musica(home), pref) if pref else {}
            r.musica = random.Random(semilla_de(ctx) ^ 0x6D75).choice(
                [p for p in disponibles if p.name in suyas] or disponibles
            )
    if c.sfx:
        for cat in CATEGORIAS_SFX:
            if archivos := listar_audio(home / "assets" / "sfx", cat + "_"):
                r.sfx[cat] = archivos
    return r


def _musica_de_la_edicion(ctx: Contexto) -> EleccionMusica | None:
    try:
        return Edicion.model_validate_json(
            ctx.ruta("edicion.json").read_text(encoding="utf-8")
        ).musica
    except (OSError, ValueError):  # aun no hay edicion (estado antes de editar)
        return None


def dividir_en_planos(
    inicios: list[float], total: float, cfg: MontajeCfg
) -> list[tuple[int, int, int]]:
    """(escena, frame inicial, frames) de cada plano. Ninguno dura mas de `plano_max_s`.

    Los limites se redondean de forma acumulada: no hay deriva entre video, subtitulos y sonido.
    Una escena sin fotogramas (empieza a la vez que la siguiente) no tiene plano: alargarla a un
    fotograma desplazaria todo lo posterior.
    """
    fps = cfg.fps
    bordes = [round(t * fps) for t in inicios] + [round(total * fps)]
    out: list[tuple[int, int, int]] = []
    for i in range(len(inicios)):
        f0, f1 = bordes[i], bordes[i + 1]
        dur = f1 - f0
        if dur <= 0:
            continue
        n = min(dur, max(1, math.ceil(dur / fps / cfg.plano_max_s - 1e-9)))
        cortes = [f0 + round(dur * k / n) for k in range(n + 1)]
        out += [(i, cortes[k], cortes[k + 1] - cortes[k]) for k in range(n)]
    return out


def ancla(seed: int, escena: int) -> tuple[float, float]:
    """Encuadre de una escena: solo depende de la semilla y del indice (no del resto del video)."""
    rng = random.Random(f"{seed}:{escena}")
    return rng.choice((0.35, 0.5, 0.65)), rng.choice((0.4, 0.5, 0.6))


def construir_receta(
    cfg: MontajeCfg,
    escenas: list[Escena],
    edicion: Edicion,
    pals: list[Palabra],
    imagenes: list[str],
    total: float,
    seed: int,
    res: Recursos,
    mapas: list[str | None] | None = None,
) -> Receta:
    """El movimiento de cada escena es continuo: al partirla en planos, cada uno sigue el tramo
    siguiente del mismo recorrido con la misma ancla (cambiarla descoloca la imagen de golpe) y
    sin efecto de sonido. Los efectos salen solo de los eventos de la edicion."""
    inicios = inicios_de_escena([e.texto for e in escenas], pals)
    trozos = dividir_en_planos(inicios, total, cfg)
    movs = {e.escena - 1: e for e in edicion.escenas}
    planos: list[Plano] = []
    for esc in range(len(escenas)):
        propios = [t for t in trozos if t[0] == esc]
        e = movs.get(esc)
        mov = e.movimiento if e else "fijo"
        fuerza = FUERZA_MEDIA if e and e.intensidad == "media" else 1.0
        ax, ay = ancla(seed, esc)
        suma, acum = sum(fr for _, _, fr in propios), 0
        for _, f0, fr in propios:
            p0, p1 = acum / suma, (acum + fr) / suma
            acum += fr
            planos.append(
                Plano(
                    imagen=imagenes[esc],
                    escena=esc,
                    f0=f0,
                    frames=fr,
                    mov=mov,
                    ax=ax,
                    ay=ay,
                    p0=p0,
                    p1=p1,
                    fuerza=fuerza,
                    mapa=mapas[esc] if mapas else None,
                )
            )
    receta = Receta(planos, total, musica=str(res.musica) if res.musica else None)
    evs = [v for v in edicion.eventos if v.palabra < len(pals) and pals[v.palabra].ini < total]
    if cfg.punch:
        receta.golpes = [pals[v.palabra].ini for v in evs if v.tipo == "golpe_zoom"]
    if cfg.sfx:
        receta.sfx = _efectos(cfg, evs, pals, res, random.Random(seed ^ 0x5F))
    return receta


def _efectos(
    cfg: MontajeCfg, eventos: list[Evento], pals: list[Palabra], res: Recursos, rng: random.Random
) -> list[Sfx]:
    """Un sonido por evento (whoosh, pop, transicion); sin ficheros de esa categoria, nada.
    Una transicion sin `transicion_*` suena como whoosh."""
    out: list[Sfx] = []
    for v in eventos:
        cat, vol = {
            "pop": ("pop", cfg.vol_pop),
            "whoosh": ("whoosh", cfg.vol_whoosh),
            "transicion": ("transicion", cfg.vol_transicion),
        }.get(v.tipo, ("", 0.0))
        if cat == "transicion" and not res.sfx.get(cat):
            cat, vol = "whoosh", cfg.vol_whoosh
        if cat and res.sfx.get(cat):
            out.append(Sfx(str(rng.choice(res.sfx[cat])), pals[v.palabra].ini, vol))
    return out


# --- ffmpeg ------------------------------------------------------------------------------------


def _pulso(golpes: list[float], cfg: MontajeCfg, t: str = "t") -> str:
    """Suma de pulsos de coseno (0->1->0 en `punch_s`, entrada y salida suaves) con el pico un
    cuarto de pulso despues de la palabra. Un pulso de pocos fotogramas se ve como un salto."""
    d = cfg.punch_s
    return "+".join(
        f"between({t},{a - d / 4:.3f},{a + 3 * d / 4:.3f})*(0.5-0.5*cos({2 * math.pi / d:.4f}*({t}-{a - d / 4:.3f})))"
        for a in golpes
    )


def _golpe(golpes: list[float], cfg: MontajeCfg) -> str:
    """Golpe de zoom al centro con `perspective` (interpola con precision subpixel; escalar a un
    tamano entero y recortar temblaba +-1 px). Solo se activa durante los pulsos."""
    t = f"(in/{cfg.fps})"  # perspective no tiene `t`: el numero de fotograma
    q = f"(0.5-0.5/(1+{cfg.punch_zoom}*({_pulso(golpes, cfg, t)})))"  # borde que se recorta
    esquinas = dict(
        x0=f"W*{q}", y0=f"H*{q}", x1=f"W*(1-{q})", y1=f"H*{q}",
        x2=f"W*{q}", y2=f"H*(1-{q})", x3=f"W*(1-{q})", y3=f"H*(1-{q})",
    )  # fmt: skip
    d = cfg.punch_s
    activo = "+".join(f"between(t,{a - d / 4:.3f},{a + 3 * d / 4:.3f})" for a in golpes)
    return (
        "perspective="
        + ":".join(f"{k}='{v}'" for k, v in esquinas.items())
        + f":interpolation=linear:eval=frame:enable='{activo}'"
    )


def construir_comando(cfg: MontajeCfg, receta: Receta, lista: str, salida: str) -> list[str]:
    """Pasada final (cwd = carpeta del video): los clips de `lista` (concat) + golpes de zoom,
    subtitulos y audio."""
    cmd = ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "warning"]
    cmd += ["-f", "concat", "-safe", "0", "-i", lista]
    cmd += ["-i", "voz.mp3"]  # entrada 1
    idx = 2
    i_mus = None
    if receta.musica:
        cmd += ["-stream_loop", "-1", "-i", receta.musica]
        i_mus, idx = idx, idx + 1
    por_archivo: dict[str, list[Sfx]] = {}
    for s in receta.sfx:
        por_archivo.setdefault(s.archivo, []).append(s)
    i_sfx: dict[str, int] = {}
    for archivo in por_archivo:
        cmd += ["-i", archivo]
        i_sfx[archivo], idx = idx, idx + 1

    # --- video ---
    filtros = []
    cadena = "[0:v]setsar=1"
    if receta.golpes:
        cadena += "," + _golpe(receta.golpes, cfg)
    filtros.append(f"{cadena},subtitles=subs.ass,format=yuv420p[vout]")

    # --- audio: voz, musica con ducking y efectos; limitador final sobre toda la mezcla ---
    loud = f"[1:a]loudnorm=I={cfg.lufs}:TP=-1.5:LRA=11"
    mezcla = ["[voz]"]
    if i_mus is not None:
        total = receta.total
        base = f"[{i_mus}:a]volume={cfg.vol_musica},afade=t=in:st=0:d={cfg.musica_fade_in_s}"
        base += f",afade=t=out:st={max(0.0, total - cfg.musica_fade_out_s):.2f}:d={cfg.musica_fade_out_s}"
        if cfg.ducking:
            filtros.append(f"{loud},asplit=2[voz][vozsc]")
            filtros.append(f"{base}[mus]")
            filtros.append(
                f"[mus][vozsc]sidechaincompress=threshold=0.04:ratio={cfg.ducking_ratio}"
                ":attack=20:release=400:makeup=1[musd]"
            )
        else:
            filtros.append(f"{loud}[voz]")
            filtros.append(f"{base}[musd]")
        mezcla.append("[musd]")
    else:
        filtros.append(f"{loud}[voz]")
    k = 0
    for archivo, eventos in por_archivo.items():
        entrada = f"[{i_sfx[archivo]}:a]"
        etiquetas = [f"[x{k + j}]" for j in range(len(eventos))]
        if len(eventos) > 1:
            filtros.append(f"{entrada}asplit={len(eventos)}{''.join(etiquetas)}")
        for j, ev in enumerate(eventos):
            ms = round(ev.t * 1000)
            origen = etiquetas[j] if len(eventos) > 1 else entrada
            filtros.append(f"{origen}adelay={ms}:all=1,volume={ev.vol}[s{k + j}]")
            mezcla.append(f"[s{k + j}]")
        k += len(eventos)
    # el aac que se codifica despues puede pasarse unas decimas del techo: 0,3 dB de margen
    techo = 10 ** ((cfg.techo_db - 0.3) / 20)
    limitador = f"alimiter=limit={techo:.4f}:level=disabled:attack=3:release=50"
    if len(mezcla) > 1:
        filtros.append(
            f"{''.join(mezcla)}amix=inputs={len(mezcla)}:duration=longest:normalize=0,{limitador}[aout]"
        )
    else:
        filtros.append(f"[voz]{limitador}[aout]")

    if cfg.codec == "h264_nvenc":
        video = ["-c:v", "h264_nvenc", "-preset", cfg.preset_nvenc, "-cq", str(cfg.crf)]
    else:
        video = ["-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf)]
    cmd += ["-filter_complex", ";".join(filtros), "-map", "[vout]", "-map", "[aout]", *video]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{receta.total:.2f}"]
    return [*cmd, "-movflags", "+faststart", salida]


# --- clips por plano -------------------------------------------------------------------------

MOTOR = 1  # sube si cambia lo que el motor dibuja: invalida todos los clips


def clave_clip(carpeta: Path, p: Plano, cfg: MontajeCfg, par: ParallaxCfg) -> str:
    """Huella de un clip: solo lo que cambia sus fotogramas (no su posicion en el reel)."""
    mapa = sha((carpeta / p.mapa).read_bytes()) if p.mapa else None
    return sha_json(
        [
            MOTOR,
            sha((carpeta / p.imagen).read_bytes()),
            mapa,
            [p.frames, p.mov, p.ax, p.ay, p.p0, p.p1, p.fuerza],
            [cfg.ancho, cfg.alto, cfg.fps, cfg.zoom, cfg.preset],
            par.model_dump() if mapa else None,
        ]
    )[:24]


def renderizar_planos(
    carpeta: Path, cfg: MontajeCfg, par: ParallaxCfg, planos: list[Plano], log: Any = None
) -> list[Path]:
    """Un clip por plano en `clips/`, en paralelo; los que ya existen con su huella no se tocan
    y los que ya no usa ninguna receta se borran."""
    dir_clips = carpeta / "clips"
    dir_clips.mkdir(exist_ok=True)
    rutas = [dir_clips / f"{clave_clip(carpeta, p, cfg, par)}.mp4" for p in planos]
    pendientes = {r: p for r, p in zip(rutas, planos, strict=True) if not r.exists()}

    def uno(ruta: Path, p: Plano) -> float:
        t0 = time.perf_counter()
        img = cargar_imagen(carpeta / p.imagen, cfg.ancho, cfg.alto)
        mapa = cargar_mapa(carpeta / p.mapa, cfg.ancho, cfg.alto, par) if p.mapa else None
        if p.mapa and mapa is None and log:
            log.info("montaje: %s casi uniforme, escena %d sin parallax", p.mapa, p.escena + 1)
        if mapa is not None:
            img = retocar(img, mapa, par)
        tmp = ruta.with_name(f".{ruta.name}")
        escribir_clip(p, cfg, par, img, mapa, tmp)
        if (n := contar_fotogramas(tmp)) != p.frames:
            raise ProviderError(
                f"El clip de la escena {p.escena + 1} tiene {n} fotogramas y no {p.frames}"
            )
        tmp.replace(ruta)
        return time.perf_counter() - t0

    t0 = time.perf_counter()
    hilos = max(1, min(len(pendientes), (os.cpu_count() or 2) // 2))
    with ThreadPoolExecutor(max_workers=hilos, thread_name_prefix="clip") as ex:
        tiempos = list(ex.map(lambda rp: uno(*rp), pendientes.items()))
    if log:
        fr = sum(p.frames for p in pendientes.values())
        log.info(
            "montaje: %d clips nuevos (%d en cache) en %.1fs; %.1f ms por fotograma y hilo",
            len(pendientes), len(planos) - len(pendientes), time.perf_counter() - t0,
            1000 * sum(tiempos) / fr if fr else 0.0,
        )  # fmt: skip
    usados = set(rutas)
    for viejo in dir_clips.glob("*.mp4"):
        if viejo not in usados:
            viejo.unlink()
    return rutas


def montar(
    carpeta: Path,
    cfg: MontajeCfg,
    par: ParallaxCfg,
    receta: Receta,
    salida: str,
    log: Any = None,
) -> None:
    """Clips por plano + pasada final. `salida` es relativa a `carpeta`."""
    rutas = renderizar_planos(carpeta, cfg, par, receta.planos, log)
    lista = ".clips.txt"
    escribir_atomico(
        carpeta / lista, "".join(f"file '{r.relative_to(carpeta).as_posix()}'\n" for r in rutas)
    )
    t0 = time.perf_counter()
    correr(construir_comando(cfg, receta, lista, salida), carpeta)
    if log:
        log.info("montaje: pasada final en %.1fs", time.perf_counter() - t0)


class PasoMontaje(Paso):
    nombre = "montaje"
    version = 7
    entradas = (
        "guion.json",
        "voz.mp3",
        "palabras.json",
        "subs.ass",
        "edicion.json",
        "img_*",
        "profundidad_*",
        "musica.mp3",
        "storyboard.json",
    )
    salidas = ("reel.mp4",)

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        h = {e: hash_artefacto(ctx.carpeta, e) for e in self.entradas[1:]}
        g = ctx.guion()
        res = recursos(ctx)

        def hashes(ps: list[Path]) -> list[str]:
            return [sha(p.read_bytes()) for p in ps]

        return {
            **h,
            "textos": [e.texto for e in g.escenas],  # los prompts no afectan
            "semilla": semilla_de(ctx),
            "musica_elegida": hashes([res.musica]) if res.musica else [],
            "sfx": {cat: hashes(ps) for cat, ps in sorted(res.sfx.items())},
        }

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        return {**ctx.cfg.montaje.model_dump(), "parallax": ctx.cfg.parallax.model_dump()}

    def run(self, ctx: Contexto) -> Coste:
        receta = receta_de(ctx)
        ctx.log.info(
            "montaje: %d planos, %d golpes de zoom, %d sonidos, musica: %s",
            len(receta.planos),
            len(receta.golpes),
            len(receta.sfx),
            Path(receta.musica).name if receta.musica else "no",
        )
        tmp = ".reel.tmp.mp4"
        montar(ctx.carpeta, ctx.cfg.montaje, ctx.cfg.parallax, receta, tmp, ctx.log)
        ctx.ruta(tmp).replace(ctx.ruta("reel.mp4"))
        return Coste()


def receta_de(ctx: Contexto) -> Receta:
    """La receta del video a partir de sus artefactos (la usan el paso y los tests de saltos)."""
    c = ctx.cfg.montaje
    guion = ctx.guion()
    pals = [Palabra(**p) for p in json.loads(ctx.ruta("palabras.json").read_text(encoding="utf-8"))]
    imagenes: list[str] = []
    for i in range(1, len(guion.escenas) + 1):
        f: list[Path] = ficheros(ctx.carpeta, f"img_{i:02d}.*")
        if not f:
            raise ProviderError(
                f"Falta la imagen de la escena {i}: reintenta con reel rehacer imagen:{i}"
            )
        imagenes.append(f[0].name)
    total = duracion(ctx.ruta("voz.mp3")) + c.cola_s
    res = recursos(ctx)
    edicion = Edicion.model_validate_json(ctx.ruta("edicion.json").read_text(encoding="utf-8"))
    mapas: list[str | None] = [None] * len(imagenes)
    if c.movimiento == "parallax":
        sb = leer_storyboard(ctx)
        sin = (  # el storyboard dice en que escenas funciona el parallax
            {i for i, p in enumerate(sb.escenas, 1) if not p.parallax}
            if sb and len(sb.escenas) == len(imagenes)
            else set()
        )
        mapas = [
            m if i not in sin and ctx.ruta(m := ruta_mapa(i)).exists() else None
            for i in range(1, len(imagenes) + 1)
        ]
    return construir_receta(
        c, guion.escenas, edicion, pals, imagenes, total, semilla_de(ctx), res, mapas
    )
