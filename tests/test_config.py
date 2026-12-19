from pathlib import Path

import pytest

from reelgen.config import cargar
from reelgen.errores import ConfigError


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (tmp_path / "formatos").mkdir()
    (tmp_path / "formatos" / "curiosidad.toml").write_text("[guion]\nescenas_max = 10\n")
    (tmp_path / "formatos" / "top5.toml").write_text("[guion]\nescenas_max = 7\n")
    return tmp_path


def test_defecto(home: Path) -> None:
    r = cargar(home=home)
    assert r.cfg.montaje.fps == 30
    assert r.origen["montaje.fps"] == "defecto"


def test_precedencia_de_capas(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (home / "config.toml").write_text(
        "[guion]\nescenas_max = 11\nreintentos = 5\n[montaje]\nfps = 24\n"
    )
    video = tmp_path / "video"
    video.mkdir()
    (video / "config.toml").write_text("[montaje]\nfps = 25\n")
    monkeypatch.setenv("REELGEN_MONTAJE__FPS", "26")

    r = cargar(home=home, carpeta_video=video)
    assert r.cfg.guion.escenas_max == 10 and r.origen["guion.escenas_max"] == "formato:curiosidad"
    assert r.cfg.guion.reintentos == 5 and r.origen["guion.reintentos"] == "config.toml"
    assert r.cfg.montaje.fps == 26 and r.origen["montaje.fps"] == "env"

    r = cargar(home=home, carpeta_video=video, cli={"montaje": {"fps": 60}})
    assert r.cfg.montaje.fps == 60 and r.origen["montaje.fps"] == "cli"


def test_el_video_gana_al_preset_y_la_cli_elige_formato(home: Path, tmp_path: Path) -> None:
    video = tmp_path / "v"
    video.mkdir()
    (video / "config.toml").write_text("[guion]\nescenas_max = 12\n")
    assert cargar(home=home, carpeta_video=video).cfg.guion.escenas_max == 12
    r = cargar(home=home, cli={"formato": "top5"})
    assert r.cfg.formato == "top5" and r.cfg.guion.escenas_max == 7


def test_clave_desconocida_falla_al_arrancar(home: Path) -> None:
    (home / "config.toml").write_text("[montaje]\nfpss = 24\n")
    with pytest.raises(ConfigError, match="fpss"):
        cargar(home=home)


def test_formato_inexistente(home: Path) -> None:
    with pytest.raises(ConfigError, match="top9.*Disponibles: curiosidad, top5"):
        cargar(home=home, cli={"formato": "top9"})
