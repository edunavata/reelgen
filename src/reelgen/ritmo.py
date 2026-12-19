"""Ritmo de habla medido (palabras/s) por voz, en un fichero de estado local.

La voz mide su propio ritmo tras sintetizar; el paso del guion lo usa para calcular cuantas
palabras caben en la duracion objetivo. Clave: `<proveedor>:<voice_id>`; con voz manual,
`manual:<video>` (por video).
"""

import json
import threading
from pathlib import Path

from .artefactos import escribir_atomico
from .config import Config, Secretos, raiz

_lock = threading.Lock()
PESO_MAX = 5  # media movil: las ultimas ~5 mediciones


def ruta() -> Path:
    return raiz() / "estado.json"


def clave_voz(cfg: Config, secretos: Secretos) -> str:
    return f"{cfg.voz.proveedor}:{cfg.voz.voice_id or secretos.elevenlabs_voice_id}"


def clave_manual(carpeta: Path) -> str:
    return f"manual:{carpeta.name}"


def _leer() -> dict[str, dict[str, dict[str, float]]]:
    try:
        datos = json.loads(ruta().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def consultar(clave: str) -> float | None:
    v = _leer().get("ritmo", {}).get(clave)
    return float(v["wps"]) if v and v.get("wps", 0) > 0 else None


def registrar(clave: str, wps: float) -> None:
    if wps <= 0:
        return
    with _lock:
        datos = _leer()
        previo = datos.setdefault("ritmo", {}).get(clave)
        n = min(int(previo["n"]), PESO_MAX) if previo else 0
        media = (previo["wps"] * n + wps) / (n + 1) if previo else wps
        datos["ritmo"][clave] = {"wps": round(media, 3), "n": n + 1}
        escribir_atomico(ruta(), json.dumps(datos, indent=1))
