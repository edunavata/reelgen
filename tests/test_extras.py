"""Guion (titular, enfasis, re-enganche), ritmo medido, subtitulos con enfasis, lista y limites de coste."""

import json
import logging
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reelgen import acciones, pipeline, ritmo
from reelgen.cli import app
from reelgen.config import Config, GuionCfg, Secretos, VozCfg, cargar
from reelgen.costes import Coste
from reelgen.errores import ConfigError
from reelgen.modelos import Escena, Guion, Palabra, errores_de_guion, rango_reenganche
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import PasoGuion, render_prompt, wps_de
from reelgen.pasos.subtitulos import ass_color, generar_ass, marcar_enfasis
from reelgen.pasos.voz import PasoVoz
from reelgen.providers.base import Sintesis
from reelgen.providers.llm.fake import FakeLLM
from reelgen.providers.tts.fake import FakeTTS

runner = CliRunner()


def guion() -> Guion:
    return Guion.model_validate(json.loads(FakeLLM().completar("", "i").texto))


# --- B: esquema y validacion ---------------------------------------------------------------


def test_guion_fake_valido_con_las_reglas_nuevas(cfg: Config) -> None:
    g = guion()
    assert errores_de_guion(g, cfg.guion) == [] and g.titular and g.reenganche == 6


def test_titular_2_a_5_palabras(cfg: Config) -> None:
    g = guion()
    for t, ok in (
        ("", False),
        ("UNA", False),
        ("DOS PALABRAS", True),
        ("a b c d e", True),
        ("a b c d e f", False),
    ):
        g.titular = t
        assert (not any("titular" in e for e in errores_de_guion(g, cfg.guion))) is ok, t


def test_enfasis_1_o_2_palabras_literales_en_el_texto(cfg: Config) -> None:
    g = guion()
    g.escenas[1].enfasis = []
    g.escenas[2].enfasis = ["a", "b", "c"]
    g.escenas[3].enfasis = ["rojo"]  # no esta en "Y esa sangre no es roja, es azul."
    g.escenas[4].enfasis = ["cobre,", "no hierro"]  # con puntuacion vale; dos palabras no
    errores = " | ".join(errores_de_guion(g, cfg.guion))
    assert "escena 2 tiene 0 palabras de enfasis" in errores and "escena 3 tiene 3" in errores
    assert "'rojo' de la escena 4" in errores and "'no hierro' de la escena 5" in errores
    assert "'cobre,'" not in errores
    g.escenas[3].enfasis = ["ROJA"]  # mayusculas y puntuacion no cuentan
    assert "de la escena 4" not in " ".join(errores_de_guion(g, cfg.guion))


def test_reenganche_hacia_la_mitad(cfg: Config) -> None:
    g = guion()  # 10 escenas
    assert rango_reenganche(10) == (4, 8)
    for idx, ok in (
        (0, False),
        (1, False),
        (3, False),
        (4, True),
        (6, True),
        (8, True),
        (9, False),
    ):
        g.reenganche = idx
        assert (not any("reenganche" in e for e in errores_de_guion(g, cfg.guion))) is ok, idx


def test_limites_de_palabras_salen_de_duracion_y_ritmo() -> None:
    c = GuionCfg()  # 25-30 s
    assert c.limites_palabras() == (72, 87)  # a 2,9 pal/s
    assert c.limites_palabras(2.5) == (62, 75)
    assert GuionCfg(palabras_min=50, palabras_max=60).limites_palabras(2.5) == (
        50,
        60,
    )  # config manda


def test_validacion_usa_el_ritmo_medido(cfg: Config) -> None:
    g = guion()  # 82 palabras
    assert errores_de_guion(g, cfg.guion, wps=2.9) == []
    assert any("entre 62 y 75" in e for e in errores_de_guion(g, cfg.guion, wps=2.5))


# --- B: ritmo medido ----------------------------------------------------------------------


def test_ritmo_media_movil_y_persistencia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ritmo, "ruta", lambda: tmp_path / "e.json")
    assert ritmo.consultar("elevenlabs:v1") is None
    ritmo.registrar("elevenlabs:v1", 2.0)
    ritmo.registrar("elevenlabs:v1", 3.0)
    assert ritmo.consultar("elevenlabs:v1") == 2.5
    assert ritmo.consultar("elevenlabs:otra") is None
    ritmo.registrar("manual:video", 3.3)
    assert json.loads((tmp_path / "e.json").read_text())["ritmo"]["manual:video"] == {
        "wps": 3.3,
        "n": 1,
    }
    ritmo.registrar("x", 0)  # medidas absurdas se ignoran
    assert ritmo.consultar("x") is None
    (tmp_path / "e.json").write_text("{corrupto")
    assert ritmo.consultar("elevenlabs:v1") is None  # un estado roto no rompe nada


class TTSLento(FakeTTS):
    nombre = "stub"

    def sintetizar(self, texto: str, destino: Path) -> Sintesis:
        super().sintetizar(texto + " ", destino)  # 2,9 pal/s
        return Sintesis(coste=Coste())


