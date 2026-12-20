"""Narrativa libre: LLM por etapa, estados de animo, carteles, subtitulos discretos y escenas
animadas con plantilla."""

import json
import logging
import subprocess
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from reelgen.config import CartelesCfg, Config, GuionCfg, MontajeCfg, Secretos, SubtitulosCfg
from reelgen.errores import ProviderError
from reelgen.http import Http
from reelgen.modelos import (
    Cartel,
    Guion,
    Palabra,
    Storyboard,
    errores_de_guion,
    errores_de_storyboard,
)
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import llm_de
from reelgen.pasos.montaje import rangos_de_escena, tiempos_de_carteles
from reelgen.pasos.subtitulos import generar_ass
from reelgen.plantillas import fotogramas, tiempos_de_lineas
from reelgen.providers import REGISTRO
from reelgen.providers.llm.claude_cli import ClaudeCLI
from reelgen.providers.llm.fake import FakeLLM, storyboard
from reelgen.providers.llm.openrouter import OpenRouterLLM

LOG = logging.getLogger("t")
REGISTRO_ORIGINAL = dict(REGISTRO)  # antes de que el conftest deje solo los falsos


@pytest.fixture(autouse=True)
def _llm_reales(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los LLM de verdad (su proceso y su HTTP se simulan en cada test)."""
    from reelgen import providers

    llm = {k: v for k, v in REGISTRO_ORIGINAL.items() if k[0] == "llm"}
    monkeypatch.setattr(providers, "REGISTRO", providers.REGISTRO | llm)


def ctx_con(tmp_path: Path, **guion: Any) -> Contexto:
    cfg = Config(guion=GuionCfg(**guion))
    return Contexto(cfg=cfg, secretos=Secretos(), carpeta=tmp_path, log=LOG)


# --- backend y modelo por etapa -------------------------------------------------------------


def test_por_defecto_todas_las_etapas_usan_el_llm_del_guion(tmp_path: Path) -> None:
    ctx = ctx_con(tmp_path)
    g, s, c = (llm_de(ctx, e) for e in ("guion", "storyboard", "critico"))
    assert g is s is c and isinstance(g, ClaudeCLI) and g.modelo == "sonnet"


def test_cada_etapa_con_su_backend_y_modelo(tmp_path: Path) -> None:
    ctx = ctx_con(
        tmp_path,
        proveedor_storyboard="claude_cli", modelo_storyboard="opus",
        proveedor_critico="openrouter", modelo_critico="anthropic/claude-opus-5.5",
    )  # fmt: skip
    sb, critico, guion = llm_de(ctx, "storyboard"), llm_de(ctx, "critico"), llm_de(ctx, "guion")
    assert isinstance(sb, ClaudeCLI) and sb.modelo == "opus"
    assert isinstance(guion, ClaudeCLI) and guion.modelo == "sonnet"
    assert isinstance(critico, OpenRouterLLM)
    assert critico.cfg.guion.modelo_openrouter == "anthropic/claude-opus-5.5"


def test_claude_cli_simulado_lanza_el_modelo_de_la_etapa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vistos: list[list[str]] = []

    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        vistos.append(cmd)
        assert kw["input"] == "USUARIO" and kw["cwd"] != str(tmp_path)
        salida = json.dumps({"result": '{"ok": 1}', "is_error": False, "total_cost_usd": 0.1})
        return subprocess.CompletedProcess(cmd, 0, salida, "")

    monkeypatch.setattr("reelgen.providers.llm.claude_cli.shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("reelgen.providers.llm.claude_cli.subprocess.run", run)
    llm = llm_de(ctx_con(tmp_path, modelo_storyboard="opus"), "storyboard")
    assert llm.completar("SIS", "USUARIO").texto == '{"ok": 1}'
    cmd = vistos[0]
    assert (
        cmd[cmd.index("--model") + 1] == "opus" and cmd[cmd.index("--output-format") + 1] == "json"
    )
    assert cmd[cmd.index("--tools") + 1] == "" and "--fallback-model" not in cmd


@pytest.mark.parametrize(
    ("codigo", "salida", "mensaje"),
    [
        (1, {"is_error": True, "result": "Claude AI usage limit reached|1766200000"}, "agotado el limite"),
        (0, {"is_error": True, "subtype": "error_rate_limit", "result": "429 rate_limit_error"}, "agotado el limite"),
        (1, {"is_error": True, "result": "model not found: opux"}, "fallo: model not found"),
    ],
)  # fmt: skip
def test_claude_cli_falla_con_error_claro_sin_cambiar_de_backend(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    codigo: int,
    salida: dict[str, Any],
    mensaje: str,
) -> None:
    llamadas: list[list[str]] = []

    def run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        llamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, codigo, json.dumps(salida), "")

    monkeypatch.setattr("reelgen.providers.llm.claude_cli.shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("reelgen.providers.llm.claude_cli.subprocess.run", run)
    monkeypatch.setattr(  # nunca se pasa a OpenRouter a escondidas
        "reelgen.providers.llm.openrouter.OpenRouterLLM.completar",
        lambda *a: pytest.fail("ha pasado a OpenRouter"),
    )
    with pytest.raises(ProviderError, match=mensaje):
        llm_de(ctx_con(tmp_path, modelo_critico="opus"), "critico").completar("s", "u")
    assert len(llamadas) == 1


def test_claude_cli_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def run(cmd: list[str], **_: Any) -> None:
        raise subprocess.TimeoutExpired(cmd, 300)

    monkeypatch.setattr("reelgen.providers.llm.claude_cli.shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("reelgen.providers.llm.claude_cli.subprocess.run", run)
    with pytest.raises(ProviderError, match="no respondio"):
        llm_de(ctx_con(tmp_path), "guion").completar("s", "u")


def test_los_modelos_por_etapa_no_cambian_huellas_antiguas(tmp_path: Path) -> None:
    from reelgen.pasos.guion import PasoGuion

    (tmp_path / "idea.txt").write_text("x")
    antes = PasoGuion().config_relevante(ctx_con(tmp_path))
    assert "modelo_critico" not in antes
    otra = PasoGuion().config_relevante(ctx_con(tmp_path, modelo_storyboard="opus"))
    assert otra == antes  # el storyboard no afecta al guion
    con = PasoGuion().config_relevante(ctx_con(tmp_path, modelo_critico="opus"))
    assert con["modelo_critico"] == "opus" and con["prompt"] == antes["prompt"]


def test_openrouter_usa_el_coste_real_si_viene() -> None:
    def m(_: httpx.Request) -> httpx.Response:
        uso = {"prompt_tokens": 1000, "completion_tokens": 10, "cost": 0.0421}
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": uso})

    http = Http(transport=httpx.MockTransport(m), reintentos=0)
    r = OpenRouterLLM(cfg=Config(), secretos=Secretos(openrouter_api_key="k"), http=http)
    assert r.completar("s", "u").coste.usd == pytest.approx(0.0421)


# --- storyboard: animo, carteles y animaciones ----------------------------------------------


def sb_con(**por_escena: dict[str, Any]) -> Storyboard:
    d = storyboard()
    for k, v in por_escena.items():
        d["escenas"][int(k[1:])] |= v
    return Storyboard.model_validate(d)


def test_reglas_de_recursos_del_storyboard() -> None:
    g = GuionCfg()
    assert errores_de_storyboard(sb_con(), g) == []
    cartel = {"texto": "6:00", "palabra": "seis"}
    e = " | ".join(
        errores_de_storyboard(
            sb_con(
                e1={"animo": " "},
                e2={"carteles": [cartel] * 3},
                e3={"animacion": {"plantilla": "contador", "desde": 5, "hasta": 5}},
                e6={"animacion": {"plantilla": "tachado", "lineas": ["solo una"]}},
                e7={"animacion": {"plantilla": "lista_escrita", "lineas": ["a", "b"]}},
            ),
            g,
            max_carteles=2,
        )
    )
    assert "escena 2 no tiene `animo`" in e and "tienes 4 carteles, el maximo por reel es 2" in e
    assert "escena 3 tiene 3 carteles" in e and "contador sin recorrido" in e
    assert "escena 7 (tachado) tiene 1 lineas" in e and "tienes 4 animaciones" in e


def test_una_escena_animada_no_lleva_personaje_escenario_ni_parallax() -> None:
    p = sb_con(e1={"animacion": {"plantilla": "contador", "hasta": 30}}).escenas[1]
    assert (p.personaje, p.escenario, p.parallax) == (False, "", False)


def test_el_guion_debe_decir_la_palabra_de_cada_cartel() -> None:
    sb = sb_con(e1={"carteles": [{"texto": "2 BRANQUIAS", "palabra": "branquias"}]})
    g = Guion.model_validate_json(FakeLLM().completar("s", "idea").texto)
    assert errores_de_guion(g, GuionCfg(), sb=sb) == []
    sb.escenas[1].carteles[0].palabra = "pulmones"
    assert any(
        "decir literalmente la palabra 'pulmones'" in x
        for x in errores_de_guion(g, GuionCfg(), sb=sb)
    )


# --- tiempos con la voz ---------------------------------------------------------------------


def pals(texto: str, paso: float = 0.5) -> list[Palabra]:
    return [Palabra(w=w, ini=i * paso, fin=i * paso + 0.4) for i, w in enumerate(texto.split())]


def test_cada_linea_empieza_cuando_la_voz_la_dice() -> None:
    p = pals("primero el lunes gimnasio luego el martes correr y el jueves nada")
    t = tiempos_de_lineas(["Lunes: gimnasio", "Martes: correr", "Jueves: ..."], p, 0.0, 6.0)
    assert t == pytest.approx([1.0 - 0.15, 3.0 - 0.15, 5.0 - 0.15])
    # una linea que no suena se reparte en su hueco, siempre en orden
    t = tiempos_de_lineas(["zzz", "Martes", "yyy"], p, 0.0, 6.0)
    assert t[0] == 0.0 and t[1] == pytest.approx(2.85) and t[2] > t[1]


def test_carteles_cuando_suena_su_palabra_y_sin_solaparse() -> None:
    p = pals("me levanto a las seis cada dia y leo treinta paginas")
    textos = ["me levanto a las seis", "cada dia y leo treinta paginas"]
    carteles = [
        [Cartel(texto="6:00", palabra="seis")],
        [Cartel(texto="30 PAGINAS", palabra="paginas")],
    ]
    r = tiempos_de_carteles(carteles, p, rangos_de_escena(textos, p), total=6.0, dur=1.6)
    assert r == [("6:00", 2.0, 3.6), ("30 PAGINAS", 5.0, 6.0)]
    juntos = [[Cartel(texto="A", palabra="las"), Cartel(texto="B", palabra="seis")], []]
    r = tiempos_de_carteles(juntos, p, rangos_de_escena(textos, p), total=6.0, dur=1.6)
    assert r[0][2] == pytest.approx(1.95)  # se va antes de que llegue el siguiente


# --- subtitulos discretos -------------------------------------------------------------------


@pytest.mark.parametrize("modo", ["reducir", "ocultar", "normal"])
def test_subtitulos_mientras_hay_cartel(modo: str) -> None:
    p = pals("uno dos tres cuatro cinco seis")
    ass = generar_ass(
        p, SubtitulosCfg(), MontajeCfg(), carteles=[("30 PAGINAS", 1.0, 2.0)],
        ccfg=CartelesCfg(subtitulos=modo),  # type: ignore[arg-type]
    )  # fmt: skip
    subs = [x for x in ass.splitlines() if x.startswith("Dialogue: 0,")]
    durante = [
        x for x in subs if x.startswith(("Dialogue: 0,0:00:01.00", "Dialogue: 0,0:00:01.50"))
    ]
    assert "30 PAGINAS" in ass and r"\p1}m " in ass  # el fondo redondeado
    assert ass.count(",Cartel,") == 2 and r"\t(0,170,\fscx112\fscy112)" in ass and r"\fad(" in ass
    if modo == "ocultar":
        assert len(subs) == 4 and not durante
    elif modo == "reducir":
        assert len(durante) == 2 and all(r"{\alpha&H50&\fscx70\fscy70}" in x for x in durante)
        assert r"\fscx70" not in subs[0]
    else:
        assert len(durante) == 2 and r"\alpha&H50&" not in ass


# --- plantillas de animacion ----------------------------------------------------------------


@pytest.mark.parametrize(
    "anim",
    [
        {"plantilla": "lista_escrita", "lineas": ["Lunes: gimnasio", "Martes: correr"]},
        {"plantilla": "tachado", "lineas": ["dieta", "gimnasio", "madrugar"]},
        {"plantilla": "contador", "desde": 0, "hasta": 30, "etiqueta": "paginas"},
    ],
)
def test_las_plantillas_se_dibujan_y_cambian_con_el_tiempo(anim: dict[str, Any]) -> None:
    cfg = MontajeCfg(ancho=270, alto=480, fps=10)
    n = len(anim.get("lineas", []))
    anim = anim | {"dur": 3.0, "tiempos": [0.2 + i for i in range(n)]}
    frames = list(fotogramas(anim, 0, 30, cfg))
    assert len(frames) == 30 and frames[0].shape == (480, 270, 3) and frames[0].dtype == np.uint8
    assert np.abs(frames[-1].astype(int) - frames[0].astype(int)).mean() > 0.5
    # un plano que empieza a mitad de escena sigue la misma animacion
    assert np.array_equal(next(fotogramas(anim, 15, 1, cfg)), frames[15])


def test_el_storyboard_no_pide_mas_escenas_de_las_que_caben_en_las_palabras() -> None:
    g = GuionCfg(escenas_min=9, escenas_max=12)
    assert g.limites_palabras(1.77) == (44, 53) and g.escenas_max_para(1.77) == 9
    assert g.escenas_max_para(2.9) == 12  # con mas palabras manda la config
    d = storyboard()
    d["escenas"] = d["escenas"] + d["escenas"][:1]  # 11 escenas
    e = errores_de_storyboard(Storyboard.model_validate(d), g, wps=1.77)
    assert any("entre 9 y 9" in x and "53 palabras" in x for x in e)


def test_escena_animada_sin_que_se_ve_y_las_demas_con_el() -> None:
    animada = {"animacion": {"plantilla": "contador", "hasta": 30}, "que_se_ve": ""}
    assert errores_de_storyboard(sb_con(e1=animada), GuionCfg()) == []
    e = errores_de_storyboard(sb_con(e1={"que_se_ve": " "}), GuionCfg())
    assert any("escena 2 no tiene `que_se_ve`" in x for x in e)


def test_plano_sin_personaje_en_un_lugar_repetido_no_lo_hereda() -> None:
    from reelgen.pasos.imagenes import prompt_escena

    sb = sb_con()  # escena 9 (mar abierto, se repite) con personaje; la 4 abre el lugar sin el
    sb.escenas[8].personaje = False
    assert "no people or characters" in prompt_escena("x", sb, 9, False, True)
    sb.escenas[8].personaje = True
    assert "no people or characters" not in prompt_escena("x", sb, 9, True, True)


def test_la_premisa_elegida_lleva_su_registro() -> None:
    from reelgen.pasos.guion import elegir_premisa
    from reelgen.providers.base import Completado

    class Premisas:
        nombre = "p"

        def completar(self, sistema: str, usuario: str) -> Completado:
            assert "como mucho dos premisas con el mismo registro" in sistema
            ps = [
                {"premisa": "a", "registro": "documental"},
                {"premisa": "b", "registro": "diario"},
            ]
            return Completado(texto=json.dumps({"premisas": ps, "elegida": 2}))

    d, _ = elegir_premisa(Premisas(), "reglas", "idea", 2)  # type: ignore[arg-type]
    assert d["premisa"] == "b (registro: diario)"
