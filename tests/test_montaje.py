"""Montaje: planos, movimiento continuo, golpes de zoom y sonidos anclados a los eventos de la
edicion, musica con ducking y limitador final."""

import json
import re
import statistics
import subprocess
from pathlib import Path
from typing import Any

from movimiento import medir
from reelgen.config import Config, MontajeCfg, ParallaxCfg
from reelgen.modelos import Edicion, Escena, EscenaEdicion, Evento, Palabra
from reelgen.pasos.montaje import (
    Plano,
    Receta,
    Recursos,
    Sfx,
    ancla,
    construir_comando,
    construir_receta,
    dividir_en_planos,
    listar_audio,
    montar,
)
from reelgen.pasos.subtitulos import generar_ass

ESCENAS = [
    Escena(texto=f"escena {i} " + "palabra " * 6, prompt="x", enfasis=["palabra"]) for i in range(6)
]
IMGS = [f"img_{i + 1:02d}.png" for i in range(6)]
MOVS = ["zoom_in", "pan_der", "zoom_out", "pan_izq", "pan_arriba", "fijo"]


def pals(cada: float = 0.4) -> list[Palabra]:
    n = sum(len(e.texto.split()) for e in ESCENAS)
    return [Palabra(w="p", ini=i * cada, fin=i * cada + 0.3) for i in range(n)]


def edicion(*eventos: tuple[str, int], intensidad: str = "suave") -> Edicion:
    return Edicion(
        escenas=[
            EscenaEdicion(escena=i + 1, movimiento=m, intensidad=intensidad)  # type: ignore[arg-type]
            for i, m in enumerate(MOVS)
        ],
        eventos=[Evento(tipo=t, palabra=p, motivo="porque si") for t, p in eventos],  # type: ignore[arg-type]
    )


def receta(  # type: ignore[no-untyped-def]
    ed: Edicion | None = None,
    res: Recursos | None = None,
    cfg: MontajeCfg | None = None,
    cada: float = 0.4,
):
    p = pals(cada)
    return construir_receta(
        cfg or MontajeCfg(),
        ESCENAS,
        ed or edicion(),
        p,
        IMGS,
        p[-1].fin + 0.5,
        1,
        res or Recursos(),
    )


def recursos_con(tmp_path: Path, musica: bool = True, **sfx: int) -> Recursos:
    res = Recursos(musica=tmp_path / "fondo.mp3" if musica else None)
    for cat, n in sfx.items():
        res.sfx[cat] = [tmp_path / f"{cat}_{i}.wav" for i in range(n)]
    return res


def test_valores_por_defecto_sobrios() -> None:
    c = MontajeCfg()
    assert (c.plano_max_s, c.zoom, c.punch_zoom, c.punch_s) == (3.0, 0.06, 0.04, 0.4)
    assert max(c.vol_whoosh, c.vol_pop, c.vol_transicion) <= 0.2 < 1.0  # muy por debajo de la voz
    assert c.techo_db == -1.0


def test_ningun_plano_dura_mas_de_plano_max() -> None:
    cfg = MontajeCfg()
    trozos = dividir_en_planos([0.0, 5.0, 6.0, 12.5], 14.0, cfg)
    assert all(fr / cfg.fps <= cfg.plano_max_s + 1e-9 for _, _, fr in trozos)
    assert [e for e, _, _ in trozos] == [0, 0, 1, 2, 2, 2, 3]
    f = 0
    for _, f0, fr in trozos:  # continuos, sin huecos ni deriva
        assert f0 == f
        f += fr
    assert f == round(14.0 * cfg.fps)


