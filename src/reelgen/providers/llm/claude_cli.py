"""LLM via Claude Code en modo headless: usa la suscripcion, no gasta creditos de API.

Una sola vuelta, sin herramientas y sin los hooks/plugins/CLAUDE.md del usuario (que
inyectarian estilos ajenos al guion): se ejecuta desde una carpeta neutra y solo con ajustes
de proyecto. `--bare` no sirve aqui porque desactiva el login por suscripcion.
"""

import json
import re
import shutil
import subprocess
import tempfile
from typing import Any

from ...config import Config
from ...costes import Coste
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

    def completar(self, sistema: str, usuario: str) -> Completado:
        with tempfile.TemporaryDirectory(prefix="reelgen-claude-") as neutra:
            try:
                r = subprocess.run(
                    self.comando(sistema), input=usuario, capture_output=True, text=True,
                    cwd=neutra, timeout=TIMEOUT_S,
                )  # fmt: skip
            except subprocess.TimeoutExpired as e:
                raise ProviderError(f"`claude -p` no respondio en {TIMEOUT_S} s") from e
        return self.parsear(r.returncode, r.stdout, r.stderr)

    @staticmethod
    def parsear(codigo: int, salida: str, err: str = "") -> Completado:
        try:
            datos = json.loads(salida)
        except json.JSONDecodeError:
            detalle = (err or salida).strip()[-400:]
            raise ProviderError(
                f"`claude -p` no devolvio JSON (codigo {codigo}): {detalle}"
            ) from None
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
        lista = float(datos.get("total_cost_usd") or 0.0)
        # suscripcion: el coste real es 0; se anota el de lista solo como informacion
        return Completado(
            texto=texto, coste=Coste(usd=0.0, detalle=f"suscripcion (lista ~{lista:.4f} USD)")
        )
