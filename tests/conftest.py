import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from reelgen import providers
from reelgen.config import Config, Secretos
from reelgen.pasos import montaje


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
    """Red de seguridad: un test no puede gastar dinero ni llamar a APIs por accidente."""
    falsos = {
        k: v
        for k, v in providers.REGISTRO.items()
        # proporcional es local y sin red, igual que fake; necesario para probar el fallback
        if k[1] == "fake" or k == ("align", "proporcional")
    }
    monkeypatch.setattr(providers, "REGISTRO", falsos)


def render_rapido(ctx: Any, props: dict[str, Any], destino: Path) -> None:
    """Sustituto de Remotion en los tests: un mp4 negro con la voz y la duracion de las props (y
    su hash en los metadatos: si cambian las props, cambia el fichero)."""
    seg = props["duracion"] / props["fps"]
    firma = hashlib.sha256(json.dumps(props, sort_keys=True).encode()).hexdigest()
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"color=black:s=108x192:d={seg}", "-i", str(ctx.ruta(props["voz"])), "-t", str(seg),
         "-c:v", "libx264", "-c:a", "aac", "-metadata", f"comment={firma}", str(destino)],
        check=True,
        stdin=subprocess.DEVNULL,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def _sin_remotion(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Remotion tarda ~10 s por reel: solo lo usan los tests marcados `integration`."""
    if "integration" not in request.keywords:
        monkeypatch.setattr(montaje, "renderizar", render_rapido)


@pytest.fixture
def cfg() -> Config:
    return Config()