def test_movimiento_continuo_dentro_de_una_escena() -> None:
    cfg = MontajeCfg(plano_max_s=1.0)  # fuerza varios planos por escena
    r = receta(cfg=cfg)
    for esc in range(6):
        ps = [p for p in r.planos if p.escena == esc]
        assert len(ps) > 1
        assert {p.mov for p in ps} == {MOVS[esc]}  # misma direccion en todos los planos
        assert ps[0].p0 == 0 and ps[-1].p1 == 1
        assert all(b.p0 == a.p1 for a, b in zip(ps, ps[1:], strict=False))  # el recorrido sigue
        assert {(p.ax, p.ay) for p in ps} == {(ps[0].ax, ps[0].ay)}  # sin saltos de encuadre
        assert all(p.imagen == IMGS[esc] for p in ps)
    assert r.sfx == [] and r.golpes == []  # partir una escena nunca suena ni golpea


def test_escena_sin_fotogramas_no_desplaza_el_resto() -> None:
    cfg = MontajeCfg()
    trozos = dividir_en_planos([0.0, 2.0, 2.0, 5.0], 6.0, cfg)  # la escena 1 dura 0
    assert [e for e, _, _ in trozos] == [0, 2, 3]
    assert [f0 for _, f0, _ in trozos] == [0, 60, 150]
    assert sum(fr for _, _, fr in trozos) == round(6.0 * cfg.fps)  # ni un fotograma de mas


def test_el_encuadre_de_una_escena_no_depende_de_las_demas() -> None:
    r = receta()
    assert all((p.ax, p.ay) == ancla(1, p.escena) for p in r.planos)
    otro = construir_receta(
        MontajeCfg(),
        ESCENAS[:3],
        edicion(intensidad="media"),
        pals(),
        IMGS[:3],
        20.0,
        1,
        Recursos(),
    )
    assert {p.escena: (p.ax, p.ay) for p in otro.planos} == {
        p.escena: (p.ax, p.ay) for p in r.planos if p.escena < 3
    }
    assert len({ancla(s, e) for s in range(20) for e in range(6)}) > 1  # varia con semilla y escena


def test_transicion_sin_assets_suena_como_whoosh(tmp_path: Path) -> None:
    r = receta(edicion(("transicion", 27)), recursos_con(tmp_path, musica=False, whoosh=1))
    assert [Path(s.archivo).name[:6] for s in r.sfx] == ["whoosh_"[:6]] and r.sfx[
        0
    ].vol == MontajeCfg().vol_whoosh
    assert receta(edicion(("transicion", 27)), recursos_con(tmp_path, musica=False)).sfx == []


def test_listar_audio_por_prefijo(tmp_path: Path) -> None:
    for n in ("whoosh_b.wav", "whoosh_a.mp3", "pop_1.ogg", "notas.txt", "otro_whoosh.wav"):
        (tmp_path / n).write_bytes(b"x")
    assert [p.name for p in listar_audio(tmp_path, "whoosh_")] == ["whoosh_a.mp3", "whoosh_b.wav"]
    assert listar_audio(tmp_path / "no_existe") == []


# --- audio real: la mezcla saturada no pasa de -1 dBTP ------------------------------------------------


def _ff(*args: str, cwd: Path) -> str:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", *args], cwd=cwd, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr[-400:]
    return r.stderr


