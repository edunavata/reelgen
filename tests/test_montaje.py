"""Montaje: planos, movimiento continuo, golpes de zoom y sonidos anclados a los eventos de la
edicion, musica con ducking y limitador final."""

import re
import subprocess
from pathlib import Path

from reelgen.config import Config, MontajeCfg
from reelgen.modelos import Edicion, Escena, EscenaEdicion, Evento, Palabra
from reelgen.pasos.montaje import (
    Plano,
    Receta,
    Recursos,
    Sfx,
    construir_comando,
    construir_receta,
    dividir_en_planos,
    listar_audio,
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


def receta(ed: Edicion | None = None, res: Recursos | None = None, cfg: MontajeCfg | None = None):  # type: ignore[no-untyped-def]
    p = pals()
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


def filtro_de(cmd: list[str]) -> str:
    return cmd[cmd.index("-filter_complex") + 1]


def test_valores_por_defecto_sobrios() -> None:
    c = MontajeCfg()
    assert (c.plano_max_s, c.zoom, c.punch_zoom, c.punch_s) == (3.0, 0.06, 0.04, 0.12)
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
        assert all(
            0 < abs(b.ax - a.ax) + abs(b.ay - a.ay) <= 0.4 for a, b in zip(ps, ps[1:], strict=False)
        )  # ligero reencuadre
        assert all(p.imagen == IMGS[esc] for p in ps)
    assert r.sfx == [] and r.golpes == []  # partir una escena nunca suena ni golpea


def test_el_movimiento_viene_de_la_edicion() -> None:
    cmd = construir_comando(MontajeCfg(), receta(), "o.mp4")
    f = filtro_de(cmd)
    assert "z='1+0.0600*" in f  # zoom_in suave
    assert "z='1+0.0600*(1-" in f  # zoom_out
    assert f.count("z='1.0900'") >= 3  # los paneos, con z = 1 + 1,5 x 0,06
    assert "x='(iw-iw/zoom)*(1-(" in f and "y='(ih-ih/zoom)*(1-(" in f  # pan_izq y pan_arriba
    assert "z='1':x='0':y='0'" in f  # fijo
    media = filtro_de(construir_comando(MontajeCfg(), receta(edicion(intensidad="media")), "o.mp4"))
    assert "z='1+0.0960*" in media  # media = 1,6 x suave


def test_golpe_de_zoom_solo_en_los_eventos() -> None:
    p = pals()
    r = receta(edicion(("golpe_zoom", 10), ("golpe_zoom", 30)))
    assert r.golpes == [p[10].ini, p[30].ini]
    f = filtro_de(construir_comando(MontajeCfg(), r, "o.mp4"))
    assert "eval=frame" in f and f.count("between(t,") == 2 * 2  # en ancho y en alto
    assert "1+0.04*(" in f  # +4 %
    assert f"between(t,{p[10].ini:.3f},{p[10].ini + 0.12:.3f})" in f  # 0,12 s
    assert "eval=frame" not in filtro_de(construir_comando(MontajeCfg(), receta(), "o.mp4"))
    sin = receta(edicion(("golpe_zoom", 10)), cfg=MontajeCfg(punch=False))
    assert sin.golpes == []


def test_sonidos_anclados_a_eventos_y_volumenes_bajos(tmp_path: Path) -> None:
    p, cfg = pals(), MontajeCfg()
    ed = edicion(("whoosh", 7), ("pop", 20), ("transicion", 21 + 6), ("whoosh", 40))
    r = receta(ed, recursos_con(tmp_path, musica=False, whoosh=2, pop=1, transicion=1))
    assert [(Path(s.archivo).name.split("_")[0], s.t, s.vol) for s in r.sfx] == [
        ("whoosh", p[7].ini, cfg.vol_whoosh),
        ("pop", p[20].ini, cfg.vol_pop),
        ("transicion", p[27].ini, cfg.vol_transicion),
        ("whoosh", p[40].ini, cfg.vol_whoosh),
    ]
    f = filtro_de(construir_comando(cfg, r, "o.mp4"))
    assert f.count("adelay=") == 4 and "amix=inputs=5:" in f  # voz + 4 sonidos, no uno por plano


def test_transicion_sin_assets_suena_como_whoosh(tmp_path: Path) -> None:
    r = receta(edicion(("transicion", 27)), recursos_con(tmp_path, musica=False, whoosh=1))
    assert [Path(s.archivo).name[:6] for s in r.sfx] == ["whoosh_"[:6]] and r.sfx[
        0
    ].vol == MontajeCfg().vol_whoosh
    assert receta(edicion(("transicion", 27)), recursos_con(tmp_path, musica=False)).sfx == []


def test_sfx_desactivado_o_sin_ficheros_funciona_igual(tmp_path: Path) -> None:
    ed = edicion(("whoosh", 7), ("pop", 20))
    assert receta(ed, recursos_con(tmp_path, whoosh=1, pop=1), MontajeCfg(sfx=False)).sfx == []
    r = receta(ed, Recursos())
    assert r.sfx == [] and r.musica is None
    assert "amix" not in " ".join(construir_comando(MontajeCfg(), r, "o.mp4"))


def test_comando_basico_y_codec() -> None:
    r = receta()
    cmd = construir_comando(MontajeCfg(), r, "o.mp4")
    assert cmd.count("-i") == len(r.planos) + 1 and cmd[-1] == "o.mp4"
    f = filtro_de(cmd)
    assert (
        f"concat=n={len(r.planos)}" in f and "subtitles=subs.ass" in f and "loudnorm=I=-14.0" in f
    )
    assert "libx264" in cmd
    nv = construir_comando(MontajeCfg(codec="h264_nvenc"), r, "o.mp4")
    assert "h264_nvenc" in nv and "libx264" not in nv


def test_musica_con_ducking_y_fundidos(tmp_path: Path) -> None:
    cfg = MontajeCfg()
    r = receta(res=recursos_con(tmp_path))
    cmd = construir_comando(cfg, r, "o.mp4")
    i = cmd.index("-stream_loop")
    assert cmd[i : i + 4] == ["-stream_loop", "-1", "-i", str(tmp_path / "fondo.mp3")]
    f = filtro_de(cmd)
    assert "asplit=2[voz][vozsc]" in f and "sidechaincompress=threshold=0.04:ratio=4.0" in f
    assert "afade=t=in:st=0:d=1.0" in f and f"afade=t=out:st={r.total - 2:.2f}:d=2.0" in f
    assert "[voz][musd]amix=inputs=2:duration=longest:normalize=0,alimiter" in f
    sin = construir_comando(
        MontajeCfg(ducking=False),
        receta(res=recursos_con(tmp_path), cfg=MontajeCfg(ducking=False)),
        "o.mp4",
    )
    assert "sidechaincompress" not in filtro_de(sin)


def test_limitador_final_siempre_y_al_final_de_la_mezcla(tmp_path: Path) -> None:
    techo = 10 ** (-1.3 / 20)  # -1 dBTP con 0,3 dB de margen para el aac
    for res in (Recursos(), recursos_con(tmp_path, whoosh=1)):
        f = filtro_de(construir_comando(MontajeCfg(), receta(edicion(("whoosh", 7)), res), "o.mp4"))
        m = re.search(r"(alimiter=[^\[;]+)\[aout\]", f)
        assert m and f"limit={techo:.4f}" in m[1] and "level=disabled" in m[1]
        assert f.count("alimiter") == 1 and f.endswith("[aout]")  # lo ultimo de la cadena de audio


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
        planos=[Plano("img.png", 0, 0, 40, "fijo", 0.5, 0.5)],
        total=4.0,
        musica="musica.mp3",
        sfx=[Sfx("fx.wav", 0.5, 1.0), Sfx("fx.wav", 0.7, 1.0), Sfx("fx.wav", 0.9, 1.0)],
    )
    _ff(*construir_comando(cfg, receta, "o.mp4")[3:], cwd=tmp_path)  # sin "ffmpeg -y -hide_banner"
    log = _ff(
        "-i", "o.mp4", "-af", "ebur128=peak=true,volumedetect", "-f", "null", "-", cwd=tmp_path
    )
    picos = [float(x) for x in re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)]
    assert picos and max(picos) <= -1.0, log[-600:]
    assert float(re.findall(r"max_volume: (-?[\d.]+) dB", log)[-1]) <= -1.0
