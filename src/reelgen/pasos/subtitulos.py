"""Paso 3: voz.mp3 -> palabras.json + subs.ass."""

import difflib
import json
import unicodedata
from typing import Any

from ..artefactos import escribir_atomico, hash_artefacto
from ..config import CartelesCfg, MontajeCfg, SubtitulosCfg
from ..costes import Coste
from ..errores import ProviderError
from ..ffmpeg import duracion, silencio_final
from ..modelos import Escena, Palabra, token
from ..providers.base import Transcriber
from .base import Contexto, Paso


def t_ass(seg: float) -> str:
    h = int(seg // 3600)
    m = int(seg % 3600 // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ass_color(rgb: str) -> str:
    """RGB hex ("FF8C00") -> color ASS (&HBBGGRR&)."""
    rgb = rgb.lstrip("#")
    return f"&H{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}&"


def _escala(pct: float) -> str:
    n = round(pct * 100)
    return rf"\fscx{n}\fscy{n}"


def ancho_texto(texto: str, fuente: str, tamano: int) -> float:
    """Ancho aproximado en px de `texto` en negrita como lo pinta libass (su `Fontsize` es la
    altura de linea, no el cuerpo de la fuente)."""
    from ..plantillas import fuente as cargar_fuente  # Pillow solo hace falta con carteles

    f = cargar_fuente(f"{fuente}:bold", 100)
    asc, desc = f.getmetrics()
    return float(
        cargar_fuente(f"{fuente}:bold", round(tamano * 100 / (asc + desc))).getlength(texto)
    )


def caja_redondeada(w: float, h: float, r: float) -> str:
    """Dibujo ASS (\\p1) de un rectangulo redondeado de w x h con radio r."""
    r = min(r, w / 2, h / 2)
    k = r * 0.448  # bezier que aproxima un cuarto de circulo
    n = [round(x) for x in (w, h, r, k, w - r, h - r, w - k, h - k)]
    w_, h_, r_, k_, wr, hr, wk, hk = n
    return (
        f"m {r_} 0 l {wr} 0 b {wk} 0 {w_} {k_} {w_} {r_} l {w_} {hr} b {w_} {hk} {wk} {h_} {wr} {h_} "
        f"l {r_} {h_} b {k_} {h_} 0 {hk} 0 {hr} l 0 {r_} b 0 {k_} {k_} 0 {r_} 0"
    )


def lineas_carteles(
    carteles: list[tuple[str, float, float]], c: CartelesCfg, mon: MontajeCfg
) -> list[str]:
    """Fondo oscuro redondeado y texto en negrita; entran creciendo con un pequeno rebote cuando
    la voz dice la palabra y se desvanecen."""
    x, y = mon.ancho // 2, round(mon.alto * c.posicion_y)
    anim = r"\fad(90,320)\fscx35\fscy35\t(0,170,\fscx112\fscy112)\t(170,260,\fscx100\fscy100)"
    alfa = f"&H{round((1 - c.opacidad_fondo) * 255):02X}&"
    out = []
    for texto, ini, fin in carteles:
        ancho = min(mon.ancho * 0.92, ancho_texto(texto, c.fuente, c.tamano) + 2 * c.relleno)
        alto = c.tamano + c.relleno * 1.2
        caja = (
            rf"{{\an5\pos({x},{y})\bord0\shad0\1c{ass_color(c.color_fondo)}\1a{alfa}{anim}\p1}}"
            + caja_redondeada(ancho, alto, c.radio)
        )
        letras = rf"{{\an5\pos({x},{y})\b1\bord0\shad0\1c{ass_color(c.color_texto)}{anim}}}{texto}"
        out.append(f"Dialogue: 3,{t_ass(ini)},{t_ass(fin)},Cartel,,0,0,0,,{caja}")
        out.append(f"Dialogue: 4,{t_ass(ini)},{t_ass(fin)},Cartel,,0,0,0,,{letras}")
    return out


def generar_ass(
    palabras: list[Palabra],
    cfg: SubtitulosCfg,
    mon: MontajeCfg,
    titular: str = "",
    total: float = 0.0,
    carteles: list[tuple[str, float, float]] | None = None,
    ccfg: CartelesCfg | None = None,
) -> str:
    """Subtitulos de grupos de N palabras: la que suena en amarillo y algo mas grande; las de
    enfasis, en otro color y mas grandes al sonar. Opcional: titular al inicio, barra de progreso
    y carteles (`(texto, ini, fin)`); mientras hay un cartel, los subtitulos se reducen o se
    ocultan segun `ccfg.subtitulos`.
    """
    carteles, ccfg = carteles or [], ccfg or CartelesCfg()
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {mon.ancho}
PlayResY: {mon.alto}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Reel,{cfg.fuente},{cfg.tamano},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,{cfg.margen_v},1
Style: Titular,{cfg.fuente},{round(cfg.tamano * 1.7)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,10,4,5,60,60,0,1
Style: Cartel,{ccfg.fuente},{ccfg.tamano},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    activo, enfasis = ass_color(cfg.color_activo), ass_color(cfg.color_enfasis)
    n = cfg.palabras_por_grupo
    grupos = [palabras[i : i + n] for i in range(0, len(palabras), n)]
    lineas = []
    for gi, grupo in enumerate(grupos):
        fin_grupo = grupos[gi + 1][0].ini if gi + 1 < len(grupos) else grupo[-1].fin + 0.4
        for k, w in enumerate(grupo):
            fin = grupo[k + 1].ini if k + 1 < len(grupo) else fin_grupo
            con_cartel = any(a < (w.ini + fin) / 2 < b for _, a, b in carteles)
            if con_cartel and ccfg.subtitulos == "ocultar":
                continue
            base = ccfg.escala_subtitulos if con_cartel and ccfg.subtitulos == "reducir" else 1.0
            reset = "{\\c&HFFFFFF&" + _escala(base) + "}"
            partes = []
            for j, x in enumerate(grupo):
                t = x.w.upper() if cfg.mayusculas else x.w
                sonando = j == k
                if x.enfasis:
                    escala = _escala(base * (cfg.escala_enfasis if sonando else 1.0))
                    partes.append("{\\c" + enfasis + escala + "}" + t + reset)
                elif sonando:  # palabra que suena: amarilla y un poco mas grande
                    partes.append(
                        "{\\c" + activo + _escala(base * cfg.escala_activa) + "}" + t + reset
                    )
                else:
                    partes.append(t)
            prefijo = r"{\alpha&H50&" + _escala(base) + "}" if base != 1.0 else ""
            texto = prefijo + " ".join(partes)
            lineas.append(f"Dialogue: 0,{t_ass(w.ini)},{t_ass(fin)},Reel,,0,0,0,,{texto}")
    if titular and mon.titular:
        txt = titular.upper() if cfg.mayusculas else titular
        anim = r"\fad(0,250)\fscx40\fscy40\t(0,220,\fscx100\fscy100)"
        pos = rf"\an5\pos({mon.ancho // 2},{round(mon.alto * 0.40)})"
        lineas.append(
            f"Dialogue: 1,{t_ass(0)},{t_ass(mon.titular_s)},Titular,,0,0,0,,{{{pos}{anim}}}{txt}"
        )
    if mon.barra_progreso and total > 0:
        h, ms = mon.barra_altura, round(total * 1000)
        # rectangulo de ancho completo que se va revelando con un \clip animado
        clip0 = rf"\clip(0,{mon.alto - h},0,{mon.alto})"
        clip1 = rf"\clip(0,{mon.alto - h},{mon.ancho},{mon.alto})"
        dibujo = f"m 0 0 l {mon.ancho} 0 {mon.ancho} {h} 0 {h}"
        etiquetas = rf"\an7\pos(0,{mon.alto - h})\bord0\shad0\1c&HFFFFFF&\1a&H40&\p1{clip0}\t(0,{ms},{clip1})"
        lineas.append(f"Dialogue: 2,{t_ass(0)},{t_ass(total)},Reel,,0,0,0,,{{{etiquetas}}}{dibujo}")
    lineas += lineas_carteles(carteles, ccfg, mon)
    return cab + "\n".join(lineas) + "\n"


def marcar_enfasis(palabras: list[Palabra], escenas: list[Escena]) -> list[Palabra]:
    """Marca las palabras de enfasis: cada escena ocupa el tramo de palabras que le toca por
    proporcion (exacto si el texto coincide con el guion) y ahi se busca cada palabra clave."""
    n_guion = sum(len(e.texto.split()) for e in escenas)
    if not palabras or not n_guion:
        return palabras
    marcadas = [p.model_copy(update={"enfasis": False}) for p in palabras]
    k = 0
    for e in escenas:
        ini = round(k * len(palabras) / n_guion)
        k += len(e.texto.split())
        fin = round(k * len(palabras) / n_guion)
        for clave in e.enfasis:
            for idx in range(ini, min(fin, len(marcadas))):
                if token(marcadas[idx].w) == token(clave) and not marcadas[idx].enfasis:
                    marcadas[idx].enfasis = True
                    break
    return marcadas


def _norm(w: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()
    return "".join(c for c in sin_acentos if c.isalnum())


def _repartir(palabras: list[str], t0: float, t1: float) -> list[Palabra]:
    """Reparte un tramo de tiempo entre palabras, proporcional a su longitud."""
    if t1 <= t0:
        t1 = t0 + 0.1 * len(palabras)
    pesos = [len(_norm(w)) + 1 for w in palabras]
    out, t = [], t0
    for w, peso in zip(palabras, pesos, strict=True):
        fin = t + (t1 - t0) * peso / sum(pesos)
        out.append(Palabra(w=w, ini=round(t, 3), fin=round(fin, 3)))
        t = fin
    return out


def descartar_en_silencio(palabras: list[Palabra], silencio: float | None) -> list[Palabra]:
    """Quita las palabras que Whisper se inventa en el silencio del final del audio."""
    if silencio is None:
        return palabras
    dentro = [p for p in palabras if p.ini < silencio - 0.05]
    return dentro or palabras  # si todo cae en silencio, el detector se ha equivocado


def _casa(p: Palabra, guion: list[str]) -> bool:
    n = _norm(p.w)
    return any(difflib.SequenceMatcher(None, n, g).ratio() >= 0.5 for g in guion)


def _recortar(a: list[Palabra], i1: int, i2: int, guion: list[str]) -> tuple[int, int]:
    """En un tramo donde Whisper tiene mas palabras que el guion, quita de los bordes las que no
    se parecen a ninguna del guion (palabras fantasma): no estiran el tiempo de las reales."""
    while i2 - i1 > max(1, len(guion)) and not _casa(a[i2 - 1], guion):
        i2 -= 1
    while i2 - i1 > max(1, len(guion)) and not _casa(a[i1], guion):
        i1 += 1
    return i1, i2


def corregir_con_guion(whisper: list[Palabra], texto: str) -> list[Palabra]:
    """Texto del guion con los tiempos de Whisper.

    Alinea ambas secuencias (difflib) sobre palabras normalizadas: donde coinciden se
    hereda el tiempo; donde Whisper escribio otra cosa se reparte su tramo entre las
    palabras del guion; lo que Whisper invento se descarta. El resultado tiene exactamente
    las palabras del guion, asi el mapeo de escenas a tiempos es exacto.
    """
    g = [(w, _norm(w)) for w in texto.split() if _norm(w)]
    a = [p for p in whisper if _norm(p.w)]
    if not a:
        return []
    sm = difflib.SequenceMatcher(None, [_norm(p.w) for p in a], [n for _, n in g], autojunk=False)
    out: list[Palabra] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        nuevas = [w for w, _ in g[j1:j2]]
        if op == "equal":
            out += [
                Palabra(w=w, ini=a[i1 + k].ini, fin=a[i1 + k].fin) for k, w in enumerate(nuevas)
            ]
        elif op == "replace":
            i1, i2 = _recortar(a, i1, i2, [n for _, n in g[j1:j2]])
            out += _repartir(nuevas, a[i1].ini, a[i2 - 1].fin)
        elif op == "insert":
            t0 = out[-1].fin if out else 0.0
            t1 = a[i1].ini if i1 < len(a) else t0
            minimo = 0.08 * len(nuevas)
            if (
                t1 - t0 < minimo and out
            ):  # sin hueco en el audio: se toma el final de la palabra previa
                prev = out[-1]
                t0 = prev.fin - min(minimo, (prev.fin - prev.ini) / 2)
                out[-1] = prev.model_copy(update={"fin": round(t0, 3)})
                t1 = max(t1, prev.fin)
            out += _repartir(nuevas, t0, t1)
    return out


def coincidencia(whisper: list[Palabra], texto: str) -> float:
    """Similitud (0-1) entre lo que dice el audio y el guion, sobre palabras normalizadas."""
    a = [n for p in whisper if (n := _norm(p.w))]
    b = [n for w in texto.split() if (n := _norm(w))]
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


class PasoSubtitulos(Paso):
    nombre = "subtitulos"
    version = 4
    entradas = ("voz.mp3", "guion.json")
    salidas = ("palabras.json", "subs.ass")

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.subtitulos.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {
            "voz": hash_artefacto(ctx.carpeta, "voz.mp3"),
            "texto": ctx.guion().texto,
            "titular": ctx.guion().titular,
            "enfasis": [e.enfasis for e in ctx.guion().escenas],
            "voz_manual": ctx.meta.origen.get("voz") == "manual",
        }

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        return {
            "subtitulos": ctx.cfg.subtitulos.model_dump(),
            "montaje": ctx.cfg.montaje.model_dump(
                include={
                    "ancho",
                    "alto",
                    "cola_s",
                    "titular",
                    "titular_s",
                    "barra_progreso",
                    "barra_altura",
                }
            ),
        }

    def run(self, ctx: Contexto) -> Coste:
        c = ctx.cfg.subtitulos
        guion = ctx.guion()
        tr: Transcriber = ctx.proveedor("transcribe", c.proveedor)
        res = tr.transcribir(ctx.ruta("voz.mp3"), c.idioma, pista=guion.texto)
        crudas = descartar_en_silencio(res.palabras, silencio_final(ctx.ruta("voz.mp3")))
        if len(crudas) < len(res.palabras):
            ctx.log.info(
                "subtitulos: %d palabras de Whisper en el silencio final, descartadas: %s",
                len(res.palabras) - len(crudas),
                " ".join(p.w for p in res.palabras[len(crudas) :]),
            )
        res = res.model_copy(update={"palabras": crudas})
        palabras = res.palabras
        if ctx.meta.origen.get("voz") == "manual":
            r = coincidencia(res.palabras, guion.texto)
            if r < c.umbral_coincidencia:
                ctx.log.warning(
                    "la voz manual no coincide con el guion (similitud %.0f%%): se desactiva la "
                    "correccion ortografica y los subtitulos usan el texto de Whisper",
                    r * 100,
                )
            else:
                palabras = corregir_con_guion(res.palabras, guion.texto)
        else:
            palabras = corregir_con_guion(res.palabras, guion.texto)
        if not palabras:
            raise ProviderError("El transcriptor no devolvio palabras")
        ctx.log.info("subtitulos: %d palabras (Whisper: %d)", len(palabras), len(res.palabras))
        palabras = marcar_enfasis(palabras, guion.escenas)  # antes de guardar: el montaje las lee
        escribir_atomico(
            ctx.ruta("palabras.json"),
            json.dumps([p.model_dump() for p in palabras], ensure_ascii=False, indent=1),
        )
        total = duracion(ctx.ruta("voz.mp3")) + ctx.cfg.montaje.cola_s
        escribir_atomico(
            ctx.ruta("subs.ass"),
            generar_ass(palabras, c, ctx.cfg.montaje, titular=guion.titular, total=total),
        )
        return res.coste
