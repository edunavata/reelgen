"""Montaje: planos, movimientos, golpes de zoom, musica con ducking y efectos de sonido."""

import random
from pathlib import Path

from reelgen.config import MontajeCfg
from reelgen.modelos import Escena, Palabra
from reelgen.pasos.montaje import (
    MOVIMIENTOS,
    Recursos,
    construir_comando,
    construir_receta,
    dividir_en_planos,
    elegir_movimientos,
    listar_audio,
)

ESCENAS = [
    Escena(texto=f"escena {i} " + "palabra " * 6, prompt="x", enfasis=["palabra"]) for i in range(6)
]
IMGS = [f"img_{i + 1:02d}.png" for i in range(6)]


def pals(cada: float = 0.4) -> list[Palabra]:
    n = sum(len(e.texto.split()) for e in ESCENAS)
    return [Palabra(w="p", ini=i * cada, fin=i * cada + 0.3, enfasis=i % 4 == 1) for i in range(n)]


def receta(
    cfg: MontajeCfg | None = None, res: Recursos | None = None, seed: int = 1, reenganche: int = 3
):  # type: ignore[no-untyped-def]
    p = pals()
    total = p[-1].fin + 0.5
    return construir_receta(
        cfg or MontajeCfg(), ESCENAS, reenganche, p, IMGS, total, seed, res or Recursos()
    )


def test_ningun_plano_dura_mas_de_plano_max() -> None:
    cfg = MontajeCfg()  # 2,5 s
    trozos = dividir_en_planos([0.0, 5.0, 6.0, 12.5], 14.0, cfg)
    assert all(fr / cfg.fps <= cfg.plano_max_s + 1e-9 for _, _, fr in trozos)
    assert [e for e, _, _ in trozos] == [0, 0, 1, 2, 2, 2, 3]  # 5 s -> 2 planos; 6,5 s -> 3 planos
    # continuos y sin huecos: el ultimo termina en el total (limites redondeados de forma acumulada)
    f = 0
    for _, f0, fr in trozos:
        assert f0 == f
        f += fr
    assert f == round(14.0 * cfg.fps)
    assert len(dividir_en_planos([0.0, 1.0], 2.0, cfg)) == 2  # las cortas no se dividen


def test_movimientos_sin_repetir_y_deterministas() -> None:
    a = elegir_movimientos(200, random.Random(7))
    b = elegir_movimientos(200, random.Random(7))
    assert a == b and a != elegir_movimientos(200, random.Random(8))
    assert all(x[0] != y[0] for x, y in zip(a, a[1:], strict=False))  # nunca el mismo dos seguidos
    assert {m for m, _, _ in a} == set(MOVIMIENTOS)  # usa toda la variedad


def test_receta_determinista_por_semilla() -> None:
    assert receta(seed=3) == receta(seed=3)
    assert [p.mov for p in receta(seed=3).planos] != [p.mov for p in receta(seed=4).planos]


def test_golpe_de_zoom_en_las_palabras_de_enfasis() -> None:
    r = receta()
    assert r.enfasis == [p.ini for p in pals() if p.enfasis]
    cmd = construir_comando(MontajeCfg(), r, "o.mp4")
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "eval=frame" in filtro and filtro.count("between(t,") == 2 * len(
        r.enfasis
    )  # en ancho y en alto
    assert "1+0.08*(" in filtro  # +8 %
    assert f"between(t,{r.enfasis[0]:.3f},{r.enfasis[0] + 0.15:.3f})" in filtro  # 0,15 s
    sin = construir_comando(MontajeCfg(punch=False), receta(MontajeCfg(punch=False)), "o.mp4")
    assert "eval=frame" not in sin[sin.index("-filter_complex") + 1]


def test_comando_basico_sin_musica_ni_efectos() -> None:
    r = receta()
    cmd = construir_comando(MontajeCfg(), r, "o.mp4")
    assert cmd.count("-i") == len(r.planos) + 1 and cmd[-1] == "o.mp4"  # un -i por plano + la voz
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert f"concat=n={len(r.planos)}" in filtro and "subtitles=subs.ass" in filtro
    assert "loudnorm=I=-14.0" in filtro and "[aout]" in filtro and "amix" not in filtro
    assert "libx264" in cmd
    nv = construir_comando(MontajeCfg(codec="h264_nvenc"), r, "o.mp4")
    assert "h264_nvenc" in nv and "libx264" not in nv


def test_cada_movimiento_tiene_su_zoompan() -> None:
    filtro = " ".join(construir_comando(MontajeCfg(), receta(), "o.mp4"))
    assert "z='1+0.12*on/" in filtro or "z='1+0.12-0.12*on/" in filtro or "z='1.18'" in filtro
    for mov, esperado in (
        ("pan_izq", "(1-(on/"),
        ("pan_der", "*(on/"),
        ("pan_arriba", "y='(ih-ih/zoom)*(1-(on/"),
    ):
        r = receta()
        r.planos[0].mov = mov
        f = construir_comando(MontajeCfg(), r, "o.mp4")
        assert esperado in f[f.index("-filter_complex") + 1], mov


