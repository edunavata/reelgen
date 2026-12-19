"""Configuracion por capas, validada con pydantic-settings.

Precedencia (menor a mayor): defecto en codigo -> config.toml -> preset de formato
-> config.toml del video -> variables de entorno (REELGEN_SECCION__CLAVE) -> flags de la CLI.
"""

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

import pydantic
from pydantic import BaseModel, ConfigDict
from pydantic_settings import BaseSettings, SettingsConfigDict

from .errores import ConfigError

PREFIJO_ENV = "REELGEN_"


def raiz() -> Path:
    """Carpeta del proyecto (config.toml, formatos/, prompts/, assets/, videos/)."""
    if h := os.environ.get("REELGEN_HOME"):
        return Path(h)
    return Path(__file__).resolve().parents[2]


class _Seccion(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GuionCfg(_Seccion):
    proveedor: str = "claude"
    modelo: str = "sonnet"  # alias para `claude -p --model`
    modelo_openrouter: str = "anthropic/claude-sonnet-4.5"
    prompt: str = "curiosidad.md"
    estilo_visual: str = ""
    reintentos: int = 2
    si_aviso: Literal["parar", "continuar"] = "parar"  # solo en modo no interactivo
    duracion_objetivo_s: float = 32.5
    palabras_por_segundo: float = 2.9
    palabras_min: int = 85
    palabras_max: int = 100
    escenas_min: int = 9
    escenas_max: int = 12
    palabras_escena_min: int = 5
    palabras_escena_max: int = 12
    palabras_gancho_max: int = 12


class VozCfg(_Seccion):
    proveedor: str = "elevenlabs"
    modelo: str = "eleven_multilingual_v2"
    voice_id: str = ""
    duracion_max_s: float = 40.0
    atempo_max: float = 1.15
    si_excede: Literal["avisar", "regenerar"] = "avisar"


class SubtitulosCfg(_Seccion):
    proveedor: str = "whisper"
    modelo: str = "turbo"
    idioma: str = "es"
    palabras_por_grupo: int = 3
    fuente: str = "DejaVu Sans"
    tamano: int = 84
    escala_activa: float = 1.12
    margen_v: int = 620
    mayusculas: bool = True
    umbral_coincidencia: float = 0.8  # voz manual: similitud minima con el guion para corregir


class ImagenesCfg(_Seccion):
    proveedor: str = "openrouter"
    modelo: str = "google/gemini-2.5-flash-image"
    aspect_ratio: str = "9:16"
    paralelo: int = 4
    reintentos: int = 4


class MontajeCfg(_Seccion):
    ancho: int = 1080
    alto: int = 1920
    fps: int = 30
    zoom: float = 0.12
    escena_larga_s: float = 3.5
    codec: Literal["libx264", "h264_nvenc"] = "libx264"
    preset: str = "veryfast"
    preset_nvenc: str = "p4"
    crf: int = 20
    lufs: float = -14.0
    cola_s: float = 0.5  # silencio final tras la voz
    vol_musica: float = 0.12


class CliCfg(_Seccion):
    abrir_al_terminar: bool = True
    confirmar_si_coste_usd: float = 0.20


class PreciosCfg(_Seccion):
    """Aproximados, solo para la estimacion final."""

    imagen_usd: float = 0.039
    tts_usd_por_1k_caracteres: float = 0.18
    llm_openrouter_usd_por_mtok_entrada: float = 3.0
    llm_openrouter_usd_por_mtok_salida: float = 15.0


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=PREFIJO_ENV, env_nested_delimiter="__", extra="forbid", frozen=True
    )

    formato: str = "curiosidad"
    guion: GuionCfg = GuionCfg()
    voz: VozCfg = VozCfg()
    subtitulos: SubtitulosCfg = SubtitulosCfg()
    imagenes: ImagenesCfg = ImagenesCfg()
    montaje: MontajeCfg = MontajeCfg()
    precios: PreciosCfg = PreciosCfg()
    cli: CliCfg = CliCfg()


class Secretos(BaseSettings):
    """Claves: solo desde .env o el entorno. Nunca van a TOML, meta.json ni logs."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""

    def exigir(self, nombre: str) -> str:
        valor: str = getattr(self, nombre.lower())
        if not valor:
            raise ConfigError(f"Falta {nombre.upper()} en .env (copia .env.example a .env)")
        return valor


def cargar_secretos() -> Secretos:
    return Secretos(_env_file=raiz() / ".env")


# --- capas -------------------------------------------------------------------------------


def _leer_toml(ruta: Path) -> dict[str, Any]:
    if not ruta.exists():
        return {}
    try:
        return tomllib.loads(ruta.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{ruta}: TOML invalido: {e}") from e


def _fusionar(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _fusionar(out[k], v)
        else:
            out[k] = v
    return out


def _aplanar(d: dict[str, Any], pref: str = "") -> dict[str, Any]:
    plano: dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, dict):
            plano.update(_aplanar(v, f"{pref}{k}."))
        else:
            plano[f"{pref}{k}"] = v
    return plano


def _desde_env() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in os.environ.items():
        if k.startswith(PREFIJO_ENV) and k != "REELGEN_HOME":
            ruta = k[len(PREFIJO_ENV) :].lower().split("__")
            d = out
            for parte in ruta[:-1]:
                d = d.setdefault(parte, {})
            d[ruta[-1]] = v
    return out


class Resuelta(BaseModel):
    """Config final y, para cada clave, la capa de la que sale."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    cfg: Config
    origen: dict[str, str]


def cargar(
    *,
    cli: dict[str, Any] | None = None,
    carpeta_video: Path | None = None,
    home: Path | None = None,
) -> Resuelta:
    home = home or raiz()
    capas: list[tuple[str, dict[str, Any]]] = [("config.toml", _leer_toml(home / "config.toml"))]
    video = _leer_toml(carpeta_video / "config.toml") if carpeta_video else {}
    env, cli = _desde_env(), cli or {}

    # el formato se decide antes de conocer el preset: la capa mas alta que lo fije gana
    formato = "curiosidad"
    for _, capa in [*capas, ("video", video), ("env", env), ("cli", cli)]:
        formato = capa.get("formato", formato)
    preset_ruta = home / "formatos" / f"{formato}.toml"
    if not preset_ruta.exists():
        disponibles = sorted(p.stem for p in (home / "formatos").glob("*.toml"))
        raise ConfigError(
            f"Formato '{formato}' no existe en formatos/. Disponibles: {', '.join(disponibles)}"
        )
    capas += [
        (f"formato:{formato}", _leer_toml(preset_ruta)),
        ("video", video),
        ("env", env),
        ("cli", cli),
    ]

    fusion: dict[str, Any] = {}
    origen = {k: "defecto" for k in _aplanar(Config().model_dump())}
    for nombre, capa in capas:
        fusion = _fusionar(fusion, capa)
        for k in _aplanar(capa):
            origen[k] = nombre
    try:
        cfg = Config(**fusion)
    except pydantic.ValidationError as e:
        det = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        raise ConfigError(f"Configuracion invalida: {det}") from e
    return Resuelta(cfg=cfg, origen=origen)
