import base64
import json
import logging
import subprocess
from pathlib import Path

import httpx
import pytest

from reelgen import providers
from reelgen.config import Config, Secretos, VozCfg
from reelgen.errores import ConfigError, ProviderError
from reelgen.ffmpeg import duracion
from reelgen.http import Http
from reelgen.modelos import Palabra
from reelgen.pasos.base import Contexto
from reelgen.pasos.subtitulos import PasoSubtitulos, cortes, leer_palabras
from reelgen.pasos.voz import PasoVoz, mover, tramos_sin_pausas
from reelgen.providers.align.proporcional import repartir
from reelgen.providers.llm.fake import FakeLLM
from reelgen.providers.tts.elevenlabs import ElevenLabs, palabras_de


def test_tramos_y_mover() -> None:
    assert mover(5.0, [(0, 2), (3, 6)]) == 4.0 and mover(2.5, [(0, 2), (3, 6)]) == 2.0
    # silencio inicial casi entero fuera; uno de 1 s en medio queda en 0,2 s
    t = tramos_sin_pausas([(0.0, 0.5), (3.0, 4.0)], 6.0, 0.2)
    assert t == [(0.45, 3.1), (3.9, 6.0)]
    assert sum(b - a for a, b in t) == pytest.approx(6.0 - 0.45 - 0.8)


def test_palabras_desde_la_alineacion_por_caracter() -> None:
    texto = "Hola, mundo."
    al = {"characters": list(texto),
          "character_start_times_seconds": [i * 0.1 for i in range(len(texto))],
          "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(len(texto))]}  # fmt: skip
    ps = palabras_de(al)
    assert [p.w for p in ps] == ["Hola,", "mundo."]
    assert ps[0].fin == pytest.approx(0.4) and ps[1].ini == pytest.approx(0.6)  # sin la coma


def test_elevenlabs_peticion_con_timestamps(tmp_path: Path) -> None:
    vistas: list[httpx.Request] = []
    texto = "hola mundo"
    al = {"characters": list(texto), "character_start_times_seconds": [0.0] * 10,
          "character_end_times_seconds": [0.1] * 10}  # fmt: skip

    def manejador(req: httpx.Request) -> httpx.Response:
        vistas.append(req)
        return httpx.Response(200, json={"audio_base64": base64.b64encode(b"ID3").decode(),
                                         "alignment": al})  # fmt: skip

    http = Http(transport=httpx.MockTransport(manejador), reintentos=0)
    s = ElevenLabs(cfg=Config(voz=VozCfg(voice_id="vozX")), secretos=Secretos(
        elevenlabs_api_key="xi"), http=http).sintetizar(texto, tmp_path / "v.mp3")  # fmt: skip
    (req,) = vistas
    assert req.url.path == "/v1/text-to-speech/vozX/with-timestamps"
    assert (tmp_path / "v.mp3").read_bytes() == b"ID3" and [p.w for p in s.palabras] == [
        "hola",
        "mundo",
    ]
    assert json.loads(req.content)["model_id"] == "eleven_multilingual_v2"


def test_elevenlabs_sin_claves_da_mensaje_accionable() -> None:
    http = Http(transport=httpx.MockTransport(lambda _: httpx.Response(200)), reintentos=0)
    with pytest.raises(ConfigError, match="Falta ELEVENLABS_API_KEY en .env"):
        ElevenLabs(cfg=Config(), secretos=Secretos(), http=http).sintetizar("x", Path("/tmp/x.mp3"))


def ctx_voz(tmp_path: Path) -> Contexto:
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    return Contexto(cfg=Config(voz={"proveedor": "fake"}, subtitulos={"proveedor": "fake"}),  # type: ignore[arg-type]
                    secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))  # fmt: skip