def recursos_con(tmp_path: Path, musica: bool = True, **sfx: int) -> Recursos:
    res = Recursos(musica=tmp_path / "fondo.mp3" if musica else None)
    for cat, n in sfx.items():
        res.sfx[cat] = [tmp_path / f"{cat}_{i}.wav" for i in range(n)]
    return res


def test_musica_con_ducking_y_fundidos(tmp_path: Path) -> None:
    cfg = MontajeCfg()
    r = receta(cfg, recursos_con(tmp_path))
    cmd = construir_comando(cfg, r, "o.mp4")
    i = cmd.index("-stream_loop")
    assert cmd[i : i + 4] == ["-stream_loop", "-1", "-i", str(tmp_path / "fondo.mp3")]
    f = cmd[cmd.index("-filter_complex") + 1]
    assert "asplit=2[voz][vozsc]" in f and "sidechaincompress=threshold=0.04:ratio=4.0" in f
    assert "afade=t=in:st=0:d=1.0" in f and f"afade=t=out:st={r.total - 2:.2f}:d=2.0" in f
    assert "[voz][musd]amix=inputs=2:duration=longest:normalize=0,alimiter" in f
    sin = construir_comando(
        MontajeCfg(ducking=False),
        receta(MontajeCfg(ducking=False), recursos_con(tmp_path)),
        "o.mp4",
    )
    assert "sidechaincompress" not in sin[sin.index("-filter_complex") + 1]


def test_efectos_whoosh_en_cada_corte_y_pop_en_cada_enfasis(tmp_path: Path) -> None:
    cfg = MontajeCfg()
    r = receta(cfg, recursos_con(tmp_path, musica=False, whoosh=2, pop=1))
    whoosh = [s for s in r.sfx if Path(s.archivo).name.startswith("whoosh")]
    pop = [s for s in r.sfx if Path(s.archivo).name.startswith("pop")]
    assert len(whoosh) == len(r.planos) - 1 and len(pop) == len(r.enfasis)
    assert [s.t for s in whoosh] == [
        p.f0 / cfg.fps for p in r.planos[1:]
    ]  # exactamente en cada corte
    assert [s.t for s in pop] == r.enfasis and {s.vol for s in pop} == {cfg.vol_pop}
    cmd = construir_comando(cfg, r, "o.mp4")
    f = cmd[cmd.index("-filter_complex") + 1]
    assert f.count("adelay=") == len(r.sfx) and "amix=inputs=" in f
    assert f"amix=inputs={1 + len(r.sfx)}:" in f


def test_transicion_sustituye_al_whoosh_en_el_reenganche(tmp_path: Path) -> None:
    cfg = MontajeCfg()
    r = receta(
        cfg, recursos_con(tmp_path, musica=False, whoosh=1, pop=1, transicion=1), reenganche=3
    )
    trans = [s for s in r.sfx if Path(s.archivo).name.startswith("transicion")]
    assert len(trans) == 1 and trans[0].vol == cfg.vol_transicion  # una vez, a volumen bajo
    primer_plano = next(p for p in r.planos if p.escena == 2)  # reenganche=3 -> escena de indice 2
    assert trans[0].t == primer_plano.f0 / cfg.fps
    assert not [
        s for s in r.sfx if Path(s.archivo).name.startswith("whoosh") and s.t == trans[0].t
    ]  # en lugar del whoosh
    assert len([s for s in r.sfx if Path(s.archivo).name.startswith("whoosh")]) == len(r.planos) - 2
    # sin transicion_*, ese corte lleva whoosh como los demas
    sin = receta(cfg, recursos_con(tmp_path, musica=False, whoosh=1), reenganche=3)
    assert (
        len([s for s in sin.sfx if Path(s.archivo).name.startswith("whoosh")])
        == len(sin.planos) - 1
    )


def test_sfx_desactivado_o_sin_ficheros_funciona_igual(tmp_path: Path) -> None:
    assert receta(MontajeCfg(sfx=False), recursos_con(tmp_path, whoosh=1, pop=1)).sfx == []
    r = receta(MontajeCfg(), Recursos())  # carpetas vacias
    assert r.sfx == [] and r.musica is None
    assert "amix" not in " ".join(construir_comando(MontajeCfg(), r, "o.mp4"))


def test_listar_audio_por_prefijo(tmp_path: Path) -> None:
    for n in ("whoosh_b.wav", "whoosh_a.mp3", "pop_1.ogg", "notas.txt", "otro_whoosh.wav"):
        (tmp_path / n).write_bytes(b"x")
    assert [p.name for p in listar_audio(tmp_path, "whoosh_")] == ["whoosh_a.mp3", "whoosh_b.wav"]
    assert listar_audio(tmp_path / "no_existe") == []
