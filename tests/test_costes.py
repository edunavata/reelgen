import base64
import logging
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from reelgen import pipeline
from reelgen.cli import app
from reelgen.config import Config, GuionCfg, Secretos
from reelgen.costes import EVENTOS, leer_eventos
from reelgen.errores import ProviderError
from reelgen.http import Http
from reelgen.modelos import Meta, PasoMeta
from reelgen.providers.images.openrouter import OpenRouterImages
from reelgen.providers.llm.fake import FakeLLM
from reelgen.providers.llm.openrouter import OpenRouterLLM

runner = CliRunner()


def test_consumo_de_guiones_descartados_y_reanudacion(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("Los pulpos", encoding="utf-8")
    ruta_meta = tmp_path / "meta.json"
    antiguo = Meta(coste_total_usd=0.4).model_dump_json()
    ruta_meta.write_text(antiguo, encoding="utf-8")
    cfg = Config(guion=GuionCfg(proveedor="openrouter", reintentos=1))
    claves = Secretos(openrouter_api_key="clave-falsa")
    ctx = pipeline.contexto(tmp_path, cfg, claves, False, False)

    def respuesta(texto: str, coste: float) -> httpx.Response:
        return httpx.Response(200, json={
            "choices": [{"message": {"content": texto}}],
            "model": "modelo-devuelto",
            "usage": {"cost": coste, "prompt_tokens": 1000, "completion_tokens": 500},
        })  # fmt: skip

    respuestas = iter([
        httpx.Response(429), respuesta("inválido", 0.01), respuesta("tampoco vale", 0.02),
        respuesta(FakeLLM().completar("", "idea").texto, 0.03),
    ])  # fmt: skip
    http = Http(transport=httpx.MockTransport(lambda _: next(respuestas)), dormir=lambda _: None)
    proveedor = OpenRouterLLM(cfg=cfg, secretos=claves, http=http)
    ctx._proveedores["llm", "openrouter"] = proveedor
    with pytest.raises(ProviderError, match="tras 2 intentos"):
        pipeline.ejecutar(ctx, hasta="guion")

    diario = tmp_path / EVENTOS
    eventos = list(leer_eventos(diario))
    llamadas = [e for e in eventos if e.tipo == "proveedor"]
    assert [e.reintentos for e in llamadas] == [1, 1]
    assert [e.consumos[0].real_usd for e in llamadas] == [0.01, 0.02]
    assert llamadas[0].consumos[0].estimado_usd == pytest.approx(0.0105)
    assert llamadas[0].consumos[0].modelo == "modelo-devuelto"
    assert eventos[-2].estado == eventos[-1].estado == "error"
    assert Meta.leer(tmp_path).coste_total_usd == 0.43
    assert "clave-falsa" not in diario.read_text() and "tampoco vale" not in diario.read_text()

    # Incluso con una meta anterior y el último registro incompleto, el diario conserva el saldo.
    ruta_meta.write_text(antiguo, encoding="utf-8")
    with diario.open("ab") as archivo:
        archivo.write(b'{"tipo":')
    ctx = pipeline.contexto(tmp_path, cfg, claves, False, False)
    ctx._proveedores["llm", "openrouter"] = proveedor
    assert pipeline.ejecutar(ctx, hasta="guion") == {"guion": "hecho"}
    assert Meta.leer(tmp_path).coste_total_usd == 0.46

    salida = runner.invoke(app, ["costes", str(tmp_path)])
    assert salida.exit_code == 0, salida.output
    assert "0.0600" in salida.output and "0.0315" in salida.output
    assert "modelo-devuelto" in salida.output and "3000 / 1500" in salida.output
    assert "Saldo histórico" in salida.output and "0.400" in salida.output


def test_imagen_reintentada_acumula_real_estimado_y_tokens_de_su_escena(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").touch()
    peticiones = iter([
        {"usage": {"cost": 0.005, "prompt_tokens": 7}},
        {"choices": [{"message": {"images": [{"image_url": {"url": (
            "data:image/png;base64," + base64.b64encode(b"imagen").decode()
        )}}]}}], "usage": {"prompt_tokens": 10, "total_tokens": 15}},
    ])  # fmt: skip
    http = Http(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=next(peticiones))))
    cfg = Config()
    claves = Secretos(openrouter_api_key="clave-falsa")
    prov = OpenRouterImages(cfg=cfg, secretos=claves, http=http)
    ctx = pipeline.contexto(tmp_path, cfg, claves, False, False)
    ctx.llamada(
        "imagenes", prov.nombre, lambda: prov.generar("prompt", tmp_path / "img_03"), escena=3
    )
    ctx.reuso("imagenes", escena=2)
    llamada, cache = leer_eventos(tmp_path / EVENTOS)

    assert llamada.escena == 3 and llamada.reintentos == 1 and llamada.duracion_s >= 0
    assert [c.real_usd for c in llamada.consumos] == [0.005, None]
    assert [c.estimado_usd for c in llamada.consumos] == [cfg.precios.imagen_usd] * 2
    assert llamada.consumos[1].tokens is not None
    assert llamada.consumos[1].tokens.total == 15
    assert cache.escena == 2 and cache.estado == "cache" and not cache.consumos

    salida = runner.invoke(app, ["costes", str(tmp_path)])
    assert salida.exit_code == 0, salida.output
    assert "Escena 03" in salida.output and "Escena 02" in salida.output
    assert "0.0050 + ?" in salida.output and "0.1360" in salida.output


def test_consulta_video_anterior_solo_necesita_sus_metadatos(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").touch()
    (tmp_path / "config.toml").write_text("config antigua ilegible", encoding="utf-8")
    (tmp_path / "guion.json").write_text('{"escenas":[]}', encoding="utf-8")
    meta = Meta(
        pasos={"voz": PasoMeta(huella="vieja", version=1, coste_usd=0.3, proveedor="elevenlabs")},
        coste_total_usd=1.2,
    )
    (tmp_path / "meta.json").write_text(meta.model_dump_json(), encoding="utf-8")
    antes = set(tmp_path.iterdir())

    salida = runner.invoke(app, ["costes", str(tmp_path)])

    assert salida.exit_code == 0, salida.output
    assert "Saldo histórico" in salida.output and "1.200" in salida.output
    assert "0.300" in salida.output and "elevenlabs" in salida.output
    assert set(tmp_path.iterdir()) == antes


def test_tarifa_de_suscripcion_no_se_suma_al_consumo_api(tmp_path: Path) -> None:
    from reelgen.pasos.base import Contexto
    from reelgen.providers.llm.claude_cli import ClaudeCLI

    (tmp_path / "idea.txt").touch()
    ctx = Contexto(Config(), Secretos(), tmp_path, logging.getLogger("test-costes"))
    ctx.llamada(
        "guion",
        "claude",
        lambda: ClaudeCLI.parsear(
            0,
            """{
        "result":"guion",
        "total_cost_usd":0.04,
        "usage":{"input_tokens":123,"output_tokens":45,"cache_read_input_tokens":12},
        "modelUsage":{"claude-prueba":{}}
    }""",
        ),
    )
    (evento,) = leer_eventos(tmp_path / EVENTOS)

    assert evento.modalidad == "suscripcion" and evento.consumos[0].real_usd == 0
    assert evento.consumos[0].tarifa_suscripcion_usd == 0.04
    assert ctx.costes.total == 0
    salida = runner.invoke(app, ["costes", str(tmp_path)])
    assert salida.exit_code == 0, salida.output
    assert "0.0000" in salida.output and "0.040" in salida.output
    assert "claude-prueba" in salida.output and "123 / 45" in salida.output
