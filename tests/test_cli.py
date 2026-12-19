from pathlib import Path

import pytest
from typer.testing import CliRunner

from reelgen.cli import app

runner = CliRunner()


def test_reel_config_es_un_subcomando() -> None:
    r = runner.invoke(app, ["config", "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "guion.proveedor" in r.output and "fake" in r.output and "cli" in r.output


def test_idea_sin_subcomando_va_a_generar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["una idea", "--formato", "nope"])  # falla pronto y sin tocar APIs
    assert r.exit_code == 1 and "Formato 'nope' no existe" in r.output


def test_error_accionable_sin_clave(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    raiz = Path(__file__).resolve().parents[1]
    for d in ("formatos", "prompts"):
        shutil.copytree(raiz / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["una idea", "--llm", "nope"])
    assert r.exit_code == 1 and "no registrado" in r.output


def test_idea_dry_run_de_punta_a_punta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`reel "idea" --dry-run` sin subcomando: genera el mp4 y resume ruta, duracion y escenas."""
    import shutil

    raiz = Path(__file__).resolve().parents[1]
    for d in ("formatos", "prompts"):
        shutil.copytree(raiz / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["los pulpos tienen tres corazones", "--dry-run"])
    assert r.exit_code == 0, r.output
    (reel,) = (tmp_path / "videos").glob("*/reel.mp4")
    assert reel.stat().st_size > 10_000
    assert "11 escenas" in r.output and "coste" in r.output


def test_hasta_guion_en_dry_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    raiz = Path(__file__).resolve().parents[1]
    for d in ("formatos", "prompts"):
        shutil.copytree(raiz / d, tmp_path / d)
    monkeypatch.setenv("REELGEN_HOME", str(tmp_path))
    r = runner.invoke(app, ["idea", "--dry-run", "--hasta", "guion"])
    assert r.exit_code == 0, r.output
    (carpeta,) = (tmp_path / "videos").iterdir()
    assert (carpeta / "guion.json").exists() and not (carpeta / "voz.mp3").exists()
    assert "Listo hasta 'guion'" in r.output
