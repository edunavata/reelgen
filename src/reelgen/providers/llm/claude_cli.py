"""LLM via Claude Code en modo headless: usa la suscripcion, no gasta creditos de API.

Una sola vuelta, sin herramientas y sin los hooks/plugins/CLAUDE.md del usuario (que
inyectarian estilos ajenos al guion): se ejecuta desde una carpeta neutra y solo con ajustes
de proyecto. `--bare` no sirve aqui porque desactiva el login por suscripcion.
"""

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ...config import Config
from ...costes import Coste, Tokens, anotar_consumo, importe
from ...errores import ConfigError, ProviderError
from ..base import Completado

TIMEOUT_S = 300


class ClaudeCLI:
    nombre = "claude"

    def __init__(self, *, cfg: Config, **_: Any) -> None:
        self.modelo = cfg.guion.modelo

    def comando(self, sistema: str) -> list[str]:
        exe = shutil.which("claude")
        if not exe:
            raise ConfigError(
                "No encuentro el comando `claude`. Instala Claude Code e inicia sesion, "
                "o usa --llm openrouter"
            )
        return [
            exe, "-p", "--output-format", "json", "--model", self.modelo,
            "--tools", "", "--setting-sources", "project", "--disable-slash-commands",
            "--no-session-persistence", "--system-prompt", sistema,
        ]  # fmt: skip

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        cmd, entrada = self.comando(sistema), usuario
        if imagen is not None:  # con --tools "" no puede leer ficheros: la imagen va en el mensaje
            cmd[cmd.index("--output-format") + 1] = "stream-json"
            cmd += ["--input-format", "stream-json", "--verbose"]
            datos = base64.b64encode(imagen.read_bytes()).decode()
            entrada = json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": datos}},
                {"type": "text", "text": usuario}]}}) + "\n"  # fmt: skip
        with tempfile.TemporaryDirectory(prefix="reelgen-claude-") as neutra:
            try:
                r = subprocess.run(
                    cmd, input=entrada, capture_output=True, text=True,
                    cwd=neutra, timeout=TIMEOUT_S,
                )  # fmt: skip
            except subprocess.TimeoutExpired as e:
                raise ProviderError(f"`claude -p` no respondio en {TIMEOUT_S} s") from e
        salida = r.stdout
        if imagen is not None:  # stream-json: una linea por evento; el resultado es la ultima
            lineas = [x for x in salida.splitlines() if '"type":"result"' in x.replace(" ", "")]
            salida = lineas[-1] if lineas else salida
        return self.parsear(r.returncode, salida, r.stderr, modelo=self.modelo)

    @staticmethod
    def parsear(codigo: int, salida: str, err: str = "", *, modelo: str = "") -> Completado:
        try:
            datos = json.loads(salida)
        except json.JSONDecodeError:
            detalle = (err or salida).strip()[-400:]
            raise ProviderError(
                f"`claude -p` no devolvio JSON (codigo {codigo}): {detalle}"
            ) from None
        lista = importe(datos.get("total_cost_usd"))
        uso = datos.get("usage")
        modelos = datos.get("modelUsage")
        if isinstance(modelos, dict) and len(modelos) == 1:
            modelo = next(iter(modelos))
        coste = Coste(
            real_usd=0.0, tarifa_suscripcion_usd=lista, modelo=modelo or None,
            detalle=f"suscripcion (lista ~{lista or 0.0:.4f} USD)",
            tokens=Tokens.desde(uso, "input_tokens", "output_tokens", uso.get("cache_read_input_tokens"))
            if isinstance(uso, dict) else None,
        )  # fmt: skip
        if lista is not None or coste.tokens is not None:
            anotar_consumo(coste)
        if codigo != 0 or datos.get("is_error"):
            motivo = str(datos.get("result") or err or datos.get("subtype", ""))[:400]
            if re.search(r"usage limit|rate.?limit|limit reached|quota|\b429\b", motivo, re.I):
                raise ProviderError(
                    f"`claude -p` ha agotado el limite de la suscripcion ({motivo}). Espera a que "
                    "se renueve o cambia el backend de esa etapa a openrouter en config.toml"
                )
            raise ProviderError(f"`claude -p` fallo: {motivo}")
        texto = datos.get("result")
        if not isinstance(texto, str) or not texto.strip():
            raise ProviderError("`claude -p` devolvio un resultado vacio")
        return Completado(texto=texto, coste=coste)