def test_pico_final_no_supera_menos_1_db(tmp_path: Path) -> None:
    _ff("-f", "lavfi", "-i", "color=c=red:s=270x480", "-frames:v", "1", "img.png", cwd=tmp_path)
    _ff(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=300:duration=4",
        "-c:a",
        "libmp3lame",
        "voz.mp3",
        cwd=tmp_path,
    )
    _ff(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=200:duration=4",
        "-c:a",
        "libmp3lame",
        "musica.mp3",
        cwd=tmp_path,
    )
    _ff(
        "-f", "lavfi", "-i", "sine=frequency=500:duration=1", "fx.wav", cwd=tmp_path
    )  # a tope de volumen
    cfg = MontajeCfg(
        ancho=270, alto=480, fps=10, vol_musica=1.0, vol_whoosh=1.0, vol_pop=1.0, crf=35
    )
    (tmp_path / "subs.ass").write_text(
        generar_ass([Palabra(w="hola", ini=0, fin=1)], Config().subtitulos, cfg), encoding="utf-8"
    )
    receta = Receta(
        planos=[Plano(imagen="img.png", escena=0, f0=0, frames=40, mov="fijo", ax=0.5, ay=0.5)],
        total=4.0,
        musica="musica.mp3",
        sfx=[Sfx("fx.wav", 0.5, 1.0), Sfx("fx.wav", 0.7, 1.0), Sfx("fx.wav", 0.9, 1.0)],
    )
    montar(tmp_path, cfg, ParallaxCfg(), receta, "o.mp4")
    log = _ff(
        "-i", "o.mp4", "-af", "ebur128=peak=true,volumedetect", "-f", "null", "-", cwd=tmp_path
    )
    picos = [float(x) for x in re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)]
    assert picos and max(picos) <= -1.0, log[-600:]
    assert float(re.findall(r"max_volume: (-?[\d.]+) dB", log)[-1]) <= -1.0


# --- render real pequeno: se mide el resultado, no el texto del comando ----------------------------

PEQ = MontajeCfg(ancho=360, alto=640, crf=30, preset="ultrafast")


def _preparar(carpeta: Path, voz: str = "sine=frequency=100:duration=8") -> None:
    """Imagenes con textura (para medir el movimiento), voz y subtitulos sin texto."""
    _ff("-f", "lavfi", "-i", "nullsrc=s=720x1280,geq=lum='random(1)*255':cb=128:cr=128,gblur=sigma=3",
        "-frames:v", "1", "img_01.png", cwd=carpeta)  # fmt: skip
    for img in IMGS[1:]:
        (carpeta / img).write_bytes((carpeta / IMGS[0]).read_bytes())
    _ff("-f", "lavfi", "-i", voz, "-c:a", "libmp3lame", "voz.mp3", cwd=carpeta)
    ass = generar_ass([Palabra(w="x", ini=0, fin=1)], Config().subtitulos, PEQ)
    (carpeta / "subs.ass").write_text(
        "".join(x for x in ass.splitlines(True) if not x.startswith("Dialogue:")), encoding="utf-8"
    )


def _montar(carpeta: Path, r: Receta, cfg: MontajeCfg = PEQ) -> Path:
    montar(carpeta, cfg, ParallaxCfg(), r, "o.mp4")
    return carpeta / "o.mp4"


def _sonda(video: Path) -> dict[str, Any]:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return json.loads(r.stdout)  # type: ignore[no-any-return]


def _nivel(video: Path, ini: float, fin: float, filtro: str) -> float:
    """RMS (dB) del audio entre `ini` y `fin` tras `filtro`."""
    log = _ff("-i", str(video), "-af", f"atrim={ini}:{fin},{filtro},astats=measure_perchannel=none:measure_overall=RMS_level",
              "-f", "null", "-", cwd=video.parent)  # fmt: skip
    v = re.findall(r"RMS level dB: (-?[\d.]+|-inf)", log)[-1]
    return -200.0 if v == "-inf" else float(v)


def _por_escena(r: Receta, video: Path) -> dict[int, tuple[float, ...]]:
    """Mediana de (dx, dy, dz) por fotograma dentro de cada escena (sin el corte de entrada)."""
    pasos = medir(video)
    out = {}
    for esc in sorted({p.escena for p in r.planos}):
        ps = [p for p in r.planos if p.escena == esc]
        ini, fin = ps[0].f0, ps[-1].f0 + ps[-1].frames
        m = pasos[ini : min(fin - 1, len(pasos))]  # pasos[i]: fotograma i -> i+1
        out[esc] = tuple(statistics.median(getattr(x, c) for x in m) for c in ("dx", "dy", "dz"))
    return out


