import json
import logging
from pathlib import Path

import pytest

from reelgen.config import Config, Secretos, cargar
from reelgen.costes import Coste
from reelgen.errores import ConfigError, ProviderError
from reelgen.pasos.base import Contexto, leer_guion
from reelgen.pasos.guion import PasoGuion, parsear, prompt_sistema
from reelgen.providers.base import Completado
from reelgen.providers.llm.claude_cli import ClaudeCLI
from reelgen.providers.llm.fake import FakeLLM


class Guionista:
    """LLM de mentira que va devolviendo respuestas predefinidas y guarda lo que recibe."""

    nombre = "guionista"

    def __init__(self, *respuestas: str) -> None:
        self.respuestas = list(respuestas)
        self.usuarios: list[str] = []

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        self.usuarios.append(usuario)
        return Completado(texto=self.respuestas.pop(0), coste=Coste(usd=0.01))


def valido() -> str:
    return FakeLLM().completar("", "idea").texto


def corto() -> str:
    g = json.loads(valido())
    g["frases"] = g["frases"][:2]
    return json.dumps(g)


def ctx_con(tmp_path: Path, llm: object, cfg: Config | None = None) -> Contexto:
    (tmp_path / "idea.txt").write_text("mi idea\n")
    ctx = Contexto(cfg=cfg or Config(), secretos=Secretos(), carpeta=tmp_path,
                   log=logging.getLogger("t"))  # fmt: skip
    ctx._proveedores[("llm", "claude")] = llm
    return ctx


def test_parsear_tolera_vallas_de_codigo() -> None:
    g, errores = parsear("```json\n" + valido() + "\n```")
    assert g and not errores and g.frases[0].texto.startswith("¿Sabías")


@pytest.mark.parametrize("basura", ["sin json", '{"titulo": "x"}', "{no es json}"])
def test_parsear_rechaza(basura: str) -> None:
    g, errores = parsear(basura)
    assert g is None and errores


def test_reintenta_pasando_los_errores_concretos(tmp_path: Path) -> None:
    llm = Guionista(corto(), valido())
    coste = PasoGuion().run(ctx_con(tmp_path, llm))
    assert len(llm.usuarios) == 2 and llm.usuarios[0] == "mi idea"
    assert "tienes 2 frases, debe haber entre 3 y 14" in llm.usuarios[1]
    assert coste.usd == pytest.approx(0.02) and leer_guion(tmp_path / "guion.json").frases


def test_agota_reintentos(tmp_path: Path) -> None:
    cfg = Config(guion={"reintentos": 1})  # type: ignore[arg-type]
    with pytest.raises(ProviderError, match="tras 2 intentos"):
        PasoGuion().run(ctx_con(tmp_path, Guionista(corto(), corto()), cfg))


def test_prompt_remate_sin_moraleja_lugar_y_animacion_concreta(tmp_path: Path) -> None:
    ctx = ctx_con(tmp_path, None)
    p = prompt_sistema(ctx)
    assert "Nunca una moraleja explícita" in p and '"lugar"' in p
    assert "acción física concreta" in p and "aunque la frase sea larga" in p
    assert "{{" not in p and ctx.cfg.guion.tono in p


@pytest.mark.parametrize("formato", ["curiosidad", "humor", "top5"])
def test_cada_formato_trae_su_tono_y_ejemplo(formato: str) -> None:
    g = cargar(cli={"formato": formato}).cfg.guion
    assert g.prompt == "guion.md" and len(g.tono) > 40 and len(g.ejemplo) > 200


def test_video_de_la_version_anterior_da_error_claro(tmp_path: Path) -> None:
    (tmp_path / "guion.json").write_text(json.dumps({"titulo": "x", "escenas": []}))
    with pytest.raises(ConfigError, match="version anterior.*Crea uno nuevo"):
        leer_guion(tmp_path / "guion.json")


def test_claude_cli_parsea_el_json_de_salida() -> None:
    salida = json.dumps({"result": '{"a": 1}', "total_cost_usd": 0.004, "is_error": False})
    r = ClaudeCLI.parsear(0, salida)
    assert r.texto == '{"a": 1}' and r.coste.usd == 0.0 and "0.0040" in r.coste.detalle


def test_claude_cli_errores_accionables() -> None:
    with pytest.raises(ProviderError, match="no devolvio JSON .codigo 1.: Not logged in"):
        ClaudeCLI.parsear(1, "", "Not logged in")
    with pytest.raises(ProviderError, match="fallo: limite"):
        ClaudeCLI.parsear(1, json.dumps({"is_error": True, "result": "limite"}))


def test_claude_cli_comando_aislado(cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("reelgen.providers.llm.claude_cli.shutil.which", lambda _: "/bin/claude")
    cmd = ClaudeCLI(cfg=cfg).comando("SISTEMA")
    assert cmd[1] == "-p" and "--tools" in cmd and cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert cmd[cmd.index("--system-prompt") + 1] == "SISTEMA" and "--bare" not in cmd


def test_claude_cli_con_imagen_la_manda_en_el_mensaje(
    cfg: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vistos: list[tuple[list[str], str]] = []

    class R:
        returncode, stderr = 0, ""
        stdout = '{"type":"system"}\n' + json.dumps({"type": "result", "result": "ok",
                                                      "is_error": False}) + "\n"  # fmt: skip

    def run(cmd: list[str], input: str, **_: object) -> R:
        vistos.append((cmd, input))
        return R()

    monkeypatch.setattr("reelgen.providers.llm.claude_cli.shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("reelgen.providers.llm.claude_cli.subprocess.run", run)
    (tmp_path / "h.png").write_bytes(b"png")
    assert ClaudeCLI(cfg=cfg).completar("S", "mira", tmp_path / "h.png").texto == "ok"
    cmd, entrada = vistos[0]
    assert cmd[cmd.index("--input-format") + 1] == "stream-json"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    contenido = json.loads(entrada)["message"]["content"]
    assert contenido[0]["type"] == "image" and contenido[1] == {"type": "text", "text": "mira"}


def test_ajuste_guion_se_anade_al_mensaje_y_entra_en_la_huella(tmp_path: Path) -> None:
    from reelgen import pipeline

    llm = Guionista(valido(), valido())
    ctx = ctx_con(tmp_path, llm)
    paso = PasoGuion()
    assert pipeline.ejecutar(ctx, [paso]) == {"guion": "hecho"}
    assert pipeline.ejecutar(ctx, [paso]) == {"guion": "saltado"}

    (tmp_path / "ajuste_guion.txt").write_text("Hazlo mas corto: unas 30 palabras.\n")
    assert pipeline.ejecutar(ctx, [paso]) == {"guion": "hecho"}
    assert llm.usuarios == ["mi idea", "mi idea\n\nHazlo mas corto: unas 30 palabras."]
    assert pipeline.ejecutar(ctx, [paso]) == {"guion": "saltado"}


def test_huella_codex_solo_depende_del_modelo_activo(tmp_path: Path) -> None:
    ctx = ctx_con(tmp_path, Guionista())
    g = ctx.cfg.guion
    g.proveedor = "codex"
    g.modelo_codex = "modelo-a"
    paso = PasoGuion()
    inicial = paso.config_relevante(ctx)
    assert inicial["modelo"] == "modelo-a"
    g.modelo = "otro-claude"
    assert paso.config_relevante(ctx) == inicial
    g.modelo_codex = "modelo-b"
    assert paso.config_relevante(ctx) != inicial
