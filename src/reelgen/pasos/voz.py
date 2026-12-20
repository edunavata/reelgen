"""Paso 2: guion -> voz.mp3 (TTS) con control de duracion."""

from typing import Any

from .. import ritmo
from ..artefactos import escribir_atomico
from ..config import VozCfg
from ..costes import Coste
from ..errores import ReelgenError
from ..ffmpeg import correr, duracion
from ..modelos import Guion
from ..providers.base import TTSProvider
from .base import Contexto, Paso

TOLERANCIA_S = 0.05
CIERRES = (".", "?", "!", "…")  # puntuacion fuerte: la voz cierra la frase y baja el tono
COLAS = "\"'»”)"  # comillas o cierre detras del punto


def texto_para_voz(guion: Guion, v: VozCfg) -> str:
    """Lo que se manda al TTS: cada escena acaba en puntuacion fuerte y entre escenas hay una
    pausa real. eleven_v3 no admite <break>: parrafo aparte, y su etiqueta de emocion delante;
    multilingual_v2 si: <break> de `pausa_s` (y no entiende etiquetas, se omiten)."""
    v3 = v.modelo == "eleven_v3"
    partes = []
    for e in guion.escenas:
        t = " ".join(e.texto.split())
        if not t.rstrip(COLAS).endswith(CIERRES):
            t = t.rstrip(",;:-— ") + "."
        if v3 and e.emocion.strip():
            t = f"[{e.emocion.strip().strip('[]')}] {t}"
        partes.append(t)
    return ("\n\n" if v3 else f' <break time="{v.pausa_s:g}s" />\n').join(partes)


def voice_settings(v: VozCfg) -> dict[str, Any]:
    return {
        "stability": v.stability,
        "similarity_boost": v.similarity_boost,
        "style": v.style,
        "use_speaker_boost": v.use_speaker_boost,
        "speed": v.speed,
    }


class GuionLargo(ReelgenError):
    """La voz no cabe ni acelerada al maximo: el pipeline rehace el guion mas corto (una vez)."""


def plan_atempo(dur: float, maximo: float, atempo_max: float) -> tuple[float, float]:
    """(factor de aceleracion, duracion final). Factor 1.0 si ya cabe."""
    if dur <= maximo:
        return 1.0, dur
    factor = min(dur / maximo, atempo_max)
    return factor, dur / factor


class PasoVoz(Paso):
    nombre = "voz"
    pieza = "voz"
    version = 3
    entradas = ("guion.json",)
    salidas = ("voz.mp3",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.voz.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        # el texto tal y como se manda (con pausas y emociones); los prompts de imagen no afectan
        return {"texto": texto_para_voz(ctx.guion(), ctx.cfg.voz)}

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        v = ctx.cfg.voz
        return {
            "proveedor": v.proveedor,
            "modelo": v.modelo,
            "voice_id": v.voice_id or ctx.secretos.elevenlabs_voice_id,
            "duracion_max_s": v.duracion_max_s,
            "atempo_max": v.atempo_max,
            "voice_settings": voice_settings(v),
        }

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if ctx.cfg.voz.proveedor == "fake":
            return 0.0
        g = ctx.cfg.guion
        caracteres = (
            (g.duracion_min_s + g.duracion_max_s) / 2 * g.palabras_por_segundo * 6.3
            if incierto
            else len(texto_para_voz(ctx.guion(), ctx.cfg.voz))
        )
        return caracteres / 1000 * ctx.cfg.precios.tts_usd_por_1k_caracteres

    def run(self, ctx: Contexto) -> Coste:
        v, guion = ctx.cfg.voz, ctx.guion()
        tts: TTSProvider = ctx.proveedor("tts", v.proveedor)
        crudo = ctx.ruta(".voz_cruda.mp3")
        texto = texto_para_voz(guion, v)
        res = tts.sintetizar(texto, crudo)
        dur = duracion(crudo)
        if v.proveedor != "fake":  # el ritmo medido de esta voz calibra los siguientes guiones
            ritmo.registrar(ritmo.clave_voz(ctx.cfg, ctx.secretos), len(guion.texto.split()) / dur)
        factor, final = plan_atempo(dur, v.duracion_max_s, v.atempo_max)
        if factor > 1.0:
            ctx.log.info(
                "voz: %.1f s > %.0f s, acelero x%.3f (queda en %.1f s)",
                dur,
                v.duracion_max_s,
                factor,
                final,
            )
            acelerada = ctx.ruta(".voz_acelerada.mp3")
            correr(
                ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", crudo.name,
                 "-filter:a", f"atempo={factor:.4f}", acelerada.name],
                ctx.carpeta,
            )  # fmt: skip
            crudo.unlink()
            crudo = acelerada
        if final > v.duracion_max_s + TOLERANCIA_S:
            self._excede(ctx, dur, len(guion.texto.split()), final)
        crudo.replace(ctx.ruta("voz.mp3"))
        return res.coste

    def _excede(self, ctx: Contexto, dur: float, n_palabras: int, final: float) -> None:
        v = ctx.cfg.voz
        aviso = f"La voz dura {final:.1f} s incluso acelerada x{v.atempo_max}; el maximo es {v.duracion_max_s:.0f} s"
        ajuste = ctx.ruta("ajuste_guion.txt")
        if v.si_excede == "regenerar" and not ajuste.exists():
            objetivo = int(n_palabras * v.duracion_max_s * v.atempo_max / dur * 0.95)
            escribir_atomico(
                ajuste,
                f"El guion anterior duro {dur:.0f} s de voz y el maximo es {v.duracion_max_s:.0f} s. "
                f"Hazlo mas corto: unas {objetivo} palabras en total como maximo, "
                "conservando el gancho y el cierre en bucle.\n",
            )
            raise GuionLargo(aviso + ": rehago el guion mas corto")
        ctx.log.warning("%s. Acorta el guion (guion.palabras_max) o sube voz.duracion_max_s", aviso)