class ConPausas:
    """TTS que mete 1 s de silencio entre dos tramos de tono y da tiempos exactos."""

    nombre = "pausas"

    def sintetizar(self, texto: str, destino: Path) -> object:
        from reelgen.providers.base import Sintesis
        from reelgen.providers.tts.fake import uniformes

        ws = texto.split()
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=f=300:d=3,apad=pad_dur=1[a];sine=f=300:d=3[b];[a][b]concat=n=2:v=0:a=1",
                        "-filter_complex_threads", "1", str(destino)], check=True)  # fmt: skip
        mitad = len(ws) // 2
        ps = uniformes(" ".join(ws[:mitad]), 3.0) + [
            Palabra(w=p.w, ini=p.ini + 4, fin=p.fin + 4)
            for p in uniformes(" ".join(ws[mitad:]), 3.0)
        ]
        return Sintesis(palabras=ps)


def test_la_voz_recorta_pausas_y_mueve_los_tiempos(tmp_path: Path) -> None:
    ctx = ctx_voz(tmp_path)
    ctx._proveedores[("tts", "fake")] = ConPausas()
    PasoVoz().run(ctx)
    assert duracion(tmp_path / "voz.mp3") == pytest.approx(6.2, abs=0.15)
    PasoSubtitulos().run(ctx)  # usa los tiempos de la voz, sin alinear
    ps = leer_palabras(ctx)
    n = len(ctx.guion().texto.split())
    assert len(ps) == n and ps[n // 2].ini == pytest.approx(3.2, abs=0.15)


def test_voz_manual_se_alinea(tmp_path: Path) -> None:
    ctx = ctx_voz(tmp_path)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=8",
                    str(tmp_path / "voz.mp3")], check=True)  # fmt: skip
    PasoSubtitulos().run(ctx)
    ps, ws = leer_palabras(ctx), ctx.guion().texto.split()
    assert [p.w for p in ps] == ws and ps[-1].fin == pytest.approx(8.0, abs=0.1)


def test_repartir_salta_los_silencios() -> None:
    ps = repartir("aa bb cc dd", [(0.0, 1.0), (2.0, 3.0)])
    assert ps[0].ini == 0.0 and all(not (1.0 < p.ini < 2.0) for p in ps) and ps[-1].fin == 3.0


def test_cortes_por_frase() -> None:
    ps = [Palabra(w=w, ini=i, fin=i + 0.5) for i, w in enumerate("a b c d e".split())]
    assert cortes(["a b", "c d e"], ps, 0.6) == [(0.0, 2), (2, 4.5 + 0.6)]
    # alineador con otro numero de palabras: reparto proporcional
    assert cortes(["a b", "c d"], ps[:4] + [ps[4]], 0.0)[1][0] == ps[round(2 * 5 / 4)].ini


def _voz_manual_ctx(tmp_path: Path, error: Exception) -> Contexto:
    class AlineadorFalso:
        nombre = "elevenlabs"

        def alinear(self, audio: Path, texto: str) -> object:
            raise error

    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=8",
                    str(tmp_path / "voz.mp3")], check=True)  # fmt: skip
    ctx = Contexto(cfg=Config(voz={"proveedor": "fake"}, subtitulos={"proveedor": "elevenlabs"}),  # type: ignore[arg-type]
                   secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))  # fmt: skip
    ctx._proveedores[("align", "elevenlabs")] = AlineadorFalso()
    return ctx


def test_voz_manual_sin_permiso_usa_proporcional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setitem(
        providers.REGISTRO,
        ("align", "proporcional"),
        "reelgen.providers.align.proporcional:Proporcional",
    )
    ctx = _voz_manual_ctx(tmp_path, ConfigError("sin permiso forced_alignment"))
    with caplog.at_level(logging.WARNING, logger="t"):
        PasoSubtitulos().run(ctx)
    ps, ws = leer_palabras(ctx), ctx.guion().texto.split()
    assert [p.w for p in ps] == ws and ps[-1].fin == pytest.approx(8.0, abs=0.1)
    avisos = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1 and "forced_alignment" in avisos[0].message


@pytest.mark.parametrize(
    "error", [ConfigError("Falta ELEVENLABS_API_KEY"), ProviderError("HTTP 500")]
)
def test_voz_manual_otros_errores_fallan(tmp_path: Path, error: Exception) -> None:
    ctx = _voz_manual_ctx(tmp_path, error)
    with pytest.raises(type(error)):
        PasoSubtitulos().run(ctx)
