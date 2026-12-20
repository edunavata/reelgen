"""TTS con ElevenLabs (`/with-timestamps`): mp3 y tiempos por palabra en la misma llamada."""

import base64
import binascii
from pathlib import Path
from typing import Any

import httpx

from ...artefactos import escribir_atomico
from ...config import Config, Secretos, VozCfg
from ...costes import Coste, anotar_consumo
from ...errores import ConfigError, ProviderError
from ...http import Http
from ...modelos import Palabra
from ..base import Sintesis

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"


def voice_settings(v: VozCfg) -> dict[str, Any]:
    return {
        "stability": v.stability,
        "similarity_boost": v.similarity_boost,
        "style": v.style,
        "use_speaker_boost": v.use_speaker_boost,
        "speed": v.speed,
    }


def palabras_de(alineacion: dict[str, Any]) -> list[Palabra]:
    """Palabras (separadas por espacios) desde la alineacion por caracter. Una palabra acaba en
    su ultima letra: la puntuacion se come la pausa que la sigue."""
    out: list[Palabra] = []
    actual: dict[str, Any] | None = None
    for c, ini, fin in zip(
        alineacion["characters"],
        alineacion["character_start_times_seconds"],
        alineacion["character_end_times_seconds"],
        strict=True,
    ):
        if c.isspace():
            if actual:
                out.append(Palabra(**actual))
            actual = None
            continue
        if actual is None:
            actual = {"w": "", "ini": ini, "fin": fin}
        actual["w"] += c
        if c.isalnum():
            actual["fin"] = fin
    if actual:
        out.append(Palabra(**actual))
    return out


class ElevenLabs:
    nombre = "elevenlabs"

    def __init__(self, *, cfg: Config, secretos: Secretos, http: Http, **_: Any) -> None:
        self.cfg, self.secretos, self.http = cfg, secretos, http

    def voice_id(self) -> str:
        v = self.cfg.voz.voice_id or self.secretos.elevenlabs_voice_id
        if not v:
            raise ConfigError("Falta ELEVENLABS_VOICE_ID en .env (o [voz] voice_id en config.toml)")
        return v

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        clave = self.secretos.exigir("ELEVENLABS_API_KEY")
        try:
            r = self._pedir(clave, texto)
        except ProviderError as e:
            if "paid_plan_required" in str(e):
                raise ProviderError(
                    f"ElevenLabs: la voz {self.voice_id()} exige un plan de pago por API. Usa otra "
                    "voz en [voz] voice_id o mejora el plan"
                ) from e
            raise
        usd = len(texto) / 1000 * self.cfg.precios.tts_usd_por_1k_caracteres
        coste = anotar_consumo(
            Coste.api(self.cfg.voz.modelo, usd, detalle=f"{len(texto)} caracteres")
        )
        try:
            datos = r.json()
            audio = base64.b64decode(datos["audio_base64"], validate=True)
            palabras = palabras_de(datos["alignment"])
        except (ValueError, KeyError, TypeError, binascii.Error) as e:
            raise ProviderError(f"Respuesta inesperada de ElevenLabs: {r.text[:300]}") from e
        if not audio:
            raise ProviderError("ElevenLabs devolvio un audio vacio")
        escribir_atomico(destino, audio)
        return Sintesis(coste=coste, palabras=palabras)

    def _pedir(self, clave: str, texto: str) -> httpx.Response:
        return self.http.post(
            URL.format(voice_id=self.voice_id()),
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": clave},
            json={
                "text": texto,
                "model_id": self.cfg.voz.modelo,
                "voice_settings": voice_settings(self.cfg.voz),
            },
        )
