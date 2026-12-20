"""UX: origen de las piezas (generado/manual/fijado), referencia al video y comandos."""

import hashlib
import json
import logging
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reelgen import acciones, piezas, pipeline, videos
from reelgen.cli import app
from reelgen.config import Config, Secretos, cargar
from reelgen.costes import Coste
from reelgen.errores import ConfigError
from reelgen.modelos import Meta, Palabra
from reelgen.pasos.base import Contexto
from reelgen.pasos.subtitulos import PasoSubtitulos, coincidencia
from reelgen.providers.base import Transcripcion

runner = CliRunner()
RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Un home con un video dry-run ya generado; cada test trabaja sobre una copia."""
    home = tmp_path_factory.mktemp("base")
    for d in ("formatos", "prompts"):
        shutil.copytree(RAIZ / d, home / d)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("REELGEN_HOME", str(home))
        mp.setattr(acciones, "es_tty", lambda: False)
        r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run"])
        assert r.exit_code == 0, r.output
    return home


@pytest.fixture
def home(base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(base, tmp_path / "h")
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path / "h"))
    return tmp_path / "h"


def video(home: Path) -> Path:
    (v,) = (home / "videos").iterdir()
    return v


def meta(home: Path) -> Meta:
    return Meta.model_validate_json((video(home) / "meta.json").read_text())


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def hashes(home: Path) -> dict[str, str]:
    return {
        p.name: sha(p)
        for p in video(home).iterdir()
        if p.is_file() and p.suffix in (".png", ".mp3", ".mp4", ".json")
    }


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


# --- referencia al video ------------------------------------------------------------------


def test_resolver_nombre_exacto_gana_a_fragmento_y_prefijo(tmp_path: Path) -> None:
    for n in ("2026-12-19-1831-gatos", "2026-12-19-1831-gatos-sobrio"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "idea.txt").write_text("x")
    assert videos.resolver("2026-12-19-1831-gatos", tmp_path).name == "2026-12-19-1831-gatos"
    assert videos.resolver("2026-12-19-1831-gatos-sobrio", tmp_path).name.endswith("-sobrio")
    with pytest.raises(ConfigError, match="Varios videos coinciden"):
        videos.resolver("gatos", tmp_path)  # fragmento ambiguo: sigue fallando
    assert videos.resolver("sobrio", tmp_path).name.endswith("-sobrio")  # fragmento unico


def test_resolver_video(tmp_path: Path) -> None:
    for n in ["2026-12-19-1000-cielo-azul", "2026-12-19-1100-pulpos", "2026-12-19-1200-cielo-rojo"]:
        (tmp_path / n).mkdir()
        (tmp_path / n / "idea.txt").write_text("x")
        time.sleep(0.01)
    assert videos.resolver(None, tmp_path).name.endswith("cielo-rojo")  # el ultimo creado
    assert videos.resolver("pulpos", tmp_path).name.endswith("pulpos")
    assert videos.resolver(str(tmp_path / "2026-12-19-1000-cielo-azul"), tmp_path).name.endswith(
        "cielo-azul"
    )
    with pytest.raises(
        ConfigError, match=r"Varios videos coinciden con 'cielo': .*cielo-azul.*cielo-rojo"
    ):
        videos.resolver("cielo", tmp_path)
    with pytest.raises(ConfigError, match="Ningun video coincide con 'luna'"):
        videos.resolver("luna", tmp_path)
    with pytest.raises(ConfigError, match="No hay videos todavia"):
        videos.resolver(None, tmp_path / "vacio")


def test_parsear_piezas() -> None:
    assert piezas.parsear("imagen:05") == "imagen:5" and piezas.parsear("VOZ") == "voz"
    assert piezas.parsear("montaje", admitir_pasos=True) == "montaje"
    for malo in ("imagen:0", "imagen", "video", "montaje"):
        with pytest.raises(ConfigError):
            piezas.parsear(malo)


# --- origen: las piezas manuales/fijadas son entradas ---------------------------------------


def contexto_fake(home: Path) -> Contexto:
    v = video(home)
    res = cargar(carpeta_video=v)
    return pipeline.contexto(v, res.cfg, Secretos(), interactivo=False, verboso=False)


def test_pieza_fijada_no_se_regenera_aunque_cambie_lo_que_la_genera(home: Path) -> None:
    ctx = contexto_fake(home)
    ctx.meta.origen["voz"] = "fijado"
    ctx.meta.origen["imagen:3"] = "fijado"
    ctx.guardar_meta()
    antes = hashes(home)

    # cambia el modelo de voz, el de imagen y el prompt de la escena 3: todo "regeneraria"
    cfg = ctx.cfg.model_copy(
        update={
            "voz": ctx.cfg.voz.model_copy(update={"modelo": "otro"}),
            "imagenes": ctx.cfg.imagenes.model_copy(update={"modelo": "otro-modelo"}),
        }
    )
    g = json.loads((video(home) / "guion.json").read_text())
    g["escenas"][2]["prompt"] += " de noche"
    (video(home) / "guion.json").write_text(json.dumps(g))

    ctx = pipeline.contexto(video(home), cfg, Secretos(), False, False)
    assert pipeline.ejecutar(ctx, hasta="voz")["voz"] == "fijado"
    pipeline.ejecutar(ctx, hasta="imagenes")
    despues = hashes(home)
    assert despues["voz.mp3"] == antes["voz.mp3"] and despues["img_03.png"] == antes["img_03.png"]
    ctx.meta = Meta.model_validate_json((video(home) / "meta.json").read_text())
    assert ctx.meta.origen == {"voz": "fijado", "imagen:3": "fijado"}


def test_dependientes_se_recalculan_con_el_contenido_de_la_pieza_fijada(home: Path) -> None:
    ctx = contexto_fake(home)
    ctx.meta.origen["imagen:2"] = "manual"
    ctx.guardar_meta()
    assert not pipeline.calcular_plan(ctx).pasos  # todo al dia
    (video(home) / "img_02.png").write_bytes(b"otra imagen")  # el usuario la cambia por fuera
    plan = pipeline.calcular_plan(ctx)
    # la imagen manual no se regenera; su mapa de profundidad y el montaje dependen de su contenido
    assert plan.pasos == ["profundidad", "montaje"]
    assert [p.pieza for p in plan.pendientes()] == ["profundidad", "montaje"]


def test_pieza_manual_sin_fichero_falla_con_error_accionable(home: Path) -> None:
    ctx = contexto_fake(home)
    ctx.meta.origen["voz"] = "manual"
    (video(home) / "voz.mp3").unlink()
    with pytest.raises(ConfigError, match=r"voz es manual.*reel soltar voz"):
        pipeline.ejecutar(ctx, hasta="voz")
    ctx.meta.origen["imagen:4"] = "fijado"
    for f in video(home).glob("img_04.*"):
        f.unlink()
    with pytest.raises(ConfigError, match=r"imagen:4 es fijado.*reel soltar imagen:4"):
        pipeline.ejecutar(ctx, hasta="imagenes")


def test_guion_fijado_no_llama_al_llm(home: Path) -> None:
    ctx = contexto_fake(home)
    ctx.meta.origen["guion"] = "fijado"
    (video(home) / "idea.txt").write_text("una idea completamente distinta\n")
    # el storyboard se rehace con la idea nueva, pero el guion fijado no se toca
    assert pipeline.ejecutar(ctx, hasta="guion") == {"storyboard": "hecho", "guion": "fijado"}


# --- conversiones de ficheros manuales --------------------------------------------------------


def test_imagen_manual_se_recorta_a_9_16(home: Path, tmp_path: Path) -> None:
    ancha = tmp_path / "ancha.jpg"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1600x900:rate=1", "-frames:v", "1", str(ancha))
    v, m = video(home), Meta()
    piezas.guardar_manual(v, m, "imagen:2", ancha)
    out = v / "img_02.png"
    dim = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    assert dim == "506,900"  # 900 * 9/16, sin reescalar
    assert m.origen == {"imagen:2": "manual"} and len(list(v.glob("img_02.*"))) == 1


def test_audio_manual_se_convierte_a_mp3(home: Path, tmp_path: Path) -> None:
    wav = tmp_path / "salva.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:duration=2", str(wav))
    v, m = video(home), Meta()
    piezas.guardar_manual(v, m, "voz", wav)
    assert subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=format_name",
            "-of",
            "csv=p=0",
            str(v / "voz.mp3"),
        ],
        capture_output=True,
        text=True,
    ).stdout.startswith("mp3")
    assert m.origen == {"voz": "manual"}
    with pytest.raises(ConfigError, match="No existe el fichero"):
        piezas.guardar_manual(v, m, "musica", tmp_path / "nada.mp3")
    with pytest.raises(ConfigError, match="tiene 10 escenas"):
        piezas.guardar_manual(v, m, "imagen:99", wav)


# --- voz manual que no coincide con el guion -------------------------------------------------


class Otra:
    nombre = "otra"

    def __init__(self, palabras: str) -> None:
        self.palabras = palabras

    def transcribir(self, audio: Path, idioma: str, pista: str | None = None) -> Transcripcion:
        ws = self.palabras.split()
        return Transcripcion(
            palabras=[Palabra(w=w, ini=i * 0.4, fin=i * 0.4 + 0.3) for i, w in enumerate(ws)],
            coste=Coste(),
        )


def subtitulos_con(home: Path, palabras: str, origen: str) -> list[str]:
    ctx = contexto_fake(home)
    ctx.meta.origen["voz"] = origen  # type: ignore[assignment]
    ctx._proveedores[("transcribe", "fake")] = Otra(palabras)
    PasoSubtitulos().run(ctx)
    return [p["w"] for p in json.loads((video(home) / "palabras.json").read_text())]


def test_voz_manual_distinta_desactiva_la_correccion(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ws = subtitulos_con(home, "hola esto es una narracion totalmente distinta del guion", "manual")
    assert ws[:3] == ["hola", "esto", "es"]  # texto de Whisper, sin corregir
    assert "no coincide con el guion" in " ".join(capsys.readouterr().out.split())


def test_voz_manual_parecida_si_se_corrige(home: Path) -> None:
    texto = json.loads((video(home) / "guion.json").read_text())["escenas"]
    narracion = " ".join(e["texto"] for e in texto).lower().replace("oxígeno", "oxigeno")
    ws = subtitulos_con(home, narracion, "manual")
    assert any(w.startswith("oxígeno") for w in ws)  # corregido con el texto del guion


def test_coincidencia() -> None:
    p = [Palabra(w=w, ini=0, fin=0) for w in "el pulpo nada".split()]
    assert (
        coincidencia(p, "El pulpo nada.") == 1.0 and coincidencia(p, "otra cosa muy distinta") < 0.3
    )


# --- plan y costes ---------------------------------------------------------------------------


def test_coste_estimado_con_proveedores_reales(tmp_path: Path) -> None:
    (tmp_path / "idea.txt").write_text("idea")
    ctx = Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=logging.getLogger("t"))
    plan = pipeline.calcular_plan(ctx)
    assert plan.pasos == [
        "storyboard", "guion", "personaje", "voz", "subtitulos", "edicion", "imagenes",
        "profundidad", "montaje",
    ]  # fmt: skip
    # voz: 27,5 s (media de 25-30) * 2,9 pal/s * 6,3 car/pal = 502 car * 0,18/1000;
    # imagenes: 10 escenas + el retrato del personaje, a 0,039
    assert plan.coste_usd == pytest.approx(502 * 0.18 / 1000 + 11 * 0.039, rel=0.02)
    assert plan.coste_usd > Config().cli.confirmar_si_coste_usd


def test_confirmar_coste(monkeypatch: pytest.MonkeyPatch) -> None:
    from reelgen.pipeline import Plan

    cfg, caro, barato = Config(), Plan(coste_usd=0.47), Plan(coste_usd=0.10)
    preguntas: list[str] = []
    monkeypatch.setattr(
        acciones.Confirm, "ask", lambda texto, **k: preguntas.append(texto) or False
    )
    assert acciones.confirmar_coste(barato, cfg, si=False, tty=True)
    assert acciones.confirmar_coste(caro, cfg, si=True, tty=True)  # --si: no pregunta
    assert acciones.confirmar_coste(caro, cfg, si=False, tty=False)  # sin TTY: no pregunta
    assert preguntas == []
    assert not acciones.confirmar_coste(
        caro, cfg, si=False, tty=True
    )  # en TTY pregunta, y dijo que no
    assert "0.470" in preguntas[0]


# --- comandos ---------------------------------------------------------------------------------


def test_estado_tabla_y_coste(home: Path) -> None:
    r = runner.invoke(app, ["estado"])
    assert r.exit_code == 0, r.output
    for pieza in ("guion", "voz", "imagen:1", "imagen:10", "subtitulos", "montaje", "musica"):
        assert pieza in r.output
    assert "se rehara" not in r.output and "Coste estimado de lo pendiente: ~0.000 USD" in r.output


def test_fijar_y_estado_y_soltar(home: Path) -> None:
    r = runner.invoke(app, ["fijar", "imagen:3"])
    assert r.exit_code == 0 and "imagen:3 fijada" in r.output and "Todo al dia" in r.output
    assert meta(home).origen == {"imagen:3": "fijado"}
    assert (
        "fijado" in runner.invoke(app, ["estado", "pulpos"]).output
    )  # video por fragmento del slug
    assert "ya es fijado" in runner.invoke(app, ["fijar", "pulpos", "imagen:3"]).output
    r = runner.invoke(app, ["soltar", "imagen:3"])
    assert r.exit_code == 0 and "vuelve a generado" in r.output and meta(home).origen == {}


def test_soltar_pieza_fijada_no_regenera(home: Path) -> None:
    assert runner.invoke(app, ["fijar", "voz"]).exit_code == 0
    assert meta(home).origen == {"voz": "fijado"}
    antes = hashes(home) | {"meta.json": ""}
    r = runner.invoke(app, ["soltar", "voz"])
    assert r.exit_code == 0 and "Todo al dia" in r.output
    assert meta(home).origen == {} and hashes(home) | {"meta.json": ""} == antes  # nada se regenera


def test_errores_en_una_linea_y_traceback_con_debug(home: Path) -> None:
    r = runner.invoke(app, ["fijar", "imagen:99"])
    assert r.exit_code == 1
    lineas = [x for x in r.output.splitlines() if x.strip()]
    assert (
        len(lineas) == 1
        and lineas[0].startswith("Error: ")
        and "imagen:99 todavia no existe" in lineas[0]
    )
    r = runner.invoke(app, ["fijar", "imagen:99", "--debug"])
    assert isinstance(r.exception, ConfigError)  # sin capturar: traceback
    assert runner.invoke(app, ["usar", "voz", "/no/existe.mp3"]).exit_code == 1
    assert runner.invoke(app, ["estado", "luna"]).output.startswith("Error: Ningun video coincide")
    assert runner.invoke(app, ["usar", "voz"]).output.startswith("Error: Uso: reel usar")


def test_texto_copia_con_wl_copy(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    llamadas: list[tuple[list[str], str]] = []
    monkeypatch.setattr(
        acciones.shutil, "which", lambda n: "/usr/bin/wl-copy" if n == "wl-copy" else None
    )
    monkeypatch.setattr(
        acciones.subprocess, "run", lambda cmd, input=None, **k: llamadas.append((cmd, input))
    )
    r = runner.invoke(app, ["texto"])
    guion = json.loads((video(home) / "guion.json").read_text())
    esperado = " ".join(e["texto"] for e in guion["escenas"])
    assert r.exit_code == 0 and esperado in r.output
    assert llamadas == [(["/usr/bin/wl-copy"], esperado)]
    monkeypatch.setattr(acciones.shutil, "which", lambda n: None)  # sin wl-copy: solo imprime
    assert runner.invoke(app, ["texto"]).exit_code == 0 and len(llamadas) == 1


def test_abrir(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    abiertos: list[Path] = []
    monkeypatch.setattr(acciones, "abrir_archivo", lambda ruta, estricto: abiertos.append(ruta))
    assert runner.invoke(app, ["abrir", "pulpos"]).exit_code == 0
    assert abiertos == [video(home) / "reel.mp4"]
    (video(home) / "reel.mp4").unlink()
    assert "aun no tiene reel.mp4" in runner.invoke(app, ["abrir"]).output


def test_rehacer_pieza_fijada_exige_confirmacion(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["fijar", "imagen:4"])
    r = runner.invoke(app, ["rehacer", "imagen:4"])  # sin TTY y sin --si
    assert (
        r.exit_code == 1 and "usa --si" in r.output and meta(home).origen == {"imagen:4": "fijado"}
    )

    monkeypatch.setattr(acciones, "es_tty", lambda: True)
    monkeypatch.setattr("reelgen.cli.Confirm.ask", lambda *a, **k: False)
    r = runner.invoke(app, ["rehacer", "imagen:4"])
    assert "Cancelado: no se ha cambiado nada" in r.output and meta(home).origen == {
        "imagen:4": "fijado"
    }

    monkeypatch.setattr("reelgen.cli.Confirm.ask", lambda *a, **k: True)
    monkeypatch.setattr(acciones, "abrir_archivo", lambda *a, **k: None)
    antes = hashes(home)
    (video(home) / "img_04.png").write_bytes(b"corrupta")  # asi se nota que se regenera
    r = runner.invoke(app, ["rehacer", "imagen:4"])
    assert r.exit_code == 0, r.output
    assert meta(home).origen == {}  # al rehacerla vuelve a generado
    d = hashes(home)
    assert d["img_04.png"] == antes["img_04.png"] and {k for k in d if k.startswith("img_")} == {
        k for k in antes if k.startswith("img_")
    }


def test_rehacer_imagen_regenera_solo_esa(home: Path) -> None:
    antes = {p.name: p.stat().st_mtime_ns for p in video(home).glob("img_*.png")}
    r = runner.invoke(app, ["rehacer", "imagen:4"])
    assert r.exit_code == 0 and "imagen:4" in r.output, r.output
    cambiadas = [
        p.name for p in video(home).glob("img_*.png") if p.stat().st_mtime_ns != antes[p.name]
    ]
    assert cambiadas == ["img_04.png"]


def _mtimes(home: Path, patron: str) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in video(home).glob(patron)}


def test_profundidad_es_una_pieza_con_huella_por_escena(home: Path, tmp_path: Path) -> None:
    assert "profundidad" in runner.invoke(app, ["estado"]).output
    antes = _mtimes(home, "profundidad_*.png")
    animada = {"05"}  # la escena 5 del storyboard falso se dibuja con su plantilla
    esperadas = {f"{i:02d}" for i in range(1, 11)} - animada
    assert len(antes) == 9 and set(meta(home).profundidad) == esperadas
    ffmpeg(
        "-f", "lavfi", "-i", "color=c=blue:s=720x1280", "-frames:v", "1", str(tmp_path / "a.png")
    )
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=720x1280", "-frames:v", "1", str(tmp_path / "b.png"))
    r = runner.invoke(app, ["usar", "imagen:4", str(tmp_path / "a.png")])
    assert r.exit_code == 0, r.output
    despues = _mtimes(home, "profundidad_*.png")
    assert [k for k in antes if despues[k] != antes[k]] == ["profundidad_04.png"]  # solo la suya

    r = runner.invoke(app, ["fijar", "profundidad"])
    assert r.exit_code == 0 and "profundidad fijada" in r.output, r.output
    assert runner.invoke(app, ["usar", "imagen:6", str(tmp_path / "b.png")]).exit_code == 0
    assert _mtimes(home, "profundidad_*.png") == despues  # fijada: no se recalcula
    assert runner.invoke(app, ["soltar", "profundidad"]).exit_code == 0

    r = runner.invoke(app, ["rehacer", "profundidad"])
    assert r.exit_code == 0, r.output
    otra = _mtimes(home, "profundidad_*.png")
    assert all(otra[k] != despues[k] for k in otra)  # todas
    assert (
        "un mapa por imagen"
        in runner.invoke(app, ["usar", "profundidad", str(tmp_path / "a.png")]).output
    )


def test_usar_voz_reensambla_y_soltar_la_regenera(home: Path, tmp_path: Path) -> None:
    mia = tmp_path / "salva.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:duration=20", str(mia))
    antes = hashes(home)
    r = runner.invoke(app, ["usar", "voz", str(mia)])
    assert r.exit_code == 0 and "(manual)" in r.output, r.output
    d = hashes(home)
    assert meta(home).origen == {"voz": "manual"}
    assert d["voz.mp3"] != antes["voz.mp3"] and d["palabras.json"] != antes["palabras.json"]
    assert d["reel.mp4"] != antes["reel.mp4"] and d["guion.json"] == antes["guion.json"]
    assert all(d[k] == antes[k] for k in antes if k.startswith("img_"))  # las imagenes no se tocan
    assert "manual" in runner.invoke(app, ["estado"]).output

    r = runner.invoke(app, ["soltar", "voz"])  # una pieza manual vuelve a generarse
    assert r.exit_code == 0 and "se regenerara" in r.output, r.output
    d = hashes(home)
    assert meta(home).origen == {} and d["voz.mp3"] == antes["voz.mp3"]


def test_usar_imagen_y_musica(home: Path, tmp_path: Path) -> None:
    img = tmp_path / "mia.png"
    ffmpeg("-f", "lavfi", "-i", "color=c=red:size=900x900", "-frames:v", "1", str(img))
    r = runner.invoke(app, ["usar", "pulpos", "imagen:2", str(img)])
    assert r.exit_code == 0, r.output
    assert meta(home).origen == {"imagen:2": "manual"}
    antes = hashes(home)
    mus = tmp_path / "fondo.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=110:duration=3", str(mus))
    r = runner.invoke(app, ["usar", "musica", str(mus)])
    assert r.exit_code == 0, r.output
    d = hashes(home)
    assert (video(home) / "musica.mp3").exists() and d["reel.mp4"] != antes["reel.mp4"]
    assert d["img_02.png"] == antes["img_02.png"] and d["voz.mp3"] == antes["voz.mp3"]
    assert "manual" in runner.invoke(app, ["estado"]).output
    gif = tmp_path / "animada.gif"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=64x64:rate=5", "-frames:v", "3", str(gif))
    r = runner.invoke(app, ["usar", "imagen:2", str(gif)])
    assert r.exit_code != 0 and "animada (3 fotogramas)" in r.output, r.output
    assert hashes(home)["img_02.png"] == d["img_02.png"]  # la anterior sigue
    assert (
        runner.invoke(app, ["soltar", "musica"]).exit_code == 0
        and not (video(home) / "musica.mp3").exists()
    )


def test_reanudar_con_cache(home: Path) -> None:
    r = runner.invoke(app, ["reanudar"])
    assert r.exit_code == 0 and "Todo al dia" in r.output


def test_flujo_hasta_guion_y_texto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for d in ("formatos", "prompts"):
        shutil.copytree(RAIZ / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["por que el cielo es azul", "--dry-run", "--hasta", "guion"])
    assert r.exit_code == 0 and "Listo hasta 'guion'" in r.output, r.output
    (v,) = (tmp_path / "videos").iterdir()
    assert not (v / "voz.mp3").exists()
    assert "tres corazones" in runner.invoke(app, ["texto"]).output  # guion del LLM falso
    r = runner.invoke(app, ["estado"])
    assert "voz" in r.output and "depende de guion" not in r.output.split("voz")[0]
    assert "se rehara" in r.output


def test_usar_con_ruta_relativa(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regresion: ffmpeg corre en la carpeta del video, asi que la ruta del usuario debe ser absoluta."""
    carpeta = tmp_path / "descargas"
    carpeta.mkdir()
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:duration=2", str(carpeta / "cielo_azul.mp3"))
    monkeypatch.chdir(carpeta)
    ctx = contexto_fake(home)
    ctx.meta.origen.clear()
    piezas.guardar_manual(ctx.carpeta, ctx.meta, "voz", Path("cielo_azul.mp3"))  # relativa
    assert ctx.meta.origen == {"voz": "manual"} and (video(home) / "voz.mp3").stat().st_size > 0

    r = runner.invoke(app, ["usar", "pulpos", "musica", "./cielo_azul.mp3", "--si"])  # por la CLI
    assert r.exit_code == 0, r.output
    assert (video(home) / "musica.mp3").exists() and str(carpeta / "cielo_azul.mp3") in "".join(
        r.output.split()
    )
    r = runner.invoke(app, ["usar", "voz", "no_esta.mp3"])
    assert r.exit_code == 1 and f"Error:Noexisteelfichero:{carpeta / 'no_esta.mp3'}" in "".join(
        r.output.split()
    )


