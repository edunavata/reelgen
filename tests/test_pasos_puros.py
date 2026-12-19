from reelgen.config import MontajeCfg, SubtitulosCfg
from reelgen.modelos import Palabra
from reelgen.pasos.montaje import construir_comando, inicios_de_escena
from reelgen.pasos.subtitulos import generar_ass, t_ass


def pals(n: int) -> list[Palabra]:
    return [Palabra(w=f"p{i}", ini=i * 0.5, fin=i * 0.5 + 0.4) for i in range(n)]


def test_t_ass() -> None:
    assert t_ass(0) == "0:00:00.00"
    assert t_ass(3725.5) == "1:02:05.50"


def test_ass_grupos_y_palabra_activa() -> None:
    ass = generar_ass(pals(4), SubtitulosCfg(), MontajeCfg())
    dialogos = [linea for linea in ass.splitlines() if linea.startswith("Dialogue")]
    assert len(dialogos) == 4  # una linea por palabra
    assert r"{\c&H00FFFF&\fscx112\fscy112}P0" in dialogos[0]
    assert dialogos[0].count("P1") == 1 and "P3" not in dialogos[0]  # grupos de 3
    assert "Dialogue: 0,0:00:00.00,0:00:00.50,Reel" in dialogos[0]
    assert "PlayResX: 1080" in ass and "Fontname" in ass


def test_ass_respeta_config() -> None:
    ass = generar_ass(pals(2), SubtitulosCfg(mayusculas=False, fuente="Montserrat"), MontajeCfg())
    assert "Style: Reel,Montserrat," in ass and "p0" in ass


def test_inicios_de_escena_por_proporcion() -> None:
    textos = ["uno dos tres", "cuatro cinco", "seis siete ocho nueve y diez"]
    # el guion tiene 11 palabras y Whisper oyo 12: el mapa es proporcional (3*12/11 -> 3, 5*12/11 -> 5)
    assert inicios_de_escena(textos, pals(12)) == [0.0, 1.5, 2.5]


def test_comando_ffmpeg() -> None:
    cmd = construir_comando(MontajeCfg(), ["a.png", "b.png"], [0.0, 3.0], 6.0, "out.mp4")
    assert cmd.count("-i") == 3 and cmd[-1] == "out.mp4"
    filtro = cmd[cmd.index("-filter_complex") + 1]
    assert "concat=n=2" in filtro and "loudnorm=I=-14.0" in filtro and "d=90" in filtro
    assert "libx264" in cmd
    nv = construir_comando(MontajeCfg(codec="h264_nvenc"), ["a.png"], [0.0], 3.0, "o.mp4")
    assert "h264_nvenc" in nv and "libx264" not in nv
