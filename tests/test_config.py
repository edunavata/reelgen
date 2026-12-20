from pathlib import Path

import pytest

from reelgen.config import cargar
from reelgen.errores import ConfigError


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (tmp_path / "formatos").mkdir()
    (tmp_path / "formatos" / "curiosidad.toml").write_text('[guion]\ntono = "t10"\n')
    (tmp_path / "formatos" / "top5.toml").write_text('[guion]\ntono = "t7"\n')
    return tmp_path


def test_defecto(home: Path) -> None:
    r = cargar(home=home)
    assert r.cfg.montaje.fps == 30
    assert r.origen["montaje.fps"] == "defecto"


def test_precedencia_de_capas(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (home / "config.toml").write_text("[guion]\nreintentos = 5\n[montaje]\nfps = 24\n")
    video = tmp_path / "video"
    video.mkdir()
    (video / "config.toml").write_text("[montaje]\nfps = 25\n")
    monkeypatch.setenv("REELGEN_MONTAJE__FPS", "26")

    r = cargar(home=home, carpeta_video=video)
    assert r.cfg.guion.tono == "t10" and r.origen["guion.tono"] == "formato:curiosidad"
    assert r.cfg.guion.reintentos == 5 and r.origen["guion.reintentos"] == "config.toml"
    assert r.cfg.montaje.fps == 26 and r.origen["montaje.fps"] == "env"

    r = cargar(home=home, carpeta_video=video, cli={"montaje": {"fps": 60}})
    assert r.cfg.montaje.fps == 60 and r.origen["montaje.fps"] == "cli"


def test_el_video_gana_al_preset_y_la_cli_elige_formato(home: Path, tmp_path: Path) -> None:
    video = tmp_path / "v"
    video.mkdir()
    (video / "config.toml").write_text('[guion]\ntono = "t12"\n')
    assert cargar(home=home, carpeta_video=video).cfg.guion.tono == "t12"
    r = cargar(home=home, cli={"formato": "top5"})
    assert r.cfg.formato == "top5" and r.cfg.guion.tono == "t7"


def test_clave_desconocida_falla_al_arrancar(home: Path) -> None:
    (home / "config.toml").write_text("[montaje]\nfpss = 24\n")
    with pytest.raises(ConfigError, match="fpss"):
        cargar(home=home)


def test_formato_inexistente(home: Path) -> None:
    with pytest.raises(ConfigError, match="top9.*Disponibles: curiosidad, top5"):
        cargar(home=home, cli={"formato": "top9"})


def test_claves_de_versiones_anteriores_se_ignoran_con_aviso(
    home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (home / "config.toml").write_text("[parallax]\namplitud = 0.04\n[guion]\nescenas_max = 9\n")
    r = cargar(home=home)
    assert r.ignoradas == ["parallax", "guion.escenas_max"] and "parallax" in caplog.text


def test_voz_duracion_max_y_si_excede_configurables(home: Path) -> None:
    r = cargar(home=home)
    assert r.cfg.voz.duracion_max_s == 35.0 and r.cfg.voz.si_excede == "regenerar"
    (home / "config.toml").write_text('[voz]\nduracion_max_s = 25\nsi_excede = "avisar"\n')
    r = cargar(home=home)
    assert r.ignoradas == []
    assert r.cfg.voz.duracion_max_s == 25.0 and r.cfg.voz.si_excede == "avisar"
    (home / "config.toml").write_text('[voz]\nsi_excede = "otra"\n')
    with pytest.raises(ConfigError, match="si_excede"):
        cargar(home=home)
