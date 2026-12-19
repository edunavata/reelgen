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


def _w(texto: str, paso: float = 0.5) -> list[Palabra]:
    return [Palabra(w=w, ini=i * paso, fin=(i + 1) * paso) for i, w in enumerate(texto.split())]


def test_correccion_identidad() -> None:
    from reelgen.pasos.subtitulos import corregir_con_guion

    r = corregir_con_guion(_w("el pulpo nada"), "El pulpo nada")
    assert [p.w for p in r] == ["El", "pulpo", "nada"] and r[1].ini == 0.5


def test_correccion_ortografia_y_puntuacion() -> None:
    from reelgen.pasos.subtitulos import corregir_con_guion

    # Whisper oyo mal "oxigeno" y "azul"; el guion trae tildes, comas y signos
    r = corregir_con_guion(
        _w("porque usa cobre oxigeno es asul"), "Porque usa cobre, el oxígeno es azul."
    )
    assert [p.w for p in r] == ["Porque", "usa", "cobre,", "el", "oxígeno", "es", "azul."]
    assert r[0].ini == 0.0 and r[-1].fin == 3.0  # el rango temporal se conserva
    assert all(a.ini <= a.fin <= b.ini + 1e-9 for a, b in zip(r, r[1:], strict=False))


def test_correccion_numero_a_letra_reparte_el_tramo() -> None:
    from reelgen.pasos.subtitulos import corregir_con_guion

    # Whisper escribio "3" donde el guion dice "tres corazones fuertes"
    r = corregir_con_guion(_w("tiene 3 latidos"), "tiene tres corazones fuertes latidos")
    assert [p.w for p in r] == ["tiene", "tres", "corazones", "fuertes", "latidos"]
    assert r[1].ini == 0.5 and r[3].fin == 1.0  # los tres nuevos ocupan el tramo de "3"


def test_correccion_descarta_lo_que_inventa_whisper_y_rellena_lo_que_falta() -> None:
    from reelgen.pasos.subtitulos import corregir_con_guion

    r = corregir_con_guion(_w("eh el pulpo nada"), "El pulpo nada rapido")
    assert [p.w for p in r] == ["El", "pulpo", "nada", "rapido"]
    assert (
        r[0].ini == 0.5 and r[3].ini >= r[2].fin
    )  # "rapido" no estaba en el audio: tramo minimo al final