# --- --revisar: para tras el guion, abre $EDITOR y sigue -----------------------------------------


@pytest.fixture
def vacio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "vacio"
    for d in ("formatos", "prompts"):
        shutil.copytree(RAIZ / d, home / d)
    monkeypatch.setenv("REELGEN_HOME", str(home))
    monkeypatch.setattr(acciones, "es_tty", lambda: True)
    monkeypatch.setattr(acciones, "abrir_archivo", lambda *a, **k: None)
    return home


def editor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, guion: str) -> Path:
    """$EDITOR falso: deja constancia de que se abrio y ejecuta `guion` sobre el fichero ($1)."""
    script = tmp_path / "editor.sh"
    script.write_text(f'#!/bin/sh\necho "$1" >> "{tmp_path}/abiertos"\n{guion}\n')
    script.chmod(0o755)
    monkeypatch.setenv("EDITOR", str(script))
    return tmp_path / "abiertos"


def test_revisar_edita_el_guion_lo_fija_y_sigue(
    vacio: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    abiertos = editor(
        tmp_path, monkeypatch, """sed -i 's/"titulo": "[^"]*"/"titulo": "Titulo editado"/' "$1\""""
    )
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run", "--revisar"])
    assert r.exit_code == 0, r.output
    v = video(vacio)
    assert abiertos.read_text().strip() == str(v / "guion.json")
    assert json.loads((v / "guion.json").read_text())["titulo"] == "Titulo editado"
    assert meta(vacio).origen == {"guion": "fijado"} and (v / "reel.mp4").exists()
    assert "fijado" in r.output


def test_revisar_sin_cambios_sigue_igual(
    vacio: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    abiertos = editor(tmp_path, monkeypatch, "true")
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run", "--revisar"])
    assert r.exit_code == 0, r.output
    assert abiertos.exists() and "sin cambios" in r.output
    assert meta(vacio).origen == {} and (video(vacio) / "reel.mp4").exists()


def test_revisar_con_guion_roto_para_sin_montar(
    vacio: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor(tmp_path, monkeypatch, 'echo "{roto" > "$1"')
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run", "--revisar"])
    assert r.exit_code != 0 and "no es valido tras editarlo" in r.output, r.output
    assert not (video(vacio) / "voz.mp3").exists()


def test_revisar_sin_terminal_falla_antes_de_crear_nada(
    vacio: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acciones, "es_tty", lambda: False)
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run", "--revisar"])
    assert r.exit_code != 0 and "necesita una terminal" in r.output
    assert not (vacio / "videos").exists()


def test_revisar_muestra_el_storyboard_y_fija_el_que_edites(
    vacio: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # el editor recibe guion.json y storyboard.json; aqui solo se cambia el storyboard ($2)
    editor(tmp_path, monkeypatch, """sed -i 's/"nombre": "Pulpo"/"nombre": "Paco"/' "$2\"""")
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run", "--revisar"])
    assert r.exit_code == 0, r.output
    assert "Personaje: Pulpo" in r.output and "push_in" in r.output  # se muestra antes de editar
    v = video(vacio)
    assert json.loads((v / "storyboard.json").read_text())["personaje"]["nombre"] == "Paco"
    assert meta(vacio).origen == {"storyboard": "fijado"} and (v / "reel.mp4").exists()
    assert (v / "personaje.png").exists()
