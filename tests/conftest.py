import pytest

from reelgen import providers, ritmo
from reelgen.config import Config, Secretos


@pytest.fixture(autouse=True)
def _sin_env_reelgen(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    # los tests nunca deben ver las claves reales del usuario
    monkeypatch.setitem(Secretos.model_config, "env_file", None)
    for k in ("OPENROUTER_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"):
        monkeypatch.delenv(k, raising=False)
    for k in list(os.environ):
        if k.startswith("REELGEN_"):
            monkeypatch.delenv(k)


@pytest.fixture(autouse=True)
def _solo_proveedores_falsos(monkeypatch: pytest.MonkeyPatch) -> None:
    """Red de seguridad: un test no puede gastar dinero ni llamar a APIs/GPU por accidente."""
    falsos = {k: v for k, v in providers.REGISTRO.items() if k[1] == "fake"}
    monkeypatch.setattr(providers, "REGISTRO", falsos)


@pytest.fixture(autouse=True)
def _estado_local_aislado(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
) -> None:
    """El ritmo medido se guarda en un estado.json temporal, nunca en el del usuario."""
    monkeypatch.setattr(ritmo, "ruta", lambda: tmp_path / "estado_local.json")  # type: ignore[operator]


@pytest.fixture
def cfg() -> Config:
    return Config()