def test_cada_movimiento_mueve_la_camara_como_dice(tmp_path: Path) -> None:
    _preparar(tmp_path)
    r = receta(cfg=PEQ, cada=0.15)  # MOVS: zoom_in, pan_der, zoom_out, pan_izq, pan_arriba, fijo
    m = _por_escena(r, _montar(tmp_path, r))
    zin, pder, zout, pizq, parr, fijo = (m[i] for i in range(6))
    assert zin[2] > 0.001 and zout[2] < -0.001  # acerca / aleja
    assert pder[0] < -0.5 and pizq[0] > 0.5  # la camara va a la derecha: la imagen, a la izquierda
    assert parr[1] > 0.5  # la camara sube: la imagen baja
    assert all(abs(dz) < 0.0005 for _, _, dz in (pder, pizq, parr))  # los paneos no hacen zoom
    assert abs(pder[1]) < 0.2 and abs(parr[0]) < 0.2  # ni se salen de su eje
    assert max(abs(v) for v in fijo[:2]) < 0.1 and abs(fijo[2]) < 0.0002

    media = receta(edicion(intensidad="media"), cfg=PEQ, cada=0.15)
    zin_media = _por_escena(media, _montar(tmp_path, media))[0][2]
    assert 1.3 < zin_media / zin[2] < 1.9  # media = 1,6 x suave


def test_golpe_de_zoom_entra_y_sale_suave(tmp_path: Path) -> None:
    _preparar(tmp_path)
    p = pals(0.15)
    quietas = Edicion(
        escenas=[
            EscenaEdicion(escena=i + 1, movimiento="fijo", intensidad="suave") for i in range(6)
        ],
        eventos=[Evento(tipo="golpe_zoom", palabra=10, motivo="prueba")],
    )
    r = receta(quietas, cfg=PEQ, cada=0.15)
    assert r.golpes == [p[10].ini]
    escala, curva = 1.0, []
    for paso in medir(_montar(tmp_path, r)):
        escala *= 1 + paso.dz
        curva.append((paso.t, escala, paso.dz))
    t_pico, pico, _ = max(curva, key=lambda c: c[1])
    assert 1.03 < pico < 1.05  # +4 %
    assert abs(t_pico - (p[10].ini + 0.1)) < 0.07  # pico poco despues de la palabra
    fuera = [e for t, e, _ in curva if t < p[10].ini - 0.12 or t > p[10].ini + 0.35]
    assert all(abs(e - 1) < 0.003 for e in fuera)  # antes y despues, la escala de siempre
    assert max(abs(dz) for _, _, dz in curva) < 0.015  # ningun fotograma salta
    assert receta(quietas, cfg=MontajeCfg(punch=False), cada=0.15).golpes == []


def test_sonidos_suenan_en_sus_eventos(tmp_path: Path) -> None:
    _preparar(tmp_path)
    res = recursos_con(tmp_path, musica=False, whoosh=2, pop=1, transicion=1)
    for archivos in res.sfx.values():
        for a in archivos:
            _ff("-f", "lavfi", "-i", "sine=frequency=2000:duration=0.1", str(a), cwd=tmp_path)
    p, cfg = pals(0.15), PEQ
    ed = edicion(("whoosh", 7), ("pop", 20), ("transicion", 27), ("whoosh", 40))
    r = receta(ed, res, cfg=cfg, cada=0.15)
    assert [(Path(s.archivo).name.split("_")[0], s.vol) for s in r.sfx] == [
        ("whoosh", cfg.vol_whoosh), ("pop", cfg.vol_pop),
        ("transicion", cfg.vol_transicion), ("whoosh", cfg.vol_whoosh),
    ]  # fmt: skip
    video = _montar(tmp_path, r)
    log = _ff("-i", str(video), "-af", f"{AGUDOS},silencedetect=noise=-55dB:d=0.05",
              "-f", "null", "-", cwd=tmp_path)  # fmt: skip
    finales = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    inicios = [t for t in finales if t < r.total - 0.1]  # el ultimo es el final del fichero
    esperados = [p[i].ini for i in (7, 20, 27, 40)]
    assert len(inicios) == 4, log[-800:]  # uno por evento, ninguno por plano
    assert all(abs(a - b) < 0.03 for a, b in zip(inicios, esperados, strict=True)), inicios


