"""Configuracion por capas, validada con pydantic-settings.

Precedencia (menor a mayor): defecto en codigo -> config.toml -> preset de formato
-> config.toml del video -> variables de entorno (REELGEN_SECCION__CLAVE) -> flags de la CLI.
"""

import logging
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
    """Guion de una pasada: prompts/guion.md con el tono y el ejemplo del formato."""

    proveedor: str = "claude"
    modelo: str = "opus"  # alias para `claude -p --model`
    modelo_codex: str = ""  # vacío usa el modelo por defecto de codex exec
    modelo_openrouter: str = "anthropic/claude-sonnet-4.5"
    prompt: str = "guion.md"
    tono: str = (
        "divulgación con asombro. Solo datos bien establecidos; si algo es dudoso, no lo cuentes. "
        "Cada frase deja una pregunta que la siguiente responde."
    )
    ejemplo: str = ""  # un guion bueno de otra idea, en el mismo formato
    reintentos: int = 2
    visual: Literal["clasico", "local", "mixto"] = "clasico"
    presupuesto_visual_usd: float = pydantic.Field(0.30, ge=0, allow_inf_nan=False)

    @property
    def modelo_activo(self) -> str:
        if self.proveedor == "codex":
            return self.modelo_codex
        if self.proveedor == "openrouter":
            return self.modelo_openrouter
        return self.modelo


class VozCfg(_Seccion):
    proveedor: str = "elevenlabs"
    modelo: Literal["eleven_multilingual_v2", "eleven_v3"] = "eleven_multilingual_v2"
    voice_id: str = ""
    # voice_settings de ElevenLabs (entran en la huella de la voz)
    stability: float = 0.5
    similarity_boost: float = 0.75
    style: float = 0.3
    use_speaker_boost: bool = True
    speed: float = 1.0  # 0,7-1,2
    pausa_max_s: float = 0.2  # los silencios mas largos de la voz generada se recortan a esto
    duracion_max_s: float = pydantic.Field(35.0, gt=0, allow_inf_nan=False)
    si_excede: Literal["regenerar", "avisar"] = "regenerar"


class SubtitulosCfg(_Seccion):
    # tiempos por palabra de una voz manual (la generada ya trae los suyos): "elevenlabs" (forced
    # alignment, la clave necesita ese permiso) o "proporcional" (local, aproximado)
    proveedor: str = "elevenlabs"
    combinar_ms: int = 700  # palabras que caben juntas en pantalla
    tamano: int = 84
    color_activo: str = "FFD60A"  # RGB hex de la palabra que suena
    mayusculas: bool = True


class ImagenesCfg(_Seccion):
    proveedor: str = "openrouter"
    modelo: str = "google/gemini-3.1-flash-image"  # Nano Banana 2
    aspect_ratio: str = "9:16"
    estilo: str = (
        "3D animated feature film still, stylized character with expressive face, soft global "
        "illumination, rich saturated colors, cinematic lighting, shallow depth of field"
    )
    paralelo: int = 4
    revisar: bool = True  # El LLM mira la hoja de imagenes y rehace las malas (una vez)


class AnimacionCfg(_Seccion):
    """Imagen a video de las frases que el guion marca con una `animacion`."""

    proveedor: str = "openrouter"
    modelo: str = "x-ai/grok-imagine-video-1.5-lite"
    resolucion: str = "720p"
    activa: bool = True


class MontajeCfg(_Seccion):
    ancho: int = 1080
    alto: int = 1920
    fps: int = 30
    crf: int = 18
    lufs: float = -14.0
    cola_s: float = 0.6  # tras la ultima palabra
    plano_max_s: float = 3.0  # un plano fijo mas largo se parte en cortes de la misma imagen
    titular: bool = True
    musica: bool = True  # sin musica.mp3 en el video, una del catalogo segun el guion
    vol_musica: float = 0.11
    sfx: bool = True  # pop en las palabras `clave` y whoosh en los cambios de frase
    vol_sfx: float = 0.35
    vol_whoosh: float = pydantic.Field(0.15, ge=0, le=1)
    semilla: int | None = None  # None: derivada de la idea (reproducible)


class CliCfg(_Seccion):
    abrir_al_terminar: bool = True
    confirmar_si_coste_usd: float = 0.20
    max_coste_sin_tty_usd: float = 3.0  # sin TTY y sin --si, aborta si el coste estimado lo supera


class PreciosCfg(_Seccion):
    """Aproximados, solo para la estimacion previa (el coste real sale de las respuestas)."""

    imagen_usd: float = 0.068
    video_usd_por_s: float = 0.03
    tts_usd_por_1k_caracteres: float = 0.08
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
    animacion: AnimacionCfg = AnimacionCfg()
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
    """Config final, la capa de la que sale cada clave y las claves obsoletas que se ignoraron."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    cfg: Config
    origen: dict[str, str]
    ignoradas: list[str] = []


# claves de versiones anteriores: se ignoran con un aviso (cualquier otra desconocida es un error)
OBSOLETAS = {
    "carteles", "edicion", "profundidad", "parallax",
    *(f"guion.{k}" for k in (
        "premisas", "candidatos", "pulido", "proveedor_storyboard", "modelo_storyboard",
        "proveedor_critico", "modelo_critico", "estilo_visual", "si_aviso", "duracion_min_s",
        "duracion_max_s", "palabras_por_segundo", "palabras_min", "palabras_max", "escenas_min",
        "escenas_max", "palabras_escena_min", "palabras_escena_max", "palabras_gancho_max")),
    *(f"voz.{k}" for k in ("pausa_s", "atempo_max")),
    *(f"subtitulos.{k}" for k in (
        "modelo", "idioma", "palabras_por_grupo", "fuente", "escala_activa", "margen_v",
        "color_enfasis", "escala_enfasis", "umbral_coincidencia")),
    "imagenes.reintentos",
    *(f"montaje.{k}" for k in (
        "zoom", "movimiento", "codec", "preset", "preset_nvenc", "punch", "punch_s", "punch_zoom",
        "titular_s", "barra_progreso", "barra_altura", "techo_db", "ducking", "ducking_ratio",
        "musica_fade_in_s", "musica_fade_out_s", "vol_pop", "vol_transicion")),
}  # fmt: skip


def _podar(d: dict[str, Any], pref: str = "") -> list[str]:
    """Quita (y devuelve) las claves OBSOLETAS: las configs de antes siguen cargando."""
    fuera: list[str] = []
    for k in list(d):
        if pref + k in OBSOLETAS:
            fuera.append(pref + k)
            del d[k]
        elif isinstance(d[k], dict) and not pref:
            fuera += _podar(d[k], f"{k}.")
    return fuera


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
    ignoradas = _podar(fusion)
    if ignoradas:  # configs de versiones anteriores: cargan, pero se avisa una vez
        logging.getLogger("reelgen").warning(
            "Config: ignoro claves que ya no existen: %s", ", ".join(ignoradas)
        )
    try:
        cfg = Config(**fusion)
    except pydantic.ValidationError as e:
        det = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        raise ConfigError(f"Configuracion invalida: {det}") from e
    return Resuelta(
        cfg=cfg, origen={k: v for k, v in origen.items() if k not in ignoradas}, ignoradas=ignoradas
    )
