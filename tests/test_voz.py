import base64
import json
import logging
import subprocess
from pathlib import Path

import httpx
import pytest

from reelgen import pipeline
from reelgen.config import Config, Secretos, VozCfg, cargar
from reelgen.costes import Coste
from reelgen.errores import ConfigError, ProviderError
from reelgen.ffmpeg import duracion
from reelgen.http import Http
from reelgen.modelos import Palabra
from reelgen.pasos.base import Contexto
from reelgen.pasos.guion import PasoGuion
from reelgen.pasos.subtitulos import PasoSubtitulos, cortes, leer_palabras
from reelgen.pasos.voz import GuionLargo, PasoVoz, mover, tramos_sin_pausas
from reelgen.providers.align.elevenlabs import ElevenLabsAlineador, SinPermisoForcedAlignment
from reelgen.providers.align.proporcional import repartir
from reelgen.providers.base import Completado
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


def ctx_voz(tmp_path: Path, alineador: str = "fake") -> Contexto:
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    return Contexto(cfg=Config(voz={"proveedor": "fake"}, subtitulos={"proveedor": alineador}),  # type: ignore[arg-type]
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


def _ctx_pipeline(tmp_path: Path, **voz: object) -> Contexto:
    cli: dict[str, object] = {
        s: {"proveedor": "fake"} for s in ("guion", "voz", "subtitulos", "imagenes")
    }
    cli["voz"] = {"proveedor": "fake", **voz}
    carpeta = pipeline.nueva_carpeta("idea", cli, base=tmp_path)
    res = cargar(cli=cli, carpeta_video=carpeta)
    ctx = pipeline.contexto(carpeta, res.cfg, Secretos(), False, False)
    ctx.log = logging.getLogger("t")
    return ctx


def test_si_excede_regenerar_rehace_una_sola_vez_con_tts_falso(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    ctx = _ctx_pipeline(tmp_path, duracion_max_s=15.0)
    with caplog.at_level(logging.WARNING, logger=ctx.log.name):
        estado = pipeline.ejecutar(ctx, [PasoGuion(), PasoVoz()])
    assert estado == {"guion": "hecho", "voz": "hecho"}
    ajuste = (ctx.carpeta / "ajuste_guion.txt").read_text()
    assert "maximo es 15 s" in ajuste and "palabras en total como maximo" in ajuste
    assert "ya se rehizo una vez" in caplog.text


def test_si_excede_regenerar_acorta_el_guion_y_cabe(tmp_path: Path) -> None:
    class LLMAcortador:
        nombre = "acortador"

        def __init__(self) -> None:
            self.llamadas: list[str] = []

        def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
            self.llamadas.append(usuario)
            g = json.loads(FakeLLM().completar(sistema, usuario).texto)
            if "palabras en total como maximo" in usuario:
                g["frases"] = g["frases"][:3]
            return Completado(texto=json.dumps(g, ensure_ascii=False), coste=Coste())

    ctx = _ctx_pipeline(tmp_path, duracion_max_s=15.0)
    llm = LLMAcortador()
    ctx._proveedores[("llm", "fake")] = llm

    class Retrato(pipeline.PasoPersonaje):
        def run(self, ctx: Contexto) -> Coste:
            assert len(ctx.guion().frases) == 3
            return Coste()

    estado = pipeline.ejecutar(ctx, [PasoGuion(), PasoVoz(), Retrato()])
    assert estado == {"guion": "hecho", "voz": "hecho", "personaje": "hecho"}
    assert len(llm.llamadas) == 2
    assert duracion(ctx.ruta("voz.mp3")) <= 15.0


def test_si_excede_avisar_no_regenera(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ctx = _ctx_pipeline(tmp_path, duracion_max_s=15.0, si_excede="avisar")
    with caplog.at_level(logging.WARNING, logger=ctx.log.name):
        estado = pipeline.ejecutar(ctx, [PasoGuion(), PasoVoz()])
    assert estado == {"guion": "hecho", "voz": "hecho"}
    assert not ctx.ruta("ajuste_guion.txt").exists()
    assert "voz.si_excede = avisar" in caplog.text


@pytest.mark.parametrize("origen", ["fijado", "manual"])
def test_guion_fijado_o_manual_nunca_se_rehace(
    tmp_path: Path, origen: str, caplog: pytest.LogCaptureFixture
) -> None:
    ctx = _ctx_pipeline(tmp_path, duracion_max_s=15.0, si_excede="regenerar")
    ctx.ruta("guion.json").write_text(FakeLLM().completar("", "i").texto)
    ctx.meta.origen["guion"] = origen
    with caplog.at_level(logging.WARNING, logger=ctx.log.name):
        estado = pipeline.ejecutar(ctx, [PasoGuion(), PasoVoz()])
    assert estado == {"guion": origen, "voz": "hecho"}
    assert not ctx.ruta("ajuste_guion.txt").exists()
    assert f"guion {origen}, no se rehace" in caplog.text


def test_duracion_se_mide_tras_recortar_pausas(tmp_path: Path) -> None:
    (tmp_path / "guion.json").write_text(FakeLLM().completar("", "i").texto)
    ctx = Contexto(
        cfg=Config(voz=VozCfg(proveedor="fake", duracion_max_s=6.5)),
        secretos=Secretos(),
        carpeta=tmp_path,
        log=logging.getLogger("t"),
    )
    ctx._proveedores[("tts", "fake")] = ConPausas()
    # 7 s crudos > 6.5 s, pero tras recortar la pausa (~6.2 s) <= 6.5 s: no debe lanzar GuionLargo
    try:
        PasoVoz().run(ctx)
    except GuionLargo:
        pytest.fail("No deberia regenerar si cabe tras recortar pausas")
    assert not ctx.ruta("ajuste_guion.txt").exists()


def _voz_manual_ctx(tmp_path: Path, error: Exception) -> Contexto:
    class AlineadorFalso:
        nombre = "elevenlabs"

        def alinear(self, audio: Path, texto: str) -> object:
            raise error

    ctx = ctx_voz(tmp_path, alineador="elevenlabs")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=8",
                    str(tmp_path / "voz.mp3")], check=True)  # fmt: skip
    ctx._proveedores[("align", "elevenlabs")] = AlineadorFalso()
    return ctx


def test_elevenlabs_alineador_distingue_permiso_de_otros_errores(tmp_path: Path) -> None:
    audio = tmp_path / "v.mp3"
    audio.write_bytes(b"ID3")

    def con_respuesta(status: int, cuerpo: dict[str, object]) -> ElevenLabsAlineador:
        http = Http(
            transport=httpx.MockTransport(lambda _: httpx.Response(status, json=cuerpo)),
            reintentos=0,
        )
        return ElevenLabsAlineador(
            cfg=Config(), secretos=Secretos(elevenlabs_api_key="xi"), http=http
        )

    with pytest.raises(SinPermisoForcedAlignment):
        falta = {
            "detail": {
                "status": "missing_permissions",
                "message": "The API key you used is missing the permission forced_alignment to execute this operation.",
            }
        }
        con_respuesta(401, falta).alinear(audio, "hola")

    with pytest.raises(ProviderError):
        con_respuesta(400, falta).alinear(audio, "hola")

    with pytest.raises(ProviderError):
        con_respuesta(401, {"detail": {"message": "missing audio for forced_alignment"}}).alinear(
            audio, "hola"
        )

    with pytest.raises(ProviderError):
        con_respuesta(401, {"detail": {"message": "invalid_api_key"}}).alinear(audio, "hola")

    with pytest.raises(ProviderError):
        con_respuesta(401, {"detail": {"message": "forced_alignment service unavailable"}}).alinear(
            audio, "hola"
        )

    sin_clave = ElevenLabsAlineador(cfg=Config(), secretos=Secretos(), http=Http(reintentos=0))
    with pytest.raises(ConfigError) as exc:
        sin_clave.alinear(audio, "hola")
    assert not isinstance(exc.value, SinPermisoForcedAlignment)


def test_voz_manual_fallback_a_proporcional_si_falta_permiso(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    ctx = _voz_manual_ctx(tmp_path, SinPermisoForcedAlignment("falta forced_alignment"))
    with caplog.at_level(logging.WARNING, logger="t"):
        coste = PasoSubtitulos().run(ctx)
    ps, ws = leer_palabras(ctx), ctx.guion().texto.split()
    assert [p.w for p in ps] == ws and ps[-1].fin == pytest.approx(8.0, abs=0.1)
    assert coste.usd == 0.0
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1
    assert "forced_alignment" in avisos[0] and "proporcional" in avisos[0]


@pytest.mark.parametrize(
    "error",
    [
        ConfigError("Falta ELEVENLABS_API_KEY"),
        ConfigError("otro error forced_alignment"),
        ProviderError("HTTP 500"),
    ],
)
def test_voz_manual_otros_errores_fallan(tmp_path: Path, error: Exception) -> None:
    ctx = _voz_manual_ctx(tmp_path, error)
    with pytest.raises(type(error)):
        PasoSubtitulos().run(ctx)