def test_sin_efectos_ni_musica_solo_suena_la_voz(tmp_path: Path) -> None:
    ed = edicion(("whoosh", 7), ("pop", 20))
    assert receta(ed, recursos_con(tmp_path, whoosh=1, pop=1), MontajeCfg(sfx=False)).sfx == []
    _preparar(tmp_path)
    r = receta(ed, Recursos(), cfg=PEQ, cada=0.15)
    assert r.sfx == [] and r.musica is None
    video = _montar(tmp_path, r)
    assert _nivel(video, 0.5, 5.0, "volume=1") > -30  # la voz suena
    assert _nivel(video, 0.5, 5.0, AGUDOS) < -60  # y nada mas


def test_salida_con_el_formato_pedido(tmp_path: Path) -> None:
    _preparar(tmp_path)
    r = receta(cfg=PEQ, cada=0.15)
    s = _sonda(_montar(tmp_path, r))
    v = next(x for x in s["streams"] if x["codec_type"] == "video")
    a = next(x for x in s["streams"] if x["codec_type"] == "audio")
    assert (v["codec_name"], v["width"], v["height"], v["pix_fmt"]) == ("h264", 360, 640, "yuv420p")
    assert v["r_frame_rate"] == "30/1"
    assert abs(int(v["nb_read_frames"]) - r.total * 30) <= 1  # ni sobran ni faltan fotogramas
    assert (a["codec_name"], a["sample_rate"]) == ("aac", "48000")
    assert abs(float(s["format"]["duration"]) - r.total) < 0.05
    nv = construir_comando(
        MontajeCfg(codec="h264_nvenc"), r, ".clips.txt", "o.mp4"
    )  # sin GPU en CI
    assert nv[nv.index("-c:v") + 1] == "h264_nvenc"


def test_musica_en_bucle_con_ducking_y_fundidos(tmp_path: Path) -> None:
    # voz a 1 kHz solo entre 2 y 3,5 s (el ruido del aac con voz taparia el fundido de entrada);
    # musica de 200 Hz mas corta que el video
    _preparar(tmp_path, voz="sine=frequency=1000:duration=1.5,adelay=2000:all=1,apad=whole_dur=8")
    _ff("-f", "lavfi", "-i", "sine=frequency=200:duration=2.5", "-c:a", "libmp3lame", "musica.mp3",
        cwd=tmp_path)  # fmt: skip
    plano = Plano(imagen="img_01.png", escena=0, f0=0, frames=240, mov="fijo", ax=0.5, ay=0.5)
    r = Receta(planos=[plano], total=8.0, musica="musica.mp3")

    video = _montar(tmp_path, r)
    libre = _nivel(video, 4.2, 5.2, GRAVES)  # tras el bucle y sin voz
    assert libre > -60  # el bucle sigue sonando pasado el final del fichero
    assert libre - _nivel(video, 2.6, 3.4, GRAVES) > 3  # baja mientras habla la voz
    assert _nivel(video, 0.0, 0.15, GRAVES) < libre - 10  # fundido de entrada
    assert _nivel(video, 7.7, 8.0, GRAVES) < libre - 6  # fundido de salida

    sin = _montar(tmp_path, r, PEQ.model_copy(update={"ducking": False}))
    assert abs(_nivel(sin, 4.2, 5.2, GRAVES) - _nivel(sin, 2.6, 3.4, GRAVES)) < 1.5


AGUDOS = "highpass=f=1500,highpass=f=1500,highpass=f=1500"  # solo los efectos (2 kHz)
GRAVES = "lowpass=f=300,lowpass=f=300,lowpass=f=300"  # solo la musica (200 Hz)
