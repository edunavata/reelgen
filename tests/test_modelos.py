import json

from reelgen.config import Config
from reelgen.modelos import Escena, Guion, errores_de_guion
from reelgen.providers.llm.fake import FakeLLM


def guion_fake() -> Guion:
    return Guion.model_validate(json.loads(FakeLLM().completar("", "idea").texto))


def test_guion_fake_cumple_las_reglas(cfg: Config) -> None:
    assert errores_de_guion(guion_fake(), cfg.guion) == []


def test_total_de_palabras_fuera_de_rango(cfg: Config) -> None:
    g = guion_fake()
    g.escenas = g.escenas[:5]
    g.gancho = g.escenas[0].texto
    errores = errores_de_guion(g, cfg.guion)
    assert any("palabras en total" in e for e in errores)
    assert any("5 escenas" in e for e in errores)


def test_gancho_distinto_y_demasiado_largo(cfg: Config) -> None:
    g = guion_fake()
    g.escenas[0] = Escena(texto=" ".join(["palabra"] * 13), prompt="x")
    errores = errores_de_guion(g, cfg.guion)
    assert any("gancho debe ser identico" in e for e in errores)
    assert any("13 palabras, el maximo es 12" in e for e in errores)


def test_escena_demasiado_corta(cfg: Config) -> None:
    g = guion_fake()
    g.escenas[3] = Escena(texto="Muy corta.", prompt="x")
    assert any("la escena 4 tiene 2 palabras" in e for e in errores_de_guion(g, cfg.guion))
