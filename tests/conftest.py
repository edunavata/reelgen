import pytest

from reelgen.config import Config


@pytest.fixture(autouse=True)
def _sin_env_reelgen(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    for k in list(os.environ):
        if k.startswith("REELGEN_"):
            monkeypatch.delenv(k)


@pytest.fixture
def cfg() -> Config:
    return Config()
