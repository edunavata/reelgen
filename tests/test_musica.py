"""Musica con criterio: catalogo.toml opcional, la edicion elige la cancion y el montaje la usa."""

import json
import logging
import shutil
import subprocess
from pathlib import Path

import pytest

from reelgen import pipeline
from reelgen.config import Config, EdicionCfg, Secretos, cargar
from reelgen.errores import ConfigError
from reelgen.modelos import EleccionMusica
from reelgen.pasos.base import Contexto
from reelgen.pasos.edicion import PasoEdicion, entrada_llm, errores_de_edicion
from reelgen.pasos.montaje import catalogo_musica, recursos
from test_edicion import G, P, ed

RAIZ = Path(__file__).resolve().parents[1]
CATALOGO = """
["calma.mp3"]
animo = "tranquilo"
energia = "baja"

["tension.mp3"]
animo = "misterioso"
energia = "alta"

["no_existe.mp3"]
animo = "alegre"
energia = "media"
"""


def con_musica(home: Path, catalogo: str | None = CATALOGO) -> Path:
    carpeta = home / "assets" / "musica"
    carpeta.mkdir(parents=True)
    for n in ("calma.mp3", "tension.mp3", "suelta.mp3"):
        (carpeta / n).write_bytes(b"x")
    if catalogo is not None:
        (carpeta / "catalogo.toml").write_text(catalogo, encoding="utf-8")
    return carpeta


def test_catalogo_solo_con_canciones_que_existen(tmp_path: Path) -> None:
    assert catalogo_musica(tmp_path) == {}  # opcional
    con_musica(tmp_path)
    cat = catalogo_musica(tmp_path)
    assert list(cat) == ["calma.mp3", "tension.mp3"]
    assert cat["tension.mp3"] == {"animo": "misterioso", "energia": "alta"}


@pytest.mark.parametrize(
    ("texto", "error"),
    [("[[roto", "no es TOML valido"), ('cancion = "x"', "cada cancion es una tabla")],
)
def test_catalogo_mal_escrito_da_error_claro(tmp_path: Path, texto: str, error: str) -> None:
    con_musica(tmp_path, texto)
    with pytest.raises(ConfigError, match=error):
        catalogo_musica(tmp_path)


def test_la_edicion_debe_elegir_una_cancion_del_catalogo() -> None:
    cat = {"calma.mp3": {"animo": "tranquilo"}}
    sin = ed([])
    assert errores_de_edicion(sin, G, P, EdicionCfg()) == []  # sin catalogo no hace falta
    assert "falta `musica`" in " ".join(errores_de_edicion(sin, G, P, EdicionCfg(), cat))
    sin.musica = EleccionMusica(archivo="otra.mp3", motivo="me gusta mucho")
    assert "no esta en el catalogo" in " ".join(errores_de_edicion(sin, G, P, EdicionCfg(), cat))
    sin.musica = EleccionMusica(archivo="calma.mp3", motivo="tono tranquilo")
    assert errores_de_edicion(sin, G, P, EdicionCfg(), cat) == []
    entrada = json.loads(entrada_llm(G, P, EdicionCfg(), cat))
    assert entrada["musica"] == [{"archivo": "calma.mp3", "animo": "tranquilo"}]
    assert "musica" not in json.loads(entrada_llm(G, P, EdicionCfg()))


def ctx_video(home: Path, eleccion: EleccionMusica | None) -> Contexto:
    v = home / "video"
    v.mkdir()
    (v / "idea.txt").write_text("una idea")
    e = ed([])
    e.musica = eleccion
    (v / "edicion.json").write_text(e.model_dump_json())
    return Contexto(cfg=Config(), secretos=Secretos(), carpeta=v, log=logging.getLogger("t"))


