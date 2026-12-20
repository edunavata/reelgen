import json
import logging
from pathlib import Path

import pytest

from reelgen.config import Config, GuionCfg, Secretos
from reelgen.costes import Coste
from reelgen.errores import ValidationError
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import PasoGuion, escribir_guion, parsear, pedir_guion, pulir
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
    assert len(g.escenas) == 10 and len(llm.usuarios) == 2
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
        # un solo intento: estos tests son del paso, no de las etapas (premisas, mejor de N...)
        cfg=Config(guion=GuionCfg(**({"premisas": 0, "candidatos": 1, "pulido": False} | guion))),  # type: ignore[arg-type]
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


# --- etapas: premisas, mejor de N, critico y pulido ---------------------------------------------


class Etapas:
    """LLM que responde segun la etapa (`tarea` del JSON de entrada); los guiones, en orden."""

    nombre = "etapas"

    def __init__(self, guiones: list[str], **por_tarea: str) -> None:
        self.guiones, self.por_tarea = list(guiones), por_tarea
        self.pedidos: list[str] = []
        self.lock = __import__("threading").Lock()

    def completar(self, sistema: str, usuario: str) -> Completado:
        with self.lock:
            self.pedidos.append(usuario)
            if usuario.startswith("{"):
                tarea = json.loads(usuario)["tarea"]
                if tarea in self.por_tarea:
                    return Completado(texto=self.por_tarea[tarea])
                return FakeLLM().completar(sistema, usuario)
            return Completado(texto=self.guiones.pop(0) if self.guiones else valido())


def con_titulo(t: str) -> str:
    g = json.loads(valido())
    g["titulo"] = t
    return json.dumps(g)


def test_premisas_mejor_de_n_y_pulido_con_el_llm_falso(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("los pulpos")
    ctx = Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=LOG)
    llm = Etapas([con_titulo("uno"), con_titulo("dos"), con_titulo("tres")])
    ctx._proveedores[("llm", "claude")] = llm
    PasoGuion().run(ctx)
    tareas = [json.loads(u)["tarea"] if u.startswith("{") else "guion" for u in llm.pedidos]
    assert tareas == ["premisas", "guion", "guion", "guion", "critica", "pulido"]
    assert all("Premisa: angulo 1 de la idea" in u for u in llm.pedidos if not u.startswith("{"))
    premisas = json.loads((tmp_path / "premisas.json").read_text())
    assert len(premisas["premisas"]) == 8 and premisas["motivo"]
    cand = json.loads((tmp_path / "candidatos.json").read_text())
    assert cand["elegido"] == 3 and len(cand["candidatos"]) == 3  # el falso prefiere el ultimo
    assert [c["puntuacion"]["total"] for c in cand["candidatos"]] == [42, 49, 56]  # 7 criterios
    elegido = cand["candidatos"][2]["guion"]["titulo"]
    assert json.loads((tmp_path / "guion.json").read_text())["titulo"] == elegido


def test_si_fallan_las_etapas_sigue_sin_ellas(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "idea.txt").write_text("idea")
    ctx = Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=LOG)
    roto = Etapas([con_titulo("a"), con_titulo("b"), con_titulo("c")],
                  premisas="no se", critica="{}", pulido=corto())  # fmt: skip
    ctx._proveedores[("llm", "claude")] = roto
    with caplog.at_level(logging.WARNING):
        PasoGuion().run(ctx)
    g = json.loads((tmp_path / "guion.json").read_text())
    assert g["titulo"] == "a" and len(g["escenas"]) == 10  # el primero y sin pulir
    assert not (tmp_path / "premisas.json").exists()
    log = caplog.text
    assert "sin premisas" in log and "el critico fallo" in log and "el pulido no vale" in log


def test_sin_candidatos_validos_un_solo_intento(tmp_path: Path) -> None:
    class SoloSinPremisa(Etapas):  # los candidatos (con premisa) nunca cumplen las reglas
        def completar(self, sistema: str, usuario: str) -> Completado:
            if "Premisa:" in usuario:
                with self.lock:
                    self.pedidos.append(usuario)
                return Completado(texto=corto())
            return super().completar(sistema, usuario)

    llm = SoloSinPremisa([])
    g, _ = escribir_guion(llm, "s", "mi idea", GuionCfg(), LOG, None)  # type: ignore[arg-type]
    assert len(g.escenas) == 10 and llm.pedidos[-1] == "mi idea"  # respaldo: lo de siempre
    assert sum("Premisa:" in u for u in llm.pedidos) == 9  # 3 candidatos x 3 intentos


def test_el_pulido_no_cambia_imagenes_ni_estructura() -> None:
    g = parsear(valido())
    pulido = json.loads(valido())
    pulido["escenas"][0]["prompt"] = "otra imagen"
    pulido["estilo"] = "otro estilo"
    pulido["escenas"][-1]["texto"] = "Asi que si: tres corazones."
    pulido["escenas"][-1]["enfasis"] = ["corazones"]
    nuevo, _ = pulir(Etapas([], pulido=json.dumps(pulido)), "r", g, GuionCfg(), None)  # type: ignore[arg-type]
    assert nuevo.escenas[-1].texto == "Asi que si: tres corazones."
    assert nuevo.escenas[0].prompt == g.escenas[0].prompt and nuevo.estilo == g.estilo
    menos = json.loads(valido())
    menos["escenas"] = menos["escenas"][:-1]
    with pytest.raises(ValidationError, match="numero de escenas"):
        pulir(Etapas([], pulido=json.dumps(menos)), "r", g, GuionCfg(), None)  # type: ignore[arg-type]


def test_una_sola_etapa_es_lo_de_siempre() -> None:
    llm = Etapas([valido()])
    escribir_guion(llm, "s", "idea", GuionCfg(premisas=0, candidatos=1, pulido=False), LOG, None)  # type: ignore[arg-type]
    assert llm.pedidos == ["idea"]


def test_prompt_con_etiquetas_de_emocion_solo_con_eleven_v3(tmp_path: Path) -> None:
    from reelgen.config import VozCfg
    from reelgen.pasos.guion import render_prompt

    for formato in ("curiosidad.md", "humor.md", "top5.md"):

        def con(modelo: str, formato: str = formato) -> str:
            cfg = Config(guion=GuionCfg(prompt=formato), voz=VozCfg(modelo=modelo))  # type: ignore[arg-type]
            return render_prompt(Contexto(cfg=cfg, secretos=Secretos(), carpeta=tmp_path, log=LOG))

        v3, v2 = con("eleven_v3"), con("eleven_multilingual_v2")
        assert '"emocion"' in v3 and '"emocion"' not in v2, formato
        assert "Escribe para el oido" in v2 and "puntos suspensivos" in v2, formato
