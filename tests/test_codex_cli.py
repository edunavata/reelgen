import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from reelgen.config import Config
from reelgen.errores import ConfigError, ProviderError
from reelgen.providers.llm.codex_cli import CodexCLI


@pytest.fixture
def proceso():
    with (
        patch("reelgen.providers.llm.codex_cli.shutil.which", return_value="/bin/codex"),
        patch("reelgen.providers.llm.codex_cli.subprocess.run") as run,
    ):
        yield run


def test_codex_envia_prompt_e_imagen(proceso: Mock, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "clave-de-prueba")
    monkeypatch.setenv("CODEX_HOME", "/sesion-de-codex")
    imagen = Path("fotograma.png")
    imagen.touch()
    cfg = Config()
    cfg.guion.modelo_codex = "gpt-prueba"

    def ejecutar(cmd, **kwargs):
        salida = Path(cmd[cmd.index("-o") + 1])
        assert salida.parent == Path(kwargs["cwd"])
        salida.write_text('{"guion": "sí"}', encoding="utf-8")
        return subprocess.CompletedProcess(
            cmd, 0, stderr="",
            stdout='{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5,'
                   '"cached_input_tokens":3}}\n',
        )  # fmt: skip

    proceso.side_effect = ejecutar
    resultado = CodexCLI(cfg=cfg).completar("instrucciones", "solicitud", imagen)

    assert resultado.texto == '{"guion": "sí"}'
    assert resultado.coste.usd == 0
    assert resultado.coste.modelo == "gpt-prueba"
    assert resultado.coste.tokens is not None
    assert resultado.coste.tokens.entrada == 10 and resultado.coste.tokens.cache_entrada == 3
    args, opciones = proceso.call_args
    cmd = args[0]
    assert cmd[:2] == ["/bin/codex", "exec"]
    assert "--json" in cmd
    assert cmd[cmd.index("--model") + 1] == "gpt-prueba"
    assert cmd[cmd.index("--image") + 1] == str(imagen.resolve())
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert "--ephemeral" in cmd and "--ignore-user-config" in cmd
    assert 'forced_login_method="chatgpt"' in cmd
    assert "instrucciones" in opciones["input"] and "solicitud" in opciones["input"]
    assert "OPENAI_API_KEY" not in opciones["env"]
    assert opciones["env"]["CODEX_HOME"] == "/sesion-de-codex"
    assert not Path(opciones["cwd"]).exists()


def test_codex_usa_modelo_predeterminado_y_exige_respuesta(proceso: Mock) -> None:
    proceso.return_value = subprocess.CompletedProcess([], 0, stdout="progreso", stderr="")
    with pytest.raises(ProviderError, match="resultado vacío"):
        CodexCLI(cfg=Config()).completar("s", "u")
    cmd = proceso.call_args.args[0]
    assert "--model" not in cmd and "--image" not in cmd


@pytest.mark.parametrize(
    ("stderr", "mensaje"),
    [
        ("Not logged in", "codex login"),
        ("429 Too Many Requests", "límite de uso"),
        ("fallo desconocido", "código 2"),
    ],
)
def test_codex_error_de_ejecucion(proceso: Mock, stderr: str, mensaje: str) -> None:
    proceso.return_value = subprocess.CompletedProcess([], 2, stdout="", stderr=stderr)
    with pytest.raises(ProviderError, match=mensaje):
        CodexCLI(cfg=Config()).completar("s", "u")


def test_codex_timeout(proceso: Mock) -> None:
    proceso.side_effect = subprocess.TimeoutExpired("codex", 300)
    with pytest.raises(ProviderError, match="no respondió en"):
        CodexCLI(cfg=Config()).completar("s", "u")


def test_codex_exige_cli() -> None:
    with (
        patch("reelgen.providers.llm.codex_cli.shutil.which", return_value=None),
        pytest.raises(ConfigError, match="Instala Codex CLI"),
    ):
        CodexCLI(cfg=Config()).completar("s", "u")