def test_musica_tuya_luego_la_elegida_luego_al_azar(tmp_path: Path) -> None:
    carpeta = con_musica(tmp_path)
    ctx = ctx_video(tmp_path, EleccionMusica(archivo="tension.mp3", motivo="misterio del guion"))
    r = recursos(ctx, tmp_path)
    assert (r.musica, r.motivo) == (carpeta / "tension.mp3", "misterio del guion")

    (ctx.carpeta / "musica.mp3").write_bytes(b"x")  # reel usar musica manda sobre todo
    assert recursos(ctx, tmp_path).musica == ctx.carpeta / "musica.mp3"
    (ctx.carpeta / "musica.mp3").unlink()

    (carpeta / "catalogo.toml").write_text('["calma.mp3"]\nanimo = "tranquilo"\n')
    r = recursos(ctx, tmp_path)  # la elegida ya no esta en el catalogo: al azar, como siempre
    assert r.musica and r.musica.parent == carpeta and r.motivo == ""
    (carpeta / "catalogo.toml").unlink()
    assert recursos(ctx, tmp_path).motivo == ""  # sin catalogo, al azar


def test_dry_run_elige_del_catalogo_y_lo_monta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for d in ("formatos", "prompts"):
        shutil.copytree(RAIZ / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    carpeta = con_musica(tmp_path)
    for n in ("calma.mp3", "tension.mp3", "suelta.mp3"):  # mp3 de verdad: el montaje los mezcla
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
             "sine=frequency=200:duration=2", str(carpeta / n)],
            check=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    cli = {
        s: {"proveedor": "fake"}
        for s in ("guion", "voz", "subtitulos", "edicion", "imagenes", "profundidad")
    }
    cli["montaje"] = {"ancho": 270, "alto": 480}
    video = pipeline.nueva_carpeta("los pulpos tienen tres corazones", cli, base=tmp_path)
    cfg = cargar(cli=cli, carpeta_video=video).cfg
    ctx = pipeline.contexto(video, cfg, Secretos(), interactivo=False, verboso=False)
    pipeline.ejecutar(ctx)
    e = json.loads((video / "edicion.json").read_text())
    assert e["musica"]["archivo"] == "calma.mp3"  # FakeLLM: la primera del catalogo
    assert recursos(ctx).musica == carpeta / "calma.mp3"
    assert "musica: calma.mp3" in (video / "log.txt").read_text()

    # cambiar el catalogo rehace la edicion (y por tanto el montaje)
    antes = pipeline.huella(PasoEdicion(), ctx)
    (carpeta / "catalogo.toml").write_text('["tension.mp3"]\nanimo = "misterioso"\n')
    assert pipeline.huella(PasoEdicion(), ctx) != antes


def test_formato_humor_prefiere_musica_de_humor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for d in ("formatos", "prompts"):
        shutil.copytree(RAIZ / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    carpeta = con_musica(tmp_path, CATALOGO + '\n["zz_risas.mp3"]\nanimo = "Humor"\n')
    (carpeta / "zz_risas.mp3").write_bytes(b"x")
    cfg = cargar(cli={"formato": "humor"}).cfg
    assert cfg.edicion.animo_preferido == "humor"
    ctx = ctx_video(tmp_path, None)
    ctx.cfg = cfg
    paso = PasoEdicion()
    assert list(paso.config_relevante(ctx)["catalogo_musica"]) == ["zz_risas.mp3"]  # solo esa
    assert recursos(ctx, tmp_path).musica == carpeta / "zz_risas.mp3"  # al azar: entre las suyas

    # sin canciones de humor: todo el catalogo, como siempre
    (carpeta / "catalogo.toml").write_text(CATALOGO)
    assert list(paso.config_relevante(ctx)["catalogo_musica"]) == ["calma.mp3", "tension.mp3"]
    # sin animo preferido, la huella no cambia respecto a antes de existir la opcion
    (tmp_path / "otro").mkdir()
    normal = ctx_video(tmp_path / "otro", None)
    assert "animo_preferido" not in paso.config_relevante(normal)["edicion"]
