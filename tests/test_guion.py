import json
import logging
from pathlib import Path

import pytest

from reelgen.config import Config, GuionCfg, Secretos
from reelgen.costes import Coste
from reelgen.errores import ValidationError
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import PasoGuion, parsear, pedir_guion
from reelgen.providers.base import Completado
from reelgen.providers.llm.claude_cli import ClaudeCLI
from reelgen.providers.llm.fake import FakeLLM

LOG = logging.getLogger("t")


class Guionista:
    """LLM de mentira que va devolviendo respuestas predefinidas y guarda lo que recibe."""

    nombre = "guionista"

    def __init__(self, *respuestas: str) -> None:
        self.respuestas = list(respuestas)
        self.usuarios: list[str] = []

    def completar(self, sistema: str, usuario: str) -> Completado:
        self.usuarios.append(usuario)
        return Completado(texto=self.respuestas.pop(0), coste=Coste(usd=0.01))


def valido() -> str:
    return FakeLLM().completar("", "idea").texto


def corto() -> str:
    g = json.loads(valido())
    g["escenas"] = g["escenas"][:4]
    return json.dumps(g)


def test_parsear_tolera_vallas_de_codigo() -> None:
    assert parsear("```json\n" + valido() + "\n```").gancho.startswith("¿Sabías")


@pytest.mark.parametrize("basura", ["sin json", '{"titulo": "x"}', "{no es json}"])
def test_parsear_rechaza(basura: str) -> None:
    with pytest.raises(ValidationError):
        parsear(basura)


def test_reintenta_pasando_los_errores_concretos(cfg: Config) -> None:
    llm = Guionista(corto(), valido())
    g, coste = pedir_guion(llm, "sistema", "mi idea", cfg.guion, LOG)  # type: ignore[arg-type]
    assert len(g.escenas) == 11 and len(llm.usuarios) == 2
    assert llm.usuarios[0] == "mi idea"
    assert "tienes 4 escenas, debe haber entre 9 y 12" in llm.usuarios[1]
    assert "palabras en total" in llm.usuarios[1] and "mi idea" in llm.usuarios[1]
    assert coste.usd == pytest.approx(0.02)


def test_json_invalido_tambien_se_reintenta(cfg: Config) -> None:
    llm = Guionista("lo siento, no puedo", valido())
    g, _ = pedir_guion(llm, "s", "idea", cfg.guion, LOG)  # type: ignore[arg-type]
    assert g.titulo and "no contiene JSON" in llm.usuarios[1]


def test_agota_reintentos(cfg: Config) -> None:
    llm = Guionista(corto(), corto(), corto())
    with pytest.raises(ValidationError, match="tras 3 intentos") as e:
        pedir_guion(llm, "s", "idea", cfg.guion, LOG)  # type: ignore[arg-type]
    assert len(llm.usuarios) == 3 and e.value.errores


def test_reintentos_configurables() -> None:
    llm = Guionista(corto())
    with pytest.raises(ValidationError, match="tras 1 intentos"):
        pedir_guion(llm, "s", "idea", GuionCfg(reintentos=0), LOG)  # type: ignore[arg-type]


def ctx_con(tmp_path: Path, llm: Guionista, **guion: object) -> Contexto:
    (tmp_path / "idea.txt").write_text("idea")
    c = Contexto(
        cfg=Config(guion=GuionCfg(**guion)),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=LOG,
    )
    c._proveedores[("llm", "claude")] = llm
    return c


def con_aviso() -> str:
    g = json.loads(valido())
    g["aviso"] = "La idea es subjetiva."
    return json.dumps(g)


def test_aviso_no_interactivo_para_por_defecto(tmp_path: Path) -> None:
    ctx = ctx_con(tmp_path, Guionista(con_aviso()))
    with pytest.raises(ValidationError, match="La idea es subjetiva"):
        PasoGuion().run(ctx)
    assert not (tmp_path / "guion.json").exists()  # sin salida: no se salta al reanudar


def test_aviso_continuar_configurable(tmp_path: Path) -> None:
    ctx = ctx_con(tmp_path, Guionista(con_aviso()), si_aviso="continuar")
    PasoGuion().run(ctx)
    assert json.loads((tmp_path / "guion.json").read_text())["aviso"] == "La idea es subjetiva."


def test_aviso_interactivo_pregunta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = ctx_con(tmp_path, Guionista(con_aviso()))
    ctx.interactivo = True
    monkeypatch.setattr("reelgen.pasos.guion.Confirm.ask", lambda *a, **k: True)
    PasoGuion().run(ctx)
    assert (tmp_path / "guion.json").exists()


def test_claude_cli_parsea_el_json_de_salida() -> None:
    salida = json.dumps({"result": '{"a": 1}', "total_cost_usd": 0.004, "is_error": False})
    r = ClaudeCLI.parsear(0, salida)
    assert r.texto == '{"a": 1}' and r.coste.usd == 0.0 and "0.0040" in r.coste.detalle


def test_claude_cli_errores_accionables() -> None:
    from reelgen.errores import ProviderError

    with pytest.raises(ProviderError, match="no devolvio JSON .codigo 1.: Not logged in"):
        ClaudeCLI.parsear(1, "", "Not logged in")
    with pytest.raises(ProviderError, match="fallo: limite"):
        ClaudeCLI.parsear(1, json.dumps({"is_error": True, "result": "limite"}))


def test_claude_cli_comando_aislado(cfg: Config) -> None:
    cmd = ClaudeCLI(cfg=cfg).comando("SISTEMA")
    assert cmd[1] == "-p" and "--tools" in cmd and cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert cmd[cmd.index("--system-prompt") + 1] == "SISTEMA" and "--bare" not in cmd