def ctx_voz_real(tmp_path: Path, **voz: object) -> Contexto:
    (tmp_path / "idea.txt").write_text("idea")
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    c = Contexto(
        cfg=Config(voz=VozCfg(proveedor="stub", voice_id="vozA", **voz)),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t"),
    )
    c._proveedores[("tts", "stub")] = TTSLento()
    return c


def test_la_voz_mide_su_ritmo_y_el_guion_lo_usa(tmp_path: Path) -> None:
    ctx = ctx_voz_real(tmp_path)
    assert wps_de(ctx) == 2.9  # sin medir: el de la config
    PasoVoz().run(ctx)
    medido = ritmo.consultar("stub:vozA")
    assert medido is not None and medido == pytest.approx(82 / (82 / 2.9), rel=0.05)

    ritmo.registrar("stub:vozA", 2.0)  # esta voz es mas lenta: caben menos palabras
    assert wps_de(ctx) == pytest.approx((medido + 2.0) / 2, rel=0.01)
    prompt = render_prompt(ctx)
    lo, hi = GuionCfg().limites_palabras(wps_de(ctx))
    assert f"Entre {lo} y {hi} palabras" in prompt and "palabras/s" in prompt
    (tmp_path / "otro").mkdir()
    ctx2 = ctx_voz_real(tmp_path / "otro")  # otra voz distinta no hereda el ritmo
    ctx2.cfg = Config(voz=VozCfg(proveedor="stub", voice_id="vozB"))
    assert wps_de(ctx2) == 2.9


def test_el_ritmo_medido_no_invalida_guiones_hechos(tmp_path: Path) -> None:
    ctx = ctx_voz_real(tmp_path)
    antes = pipeline.huella(PasoGuion(), ctx)
    ritmo.registrar("stub:vozA", 2.2)
    assert pipeline.huella(PasoGuion(), ctx) == antes  # solo afecta a los guiones nuevos


def test_voz_manual_usa_su_ritmo_por_video(tmp_path: Path) -> None:
    ctx = ctx_voz_real(tmp_path)
    ctx.meta.origen["voz"] = "manual"
    ritmo.registrar(ritmo.clave_manual(tmp_path), 3.4)
    assert wps_de(ctx) == 3.4


def test_fake_no_ensucia_el_estado(tmp_path: Path) -> None:
    ctx = ctx_voz_real(tmp_path)
    ctx.cfg = Config(voz=VozCfg(proveedor="fake"))
    ctx._proveedores[("tts", "fake")] = FakeTTS()
    PasoVoz().run(ctx)
    assert not ritmo.ruta().exists()


# --- presets ----------------------------------------------------------------------------------


def test_preset_top5_tiene_su_prompt_de_cuenta_atras(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("idea")
    res = cargar(cli={"formato": "top5"})
    assert res.cfg.formato == "top5" and res.cfg.guion.prompt == "top5.md"
    ctx = Contexto(cfg=res.cfg, secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))
    p = render_prompt(ctx)
    assert "cuenta atras" in p and "Numero cinco" in p and "Numero uno" in p
    assert "mas sorprendente" in p and "titular" in p and "enfasis" in p and "reenganche" in p
    assert "{{" not in p and "{%" not in p
    cur = render_prompt(
        Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))
    )
    assert "re-enganche" in cur.lower() and "25 a 30 segundos" in cur


# --- D: subtitulos con enfasis, titular y barra ---------------------------------------------


def test_marcar_enfasis_por_escena() -> None:
    escenas = [
        Escena(texto="el pulpo nada rapido", prompt="x", enfasis=["pulpo"]),
        Escena(texto="el pulpo duerme tranquilo", prompt="x", enfasis=["duerme"]),
    ]
    p = [
        Palabra(w=w, ini=i * 0.5, fin=i * 0.5 + 0.4)
        for i, w in enumerate("el pulpo nada rapido el pulpo duerme tranquilo".split())
    ]
    marcadas = [x.w for x in marcar_enfasis(p, escenas) if x.enfasis]
    assert marcadas == ["pulpo", "duerme"]
    assert [i for i, x in enumerate(marcar_enfasis(p, escenas)) if x.enfasis] == [
        1,
        6,
    ]  # el "pulpo" de la 1a escena, no el de la 2a
    assert marcar_enfasis([], escenas) == []


def test_ass_enfasis_color_y_tamano() -> None:
    cfg, mon = Config().subtitulos, Config().montaje
    p = [
        Palabra(w="uno", ini=0, fin=0.4),
        Palabra(w="dos", ini=0.4, fin=0.8, enfasis=True),
        Palabra(w="tres", ini=0.8, fin=1.2),
    ]
    d = [x for x in generar_ass(p, cfg, mon).splitlines() if x.startswith("Dialogue")]
    naranja = ass_color("FF8C00")
    assert naranja == "&H008CFF&"
    assert (
        rf"{{\c{naranja}\fscx100\fscy100}}DOS" in d[0]
    )  # enfasis sin sonar: naranja, tamano normal
    assert rf"{{\c{naranja}\fscx125\fscy125}}DOS" in d[1]  # sonando: +25 %
    assert (
        r"{\c&H00FFFF&\fscx112\fscy112}UNO" in d[0] and r"\c&H00FFFF&" in d[2]
    )  # activa normal: amarilla
    cfg2 = cfg.model_copy(update={"color_enfasis": "00FF00", "escala_enfasis": 1.5})
    assert r"\c&H00FF00&\fscx150" in generar_ass(p, cfg2, mon)


