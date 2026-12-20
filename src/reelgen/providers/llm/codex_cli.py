"""LLM mediante Codex CLI con la sesión de ChatGPT."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ...config import Config
from ...costes import Coste, Tokens, anotar_consumo
from ...errores import ConfigError, ProviderError
from ..base import Completado

TIMEOUT_S = 300


class CodexCLI:
    nombre = "codex"

    def __init__(self, *, cfg: Config, **_: Any) -> None:
        self.modelo = cfg.guion.modelo_codex

    def comando(self, salida: Path, imagen: Path | None = None) -> list[str]:
        exe = shutil.which("codex")
        if not exe:
            raise ConfigError(
                "No encuentro el comando `codex`. Instala Codex CLI y ejecuta `codex login` "
                "para iniciar sesión con ChatGPT, o usa --llm openrouter"
            )
        cmd = [
            exe, "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--sandbox", "read-only", "--no-subagents",
            "--disable", "shell_tool", "--disable", "hooks",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", 'forced_login_method="chatgpt"', "-o", str(salida),
        ]  # fmt: skip
        if self.modelo:
            cmd += ["--model", self.modelo]
        if imagen is not None:
            cmd += ["--image", str(imagen.resolve())]
        return cmd

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        entrada = f"{sistema}\n\nSolicitud del usuario:\n{usuario}"
        entorno = os.environ.copy()
        for clave in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
            entorno.pop(clave, None)

        with tempfile.TemporaryDirectory(prefix="reelgen-codex-") as neutra:
            salida = Path(neutra) / "respuesta.txt"
            cmd = self.comando(salida, imagen)
            try:
                resultado = subprocess.run(
                    cmd,
                    input=entrada,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=neutra,
                    env=entorno,
                    timeout=TIMEOUT_S,
                )
            except subprocess.TimeoutExpired as e:
                raise ProviderError(f"`codex exec` no respondió en {TIMEOUT_S} s") from e
            except OSError as e:
                raise ProviderError(f"No se pudo ejecutar `codex exec`: {e}") from e
            coste = Coste(
                real_usd=0.0, modelo=self.modelo or None, detalle="suscripción de ChatGPT"
            )
            for linea in resultado.stdout.splitlines():
                try:
                    evento = json.loads(linea)
                except ValueError:
                    continue
                if isinstance(evento, dict) and evento.get("type") == "turn.completed":
                    uso = evento.get("usage")
                    if isinstance(uso, dict):
                        coste.tokens = Tokens.desde(
                            uso, "input_tokens", "output_tokens", uso.get("cached_input_tokens")
                        )
            if coste.tokens is not None:
                anotar_consumo(coste)
            if resultado.returncode:
                self._error(resultado.returncode, resultado.stderr or resultado.stdout)
            try:
                texto = salida.read_text(encoding="utf-8") if salida.exists() else ""
            except (OSError, UnicodeError) as e:
                raise ProviderError(f"No se pudo leer la respuesta de `codex exec`: {e}") from e

        if not texto.strip():
            raise ProviderError("`codex exec` devolvió un resultado vacío")
        return Completado(texto=texto, coste=coste)

    @staticmethod
    def _error(codigo: int, salida: str) -> None:
        if re.search(r"usage limit|rate.?limit|limit reached|quota|\b429\b", salida, re.I):
            raise ProviderError(
                "`codex exec` ha agotado el límite de uso de la suscripción. Espera a que se "
                "renueve o cambia el backend de esa etapa a openrouter en config.toml"
            )
        if re.search(r"log.?in|logged (in|out)|authenticat|unauthorized|\b401\b", salida, re.I):
            raise ProviderError(
                "`codex exec` requiere una sesión de ChatGPT válida. Ejecuta `codex login`"
            )
        raise ProviderError(f"`codex exec` falló (código {codigo}): {salida.strip()[-400:]}")
