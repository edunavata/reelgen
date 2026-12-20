"""Paso edicion: validacion de presupuestos, reglas sobrias, LLM con reintentos y respaldo, pieza."""

import json
import logging
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reelgen import pipeline
from reelgen.cli import app
from reelgen.config import Config, EdicionCfg, Secretos
from reelgen.costes import Coste
from reelgen.errores import ConfigError
from reelgen.modelos import Edicion, Evento, Guion, Palabra
from reelgen.pasos.base import Contexto
from reelgen.pasos.edicion import (
    PasoEdicion,
    edicion_sobria,
    entrada_llm,
    errores_de_edicion,
    render_prompt,
)
from reelgen.pasos.subtitulos import marcar_enfasis
from reelgen.piezas import guardar_manual
from reelgen.providers.base import Completado
from reelgen.providers.llm.fake import FakeLLM

C = EdicionCfg()
runner = CliRunner()


@pytest.fixture(autouse=True)
def _sin_catalogo_de_musica(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un catalogo.toml real en assets/ no debe cambiar estos tests (tests/test_musica.py lo cubre)."""
    monkeypatch.setattr("reelgen.pasos.edicion.catalogo_musica", lambda: {})


def guion() -> Guion:
    return Guion.model_validate(json.loads(FakeLLM().completar("", "i").texto))


def palabras(g: Guion, paso: float = 0.36) -> list[Palabra]:
    p = [Palabra(w=w, ini=i * paso, fin=(i + 1) * paso) for i, w in enumerate(g.texto.split())]
    return marcar_enfasis(p, g.escenas)


G, P = guion(), palabras(guion())
# palabra_inicio de cada escena (reenganche = escena 6)
INI = [0, 7, 14, 22, 30, 39, 48, 57, 66, 74]


def ed(eventos: list[dict[str, object]], n: int = 10) -> Edicion:
    return Edicion.model_validate(
        {
            "escenas": [{"escena": i, "movimiento": "zoom_in"} for i in range(1, n + 1)],
            "eventos": [{"motivo": "revelacion clave", **e} for e in eventos],
        }
    )


def errores(eventos: list[dict[str, object]], c: EdicionCfg = C, n: int = 10) -> str:
    return " | ".join(errores_de_edicion(ed(eventos, n), G, P, c))


def test_esquema_exige_motivo_y_tipos_validos() -> None:
    with pytest.raises(ValueError):
        Evento(tipo="pop", palabra=3, motivo="")
    with pytest.raises(ValueError):
        Evento(tipo="explosion", palabra=3, motivo="porque si")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Edicion.model_validate({"escenas": [{"escena": 1, "movimiento": "giro"}]})


def test_edicion_valida_y_escenas_completas() -> None:
    assert errores([{"tipo": "golpe_zoom", "palabra": 30}]) == ""
    assert "una entrada por escena" in errores([], n=9)


@pytest.mark.parametrize(
    ("eventos", "esperado"),
    [
        (
            [{"tipo": "golpe_zoom", "palabra": p} for p in (10, 30, 50, 70)],
            "4 eventos golpe_zoom y el maximo es 3",
        ),
        (
            [{"tipo": "pop", "palabra": p} for p in (10, 30, 50, 70)],
            "4 eventos pop y el maximo es 3",
        ),
        (
            [{"tipo": "whoosh", "palabra": INI[i]} for i in (1, 2, 3, 4, 6)],
            "5 eventos whoosh y el maximo es 4",
        ),
        (
            [{"tipo": "transicion", "palabra": INI[5]}, {"tipo": "transicion", "palabra": INI[7]}],
            "2 eventos transicion y el maximo es 1",
        ),
    ],
)
def test_presupuestos_duros(eventos: list[dict[str, object]], esperado: str) -> None:
    assert esperado in errores(eventos)


def test_whoosh_solo_en_cambio_de_escena() -> None:
    assert "solo en un cambio de escena" in errores([{"tipo": "whoosh", "palabra": 20}])
    assert errores([{"tipo": "whoosh", "palabra": INI[2]}]) == ""
    assert "solo en un cambio de escena" in errores(
        [{"tipo": "whoosh", "palabra": 0}]
    )  # la 1a no es un corte


def test_transicion_en_el_reenganche() -> None:
    assert errores([{"tipo": "transicion", "palabra": INI[5]}]) == ""
    assert "re-enganche (6), palabra 39" in errores([{"tipo": "transicion", "palabra": INI[2]}])


def test_nada_en_los_primeros_0_5_s() -> None:
    assert "nada en los primeros 0.5 s" in errores([{"tipo": "pop", "palabra": 1}])  # t = 0,36 s
    assert errores([{"tipo": "pop", "palabra": 2}]) == ""  # t = 0,72 s


def test_separacion_minima_entre_eventos() -> None:
    e = errores([{"tipo": "pop", "palabra": 20}, {"tipo": "golpe_zoom", "palabra": 26}])
    assert "menos de 3.0 s de separacion" in e  # 6 palabras = 2,2 s
    assert (
        errores([{"tipo": "pop", "palabra": 20}, {"tipo": "golpe_zoom", "palabra": 30}]) == ""
    )  # 3,6 s


def test_un_solo_climax_con_golpe_y_pop_juntos() -> None:
    clim = [{"tipo": "golpe_zoom", "palabra": 40}, {"tipo": "pop", "palabra": 40}]
    assert errores(clim) == ""
    dos = clim + [{"tipo": "golpe_zoom", "palabra": 70}, {"tipo": "pop", "palabra": 70}]
    assert "como mucho un momento con golpe_zoom y pop juntos" in errores(dos)
    assert "solo se permite golpe_zoom + pop una vez" in errores(
        [{"tipo": "whoosh", "palabra": INI[3]}, {"tipo": "golpe_zoom", "palabra": INI[3]}]
    )


def test_palabra_inexistente() -> None:
    assert f"no existe (hay {len(P)}" in errores([{"tipo": "pop", "palabra": 999}])


# --- reglas sobrias ---------------------------------------------------------------------------------


def contar(e: Edicion) -> dict[str, int]:
    return {
        t: sum(1 for v in e.eventos if v.tipo == t)
        for t in ("golpe_zoom", "pop", "whoosh", "transicion")
    }


def test_sobrio_cumple_siempre_los_presupuestos() -> None:
    for seed in range(20):
        e = edicion_sobria(G, P, C, seed)
        assert errores_de_edicion(e, G, P, C) == [], seed
        c = contar(e)
        assert c["golpe_zoom"] <= 3 and c["pop"] <= 3 and c["whoosh"] <= 4 and c["transicion"] == 1
        assert all(v.motivo.startswith("regla sobria") for v in e.eventos)


def test_sobrio_camara_sin_repetir_y_determinista() -> None:
    a, b = edicion_sobria(G, P, C, 5), edicion_sobria(G, P, C, 5)
    assert a == b and a != edicion_sobria(G, P, C, 6)
    movs = [x.movimiento for x in a.escenas]
    assert "fijo" not in movs and all(x != y for x, y in zip(movs, movs[1:], strict=False))
    assert [x.intensidad for x in a.escenas].count("media") == 1  # solo el re-enganche


def test_sobrio_tiene_tramos_tranquilos() -> None:
    e = edicion_sobria(G, P, C, 1)
    assert len(e.eventos) <= 11
    tiempos = sorted(P[v.palabra].ini for v in e.eventos)
    assert all(b - a >= C.separacion_min_s for a, b in zip(tiempos, tiempos[1:], strict=False))


# --- prompt ---------------------------------------------------------------------------------------------


def test_prompt_con_presupuestos_de_la_config() -> None:
    p = render_prompt(EdicionCfg(golpe_zoom_max=2, whoosh_max=5, separacion_min_s=4.0))
    assert "2 golpe_zoom" in p and "5 whoosh" in p and "minima de 4.0 s" in p
    assert "MENOS ES MAS" in p and "Ante la duda, no pongas efecto" in p and "{{" not in p


def test_entrada_para_el_llm_lleva_indices_y_tiempos() -> None:
    d = json.loads(entrada_llm(G, P, C))
    assert d["tarea"] == "edicion" and d["reenganche"] == 6
    assert [e["palabra_inicio"] for e in d["escenas"]] == INI
    assert d["palabras"][3] == [3, P[3].w, round(P[3].ini, 2), P[3].enfasis]
    assert d["presupuestos"]["whoosh"] == 4


# --- el paso ----------------------------------------------------------------------------------------------


class LLMGuionado:
    """Devuelve respuestas fijas y guarda lo que recibe."""

    nombre = "stub"

    def __init__(self, *respuestas: str) -> None:
        self.respuestas, self.vistos = list(respuestas), []  # type: ignore[var-annotated]

    def completar(self, sistema: str, usuario: str) -> Completado:
        self.vistos.append(usuario)
        return Completado(texto=self.respuestas.pop(0), coste=Coste(usd=0.01))


def ctx_edicion(tmp_path: Path, llm: object | None = None, **cfg: object) -> Contexto:
    (tmp_path / "idea.txt").write_text("una idea")
    (tmp_path / "guion.json").write_text(G.model_dump_json())
    (tmp_path / "palabras.json").write_text(json.dumps([p.model_dump() for p in P]))
    c = Contexto(
        cfg=Config(edicion=EdicionCfg(proveedor="stub", **cfg)),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t_edicion"),
    )
    if llm:
        c._proveedores[("llm", "stub/sonnet/anthropic/claude-sonnet-4.5")] = llm
    return c


def leer(tmp_path: Path) -> Edicion:
    return Edicion.model_validate_json((tmp_path / "edicion.json").read_text())


BUENA = json.dumps(
    {
        "escenas": [
            {"escena": i, "movimiento": "pan_der", "intensidad": "suave"} for i in range(1, 11)
        ],
        "eventos": [
            {"tipo": "golpe_zoom", "palabra": 40, "motivo": "revelacion: el giro del reel"}
        ],
    }
)
MALA = json.dumps(
    {
        "escenas": [{"escena": 1, "movimiento": "zoom_in"}],
        "eventos": [{"tipo": "whoosh", "palabra": 20, "motivo": "porque si"}],
    }
)


def test_llm_valido_a_la_primera(tmp_path: Path) -> None:
    llm = LLMGuionado(f"```json\n{BUENA}\n```")
    ctx = ctx_edicion(tmp_path, llm)
    coste = PasoEdicion().run(ctx)
    e = leer(tmp_path)
    assert [v.tipo for v in e.eventos] == ["golpe_zoom"] and e.eventos[0].motivo.startswith(
        "revelacion"
    )
    assert len(llm.vistos) == 1 and coste.usd == 0.01


def test_reintenta_pasando_los_errores_concretos(tmp_path: Path) -> None:
    llm = LLMGuionado(MALA, BUENA)
    PasoEdicion().run(ctx_edicion(tmp_path, llm))
    assert len(llm.vistos) == 2
    assert (
        "una entrada por escena" in llm.vistos[1] and "solo en un cambio de escena" in llm.vistos[1]
    )
    assert [v.tipo for v in leer(tmp_path).eventos] == ["golpe_zoom"]


def test_si_sigue_fallando_usa_reglas_sobrias_con_aviso(tmp_path: Path) -> None:
    llm = LLMGuionado(MALA, "esto no es json", MALA)  # 1 + 2 reintentos
    ctx = ctx_edicion(tmp_path, llm)
    avisos: list[str] = []

    class Captura(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                avisos.append(record.getMessage())

    ctx.log.addHandler(Captura())
    coste = PasoEdicion().run(ctx)  # no lanza: no bloquea el video
    assert len(llm.vistos) == 3 and coste.usd == pytest.approx(0.03)
    e = leer(tmp_path)
    assert errores_de_edicion(e, G, P, ctx.cfg.edicion) == [] and e.eventos
    assert all(v.motivo.startswith("regla sobria") for v in e.eventos)
    assert (
        any("uso las reglas sobrias" in a for a in avisos) and len(avisos) == 4
    )  # 2 invalidas + el aviso


def test_modo_sobrio_no_llama_al_llm(tmp_path: Path) -> None:
    llm = LLMGuionado()  # cualquier llamada fallaria
    ctx = ctx_edicion(tmp_path, llm, modo="sobrio")
    assert PasoEdicion().run(ctx).usd == 0
    assert llm.vistos == [] and leer(tmp_path).eventos


vistos: list[str] = []


class Espia(FakeLLM):
    def __init__(self, *, cfg: Config, **_: object) -> None:
        vistos.append(cfg.guion.modelo)


def test_modelo_propio_independiente_de_guion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reelgen import providers

    vistos.clear()
    monkeypatch.setitem(providers.REGISTRO, ("llm", "espia"), f"{__name__}:Espia")
    ctx = ctx_edicion(tmp_path)
    ctx.cfg = Config(edicion=EdicionCfg(proveedor="espia", modelo="haiku"))
    PasoEdicion().run(ctx)
    assert vistos == ["haiku"]  # el editor usa su modelo, no el de [guion]
    assert ctx.cfg.guion.modelo == "sonnet" and EdicionCfg().modelo == "sonnet"


def test_fake_produce_edicion_valida(tmp_path: Path) -> None:
    ctx = ctx_edicion(tmp_path, FakeLLM())
    PasoEdicion().run(ctx)
    e = leer(tmp_path)
    assert errores_de_edicion(e, G, P, ctx.cfg.edicion) == []
    assert {v.tipo for v in e.eventos} == {"transicion", "whoosh", "golpe_zoom"}


def test_huella_depende_de_guion_palabras_config_y_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = ctx_edicion(tmp_path)
    base = pipeline.huella(PasoEdicion(), ctx)
    # prompt de una imagen: no afecta; el texto, si
    g = json.loads(G.model_dump_json())
    g["escenas"][4]["prompt"] += " de noche"
    (tmp_path / "guion.json").write_text(json.dumps(g))
    assert pipeline.huella(PasoEdicion(), ctx) == base
    g["escenas"][4]["texto"] += " mucho"
    (tmp_path / "guion.json").write_text(json.dumps(g))
    assert pipeline.huella(PasoEdicion(), ctx) != base
    (tmp_path / "guion.json").write_text(G.model_dump_json())
    assert pipeline.huella(PasoEdicion(), ctx) == base
    # palabras
    (tmp_path / "palabras.json").write_text(json.dumps([p.model_dump() for p in P[:-1]]))
    assert pipeline.huella(PasoEdicion(), ctx) != base
    (tmp_path / "palabras.json").write_text(json.dumps([p.model_dump() for p in P]))
    # config de edicion
    ctx.cfg = Config(edicion=EdicionCfg(proveedor="stub", pop_max=2))
    assert pipeline.huella(PasoEdicion(), ctx) != base
    ctx.cfg = Config(edicion=EdicionCfg(proveedor="stub"))
    # hash del prompt
    ruta = tmp_path / "prompts"
    ruta.mkdir()
    (ruta / "edicion.md").write_text("version uno")
    monkeypatch.setattr("reelgen.pasos.edicion.raiz", lambda: tmp_path)
    h1 = pipeline.huella(PasoEdicion(), ctx)
    (ruta / "edicion.md").write_text("version dos")
    assert pipeline.huella(PasoEdicion(), ctx) != h1


# --- edicion.json es una pieza ---------------------------------------------------------------------------------


def test_usar_edicion_valida_y_marca_manual(tmp_path: Path) -> None:
    from reelgen.modelos import Meta

    ctx = ctx_edicion(tmp_path)
    meta = Meta()
    ok = tmp_path / "mia.json"
    ok.write_text(BUENA)
    guardar_manual(tmp_path, meta, "edicion", ok)
    assert meta.origen["edicion"] == "manual" and leer(tmp_path).eventos[0].palabra == 40
    for contenido, msg in (
        ("{no json", "no es una edicion valida"),
        (MALA.replace("20", "9999"), "no existen"),
    ):
        mala = tmp_path / "mala.json"
        mala.write_text(contenido)
        with pytest.raises(ConfigError, match=msg):
            guardar_manual(tmp_path, meta, "edicion", mala)
    assert ctx.ruta("edicion.json").exists()


def test_edicion_en_pipeline_estado_fijar_soltar_rehacer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    raiz = Path(__file__).resolve().parents[1]
    for d in ("formatos", "prompts"):
        shutil.copytree(raiz / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["una idea", "--dry-run", "--hasta", "edicion"])
    assert r.exit_code == 0, r.output
    carpeta = next((tmp_path / "videos").iterdir())
    assert (carpeta / "edicion.json").exists() and not (carpeta / "reel.mp4").exists()
    assert "edicion" in runner.invoke(app, ["estado"]).output
    r = runner.invoke(app, ["fijar", "edicion", "--si"])
    assert r.exit_code == 0, r.output
    meta = json.loads((carpeta / "meta.json").read_text())
    assert meta["origen"]["edicion"] == "fijado"
    # fijada: rehacer sin --si no se hace; con --si se regenera
    r = runner.invoke(app, ["rehacer", "edicion"])
    assert r.exit_code != 0 and "esta fijada o es manual" in " ".join(r.output.split())
    r = runner.invoke(app, ["soltar", "edicion", "--si"])
    assert "edicion vuelve a generado" in r.output
    antes = (carpeta / "edicion.json").stat().st_mtime_ns
    r = runner.invoke(app, ["rehacer", "edicion", "--si"])
    assert r.exit_code == 0, r.output
    assert (carpeta / "edicion.json").stat().st_mtime_ns != antes