def test_ass_titular_y_barra_de_progreso() -> None:
    cfg, mon = Config().subtitulos, Config().montaje
    p = [Palabra(w="a", ini=0, fin=1)]
    ass = generar_ass(p, cfg, mon, titular="Tres corazones", total=30.5)
    titular = next(x for x in ass.splitlines() if ",Titular,,0" in x)
    assert titular.startswith("Dialogue: 1,0:00:00.00,0:00:01.50,Titular")  # ~1,5 s
    assert (
        "TRES CORAZONES" in titular and r"\fscx40\fscy40\t(0,220,\fscx100\fscy100)" in titular
    )  # aparece con escala
    barra = next(x for x in ass.splitlines() if r"\p1" in x)
    assert (
        "0:00:30.50" in barra
        and r"\t(0,30500," in barra
        and rf"\clip(0,{mon.alto - 12},{mon.ancho},{mon.alto})" in barra
    )
    sin = generar_ass(
        p,
        cfg,
        mon.model_copy(update={"titular": False, "barra_progreso": False}),
        titular="X",
        total=30,
    )
    assert "Titular,,0" not in sin and r"\p1" not in sin


# --- A: limites de coste sin terminal, coste acumulado y lista ----------------------------------


def ctx_caro(tmp_path: Path) -> Contexto:
    (tmp_path / "idea.txt").write_text("idea")
    return Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))


def test_sin_tty_aborta_si_el_coste_supera_el_maximo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acciones, "es_tty", lambda: False)
    ctx = ctx_caro(tmp_path)  # ~0,48 USD estimados con proveedores reales
    ctx.cfg = ctx.cfg.model_copy(
        update={"cli": ctx.cfg.cli.model_copy(update={"max_coste_sin_tty_usd": 0.30})}
    )
    with pytest.raises(ConfigError, match=r"supera cli.max_coste_sin_tty_usd \(0.30\).*usa --si"):
        acciones.reensamblar(ctx)
    # por defecto el limite es 1,0 USD: 0,48 pasa el limite (y se ejecutaria, aqui lo cortamos antes)
    assert Config().cli.max_coste_sin_tty_usd == 1.0


def test_si_salta_el_limite_sin_tty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acciones, "es_tty", lambda: False)
    ejecutado: list[bool] = []
    monkeypatch.setattr(pipeline, "ejecutar", lambda ctx, hasta=None: ejecutado.append(True) or {})
    ctx = ctx_caro(tmp_path)
    ctx.cfg = ctx.cfg.model_copy(
        update={"cli": ctx.cfg.cli.model_copy(update={"max_coste_sin_tty_usd": 0.30})}
    )
    assert acciones.reensamblar(ctx, si=True) == "hecho" and ejecutado == [True]


def test_coste_se_acumula_entre_ejecuciones(tmp_path: Path) -> None:
    ctx = ctx_caro(tmp_path)
    ctx.costes.anadir("voz", Coste(usd=0.08))
    ctx.guardar_meta()
    ctx2 = pipeline.contexto(tmp_path, ctx.cfg, Secretos(), False, False)
    assert ctx2.coste_previo == 0.08
    ctx2.costes.anadir("imagenes", Coste(usd=0.39))
    ctx2.guardar_meta()
    assert json.loads((tmp_path / "meta.json").read_text())["coste_total_usd"] == 0.47


def test_lista_de_videos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    raiz = Path(__file__).resolve().parents[1]
    for d in ("formatos", "prompts"):
        shutil.copytree(raiz / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    assert "No hay videos todavia" in runner.invoke(app, ["lista"]).output
    r = runner.invoke(app, ["una idea", "--dry-run", "--hasta", "guion"])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["lista"])
    assert r.exit_code == 0, r.output
    salida = " ".join(r.output.split())
    for columna in ("fecha", "titulo", "duracion", "estado", "coste"):
        assert columna in salida
    assert "una idea" in salida and "pendiente" in salida and "~0.000 USD" in salida


def test_preset_humor_registro_libre_absurdo_sin_aviso(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("idea")
    res = cargar(cli={"formato": "humor"})
    assert res.cfg.guion.prompt == "humor.md" and res.cfg.guion.si_aviso == "continuar"
    ctx = Contexto(cfg=res.cfg, secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))
    p = render_prompt(ctx)
    assert "absurdo" in p and "bucle" in p and "Datos inventados" in p
    assert "No hay uno por defecto" in p and "telenovela" in p  # el registro lo elige la idea
    assert '"aviso"' not in p.split("Reglas:")[0]  # el esquema no tiene aviso
    assert "{{" not in p and "{%" not in p and "25 a 30 segundos" in p
