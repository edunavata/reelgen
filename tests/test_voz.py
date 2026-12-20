import json
import logging
from pathlib import Path

import httpx
import pytest

from reelgen import pipeline
from reelgen.config import Config, Secretos, VozCfg
from reelgen.errores import ConfigError
from reelgen.ffmpeg import duracion
from reelgen.http import Http
from reelgen.modelos import Escena, Guion
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import PasoGuion
from reelgen.pasos.voz import PasoVoz, plan_atempo, texto_para_voz
from reelgen.providers.tts.elevenlabs import ElevenLabs


def test_plan_atempo() -> None:
    assert plan_atempo(30, 40, 1.15) == (1.0, 30)
    f, d = plan_atempo(42, 40, 1.15)
    assert f == pytest.approx(1.05) and d == pytest.approx(40)
    f, d = plan_atempo(50, 40, 1.15)  # no cabe ni al maximo
    assert f == 1.15 and d == pytest.approx(50 / 1.15) and d > 40


def test_elevenlabs_peticion() -> None:
    vistas: list[httpx.Request] = []

    def manejador(req: httpx.Request) -> httpx.Response:
        vistas.append(req)
        return httpx.Response(200, content=b"ID3audio")

    cfg = Config(voz=VozCfg(voice_id="vozX"))
    sec = Secretos(elevenlabs_api_key="xi-secreta")
    http = Http(transport=httpx.MockTransport(manejador), reintentos=0)
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        s = ElevenLabs(cfg=cfg, secretos=sec, http=http).sintetizar("hola mundo", Path(d) / "v.mp3")
        assert (Path(d) / "v.mp3").read_bytes() == b"ID3audio"
    (req,) = vistas
    assert req.url.path == "/v1/text-to-speech/vozX" and req.headers["xi-api-key"] == "xi-secreta"
    assert json.loads(req.content) == {
        "text": "hola mundo",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.5, "similarity_boost": 0.75, "style": 0.3,
            "use_speaker_boost": True, "speed": 1.0,
        },
    }  # fmt: skip
    assert s.coste.usd == pytest.approx(10 / 1000 * 0.18)


def test_elevenlabs_sin_claves_da_mensaje_accionable() -> None:
    http = Http(transport=httpx.MockTransport(lambda _: httpx.Response(200)), reintentos=0)
    with pytest.raises(ConfigError, match="Falta ELEVENLABS_API_KEY en .env"):
        ElevenLabs(cfg=Config(), secretos=Secretos(), http=http).sintetizar("x", Path("/tmp/x.mp3"))
    sec = Secretos(elevenlabs_api_key="k")
    with pytest.raises(ConfigError, match="Falta ELEVENLABS_VOICE_ID"):
        ElevenLabs(cfg=Config(), secretos=sec, http=http).sintetizar("x", Path("/tmp/x.mp3"))


def ctx_voz(tmp_path: Path, **voz: object) -> Contexto:
    from reelgen.providers.llm.fake import FakeLLM

    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    c = Contexto(
        cfg=Config(voz=VozCfg(proveedor="fake", **voz)),  # type: ignore[arg-type]
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t"),
    )
    return c


def test_acelera_si_no_cabe(tmp_path: Path) -> None:
    ctx = ctx_voz(tmp_path, duracion_max_s=30.0)  # el guion falso dura ~31,4 s
    PasoVoz().run(ctx)
    assert duracion(tmp_path / "voz.mp3") <= 30.1
    assert not list(tmp_path.glob(".voz_*"))


def test_no_cabe_ni_acelerado_avisa(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ctx = ctx_voz(tmp_path, duracion_max_s=20.0)
    with caplog.at_level(logging.WARNING, logger="t"):
        PasoVoz().run(ctx)
    assert "incluso acelerada" in caplog.text and (tmp_path / "voz.mp3").exists()


def test_regenerar_pide_guion_mas_corto_una_vez(tmp_path: Path) -> None:
    cli = {s: {"proveedor": "fake"} for s in ("guion", "voz", "subtitulos", "imagenes")}
    cli["voz"] |= {"duracion_max_s": 20.0, "si_excede": "regenerar"}
    carpeta = pipeline.nueva_carpeta("idea", cli, base=tmp_path)
    from reelgen.config import cargar

    res = cargar(cli=cli, carpeta_video=carpeta)
    ctx = pipeline.contexto(carpeta, res.cfg, Secretos(), False, False)
    estado = pipeline.ejecutar(ctx, [PasoGuion(), PasoVoz()])
    assert estado == {"guion": "hecho", "voz": "hecho"}
    ajuste = (carpeta / "ajuste_guion.txt").read_text()
    assert "maximo es 20 s" in ajuste and "palabras en total como maximo" in ajuste


def _guion(*textos: str, emociones: tuple[str, ...] = ()) -> Guion:
    emo = list(emociones) + [""] * len(textos)
    return Guion(
        titulo="t", gancho=textos[0], estilo="e",
        escenas=[Escena(texto=t, prompt="p", emocion=emo[i]) for i, t in enumerate(textos)],
    )  # fmt: skip


def test_cada_escena_acaba_en_puntuacion_fuerte_y_se_separa_con_pausa() -> None:
    g = _guion(
        "Nadie pregunto, pero usa Arch",
        "¿En serio?",
        "Y entonces...",
        'Lo llama "aprender".',
        "Fin,",
    )
    v3 = texto_para_voz(g, VozCfg(modelo="eleven_v3"))
    assert v3.split("\n\n") == [
        "Nadie pregunto, pero usa Arch.", "¿En serio?", "Y entonces...", 'Lo llama "aprender".', "Fin.",
    ]  # fmt: skip
    v2 = texto_para_voz(g, VozCfg(modelo="eleven_multilingual_v2", pausa_s=0.5))
    assert v2.count('<break time="0.5s" />') == 4 and v2.startswith(
        "Nadie pregunto, pero usa Arch. <break"
    )


def test_emociones_solo_con_eleven_v3() -> None:
    g = _guion("Hola.", "Adios.", emociones=("excited", ""))
    assert texto_para_voz(g, VozCfg(modelo="eleven_v3")) == "[excited] Hola.\n\nAdios."
    assert "[" not in texto_para_voz(g, VozCfg(modelo="eleven_multilingual_v2"))


def test_voice_settings_y_pausas_entran_en_la_huella(tmp_path: Path) -> None:
    from reelgen.pipeline import huella

    base = huella(PasoVoz(), ctx_voz(tmp_path))
    for cambio in ({"stability": 0.6}, {"speed": 1.1}, {"use_speaker_boost": False},
                   {"modelo": "eleven_v3"}):  # fmt: skip
        assert huella(PasoVoz(), ctx_voz(tmp_path, **cambio)) != base, cambio


def test_texto_con_parentesis_o_corchetes_no_valida() -> None:
    from reelgen.config import GuionCfg
    from reelgen.modelos import errores_de_guion

    g = _guion("Uno dos tres.", "Esto (de verdad) pasa.", "[excited] Y mas.")
    errores = " ".join(errores_de_guion(g, GuionCfg()))
    assert "escena 2 tiene parentesis" in errores and "escena 3 tiene parentesis" in errores


def test_cambiar_el_modelo_de_voz_no_rehace_el_guion(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("idea")
    a = pipeline.huella(PasoGuion(), ctx_voz(tmp_path))
    assert pipeline.huella(PasoGuion(), ctx_voz(tmp_path, modelo="eleven_v3")) == a
