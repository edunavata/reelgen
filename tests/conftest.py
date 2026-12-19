import pytest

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


@pytest.fixture
def cfg() -> Config:
    return Config()
