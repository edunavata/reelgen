"""Paso voz: guion -> voz.mp3 con los silencios recortados y los tiempos de cada palabra
(`.voz_tiempos.json`, que el paso subtitulos usa si la voz no ha cambiado)."""

import json
from typing import Any

from ..artefactos import escribir_atomico, sha
from ..costes import Coste
from ..errores import ProviderError, ReelgenError
from ..ffmpeg import correr, duracion, silencios
from ..modelos import Palabra
from ..providers.base import TTSProvider
from ..providers.tts.elevenlabs import voice_settings
from .base import Contexto, Paso

TIEMPOS = ".voz_tiempos.json"


class GuionLargo(ReelgenError):
    """La voz supera duracion_max_s: el pipeline rehace el guion mas corto (una vez)."""


def tramos_sin_pausas(
    sil: list[tuple[float, float]], total: float, pausa: float
) -> list[tuple[float, float]]:
    """Tramos del audio que se conservan: cada silencio queda en `pausa` (mitad a cada lado) y
    el del principio casi desaparece."""
    m, tramos, t = pausa / 2, [], 0.0
    for a, b in sil:
        a2, b2 = (max(t, a + m), b - m) if a > 0.01 else (t, b - 0.05)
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


def recortar_pausas(
    ctx: Contexto, crudo: str, destino: str, palabras: list[Palabra]
) -> list[Palabra]:
    ruta = ctx.ruta(crudo)
    tramos = tramos_sin_pausas(silencios(ruta, ctx.cfg.voz.pausa_max_s), duracion(ruta),
                               ctx.cfg.voz.pausa_max_s)  # fmt: skip
    filtro = "".join(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS[s{k}];"
                     for k, (a, b) in enumerate(tramos))  # fmt: skip
    filtro += "".join(f"[s{k}]" for k in range(len(tramos))) + f"concat=n={len(tramos)}:v=0:a=1"
    correr(["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", crudo,
            "-filter_complex", filtro, "-c:a", "libmp3lame", "-q:a", "2", destino], ctx.carpeta)  # fmt: skip
    return [Palabra(w=p.w, ini=round(mover(p.ini, tramos), 3), fin=round(mover(p.fin, tramos), 3))
            for p in palabras]  # fmt: skip


def puede_regenerar(ctx: Contexto) -> bool:
    return (
        ctx.cfg.voz.si_excede == "regenerar"
        and ctx.meta.origen.get("guion", "generado") == "generado"
        and ctx.meta.origen.get("voz", "generado") == "generado"
        and not ctx.ruta("ajuste_guion.txt").exists()
    )


class PasoVoz(Paso):
    nombre = "voz"
    pieza = "voz"
    version = 5
    entradas = ("guion.json",)
    salidas = ("voz.mp3",)

    def proveedor(self, ctx: Contexto) -> str:
        return ctx.cfg.voz.proveedor

    def huella_entradas(self, ctx: Contexto) -> dict[str, Any]:
        return {"texto": ctx.guion().texto}  # los prompts de imagen no afectan a la voz

    def config_relevante(self, ctx: Contexto) -> dict[str, Any]:
        v = ctx.cfg.voz
        return {"proveedor": v.proveedor, "modelo": v.modelo, "pausa_max_s": v.pausa_max_s,
                "duracion_max_s": v.duracion_max_s, "si_excede": v.si_excede,
                "voice_id": v.voice_id or ctx.secretos.elevenlabs_voice_id,
                "voice_settings": voice_settings(v)}  # fmt: skip

    def coste_estimado(self, ctx: Contexto, incierto: bool) -> float:
        if ctx.cfg.voz.proveedor == "fake":
            return 0.0
        caracteres = 520 if incierto else len(ctx.guion().texto)
        return caracteres / 1000 * ctx.cfg.precios.tts_usd_por_1k_caracteres

    def run(self, ctx: Contexto) -> Coste:
        texto = ctx.guion().texto
        tts: TTSProvider = ctx.proveedor("tts", ctx.cfg.voz.proveedor)
        res = ctx.llamada(
            self.nombre, tts.nombre, lambda: tts.sintetizar(texto, ctx.ruta(".voz_cruda.mp3")),
            modelo=ctx.cfg.voz.modelo,
        )  # fmt: skip
        if len(res.palabras) != len(texto.split()):
            raise ProviderError(f"la voz trae {len(res.palabras)} palabras con tiempo y el guion "
                                f"tiene {len(texto.split())}")  # fmt: skip
        antes = duracion(ctx.ruta(".voz_cruda.mp3"))
        palabras = recortar_pausas(ctx, ".voz_cruda.mp3", ".voz.tmp.mp3", res.palabras)
        ctx.ruta(".voz.tmp.mp3").replace(ctx.ruta("voz.mp3"))
        ctx.ruta(".voz_cruda.mp3").unlink()
        escribir_atomico(ctx.ruta(TIEMPOS), json.dumps(
            {"voz": sha(ctx.ruta("voz.mp3").read_bytes()),
             "palabras": [p.model_dump() for p in palabras]}, ensure_ascii=False))  # fmt: skip
        despues = duracion(ctx.ruta("voz.mp3"))
        ctx.log.info("voz: %.1f s, %.1f s sin las pausas largas", antes, despues)
        if despues > ctx.cfg.voz.duracion_max_s:
            self._excede(ctx, despues, len(texto.split()))
        return res.coste

    def _excede(self, ctx: Contexto, dur: float, n_palabras: int) -> None:
        v = ctx.cfg.voz
        aviso = f"La voz dura {dur:.1f} s (maximo {v.duracion_max_s:g} s)"
        ajuste = ctx.ruta("ajuste_guion.txt")
        origen_guion = ctx.meta.origen.get("guion", "generado")
        if puede_regenerar(ctx):
            objetivo = max(1, int(n_palabras * v.duracion_max_s / dur * 0.9))
            escribir_atomico(
                ajuste,
                f"El guion anterior duro {dur:.1f} s de voz y el maximo es {v.duracion_max_s:g} s. "
                f"Hazlo mas corto: unas {objetivo} palabras en total como maximo, "
                "conservando el gancho y el remate.\n",
            )
            raise GuionLargo(f"{aviso}: rehago el guion mas corto")
        motivo = (
            f"guion {origen_guion}, no se rehace"
            if origen_guion != "generado"
            else "ya se rehizo una vez"
            if ajuste.exists()
            else "voz.si_excede = avisar"
        )
        ctx.log.warning("%s (%s)", aviso, motivo)
