"""TTS con ElevenLabs. Devuelve mp3. La clave va en .env (ELEVENLABS_API_KEY)."""

from pathlib import Path
from typing import Any

import httpx

from ...artefactos import escribir_atomico
from ...config import Config, Secretos
from ...costes import Coste
from ...errores import ConfigError, ProviderError
from ...http import Http
from ...pasos.voz import voice_settings
from ..base import Sintesis

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"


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
                    f"ElevenLabs: la voz {self.voice_id()} exige un plan de pago por API (las voces de la "
                    "libreria no estan en el plan gratuito). Usa una voz premade (p. ej. Adam, "
                    "pNInz6obpgDQGcFmaJgB) en [voz] voice_id o mejora el plan"
                ) from e
            raise
        if not r.content:
            raise ProviderError("ElevenLabs devolvio un audio vacio")
        escribir_atomico(destino, r.content)
        usd = len(texto) / 1000 * self.cfg.precios.tts_usd_por_1k_caracteres
        return Sintesis(coste=Coste(usd=usd, detalle=f"{len(texto)} caracteres"))

    def _pedir(self, clave: str, texto: str) -> httpx.Response:
        return self.http.post(
            URL.format(voice_id=self.voice_id()),
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": clave, "Accept": "audio/mpeg"},
            json={
                "text": texto,
                "model_id": self.cfg.voz.modelo,
                "voice_settings": voice_settings(self.cfg.voz),
            },
        )
