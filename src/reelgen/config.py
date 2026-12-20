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
    premisas: int = 8  # angulos distintos antes de escribir; 0 = sin premisas
    candidatos: int = 3  # guiones para la premisa elegida; un critico se queda el mejor
    pulido: bool = True  # ultima pasada: quita relleno y afila el remate
    modelo: str = "sonnet"  # alias para `claude -p --model`
    modelo_openrouter: str = "anthropic/claude-sonnet-4.5"
    # backend y modelo por etapa; "" = los del guion (`proveedor` y su modelo). El modelo es el de
    # ese backend: alias de `claude -p` (opus, sonnet) o id de OpenRouter (anthropic/claude-opus-5.5)
    proveedor_storyboard: str = ""  # storyboard y premisas
    modelo_storyboard: str = ""
    proveedor_critico: str = ""  # puntua candidatos y el pulido
    modelo_critico: str = ""
    prompt: str = "curiosidad.md"
    estilo_visual: str = ""
    reintentos: int = 2
    si_aviso: Literal["parar", "continuar"] = "parar"  # solo en modo no interactivo
    duracion_min_s: float = 25.0
    duracion_max_s: float = 30.0
    palabras_por_segundo: float = (
        2.9  # valor por defecto; se sustituye por el ritmo medido de la voz
    )
    palabras_min: int | None = None  # None: duracion_min_s * ritmo
    palabras_max: int | None = None  # None: duracion_max_s * ritmo
    escenas_min: int = 9
    escenas_max: int = 12
    palabras_escena_min: int = 5
    palabras_escena_max: int = 12
    palabras_gancho_max: int = 12

    def limites_palabras(self, wps: float | None = None) -> tuple[int, int]:
        """(min, max) de palabras narradas: los de config o, si no, duracion x ritmo de la voz."""
        r = wps or self.palabras_por_segundo
        lo = self.palabras_min if self.palabras_min is not None else round(self.duracion_min_s * r)
        hi = self.palabras_max if self.palabras_max is not None else round(self.duracion_max_s * r)
        return lo, hi

    def escenas_max_para(self, wps: float | None = None) -> int:
        """Escenas que caben en el maximo de palabras: el gancho (3 o mas) y el resto con su
        minimo por escena mas una palabra de margen. Con el minimo justo (11 escenas en 53
        palabras) el guion no tiene por donde moverse y los candidatos fallan."""
        _, hi = self.limites_palabras(wps)
        cabe = 1 + (hi - 3) // (self.palabras_escena_min + 1)
        return max(self.escenas_min, min(self.escenas_max, cabe))


# no son reglas del guion: cambiarlos no debe rehacer guiones ni storyboards ya hechos
MODELOS_POR_ETAPA = {
    "proveedor_storyboard",
    "modelo_storyboard",
    "proveedor_critico",
    "modelo_critico",
}


def reglas_guion(g: GuionCfg) -> dict[str, Any]:
    return g.model_dump(exclude=MODELOS_POR_ETAPA)


class VozCfg(_Seccion):
    proveedor: str = "elevenlabs"
    # eleven_multilingual_v2: pausas con <break>, sin etiquetas. eleven_v3: etiquetas de emocion
    # ([excited]...) y pausas por parrafo, pero en textos largos sonaba robotica y metalica
    modelo: Literal["eleven_multilingual_v2", "eleven_v3"] = "eleven_multilingual_v2"
    voice_id: str = ""
    # voice_settings de ElevenLabs (entran en la huella de la voz)
    stability: float = 0.5  # menos = mas expresiva (con 0,35 v3 sonaba metalica); mas = monotona
    similarity_boost: float = 0.75
    style: float = 0.3  # exagera el estilo de la voz
    use_speaker_boost: bool = True
    speed: float = 1.0  # 0,7-1,2
    pausa_s: float = 0.4  # pausa entre escenas con multilingual_v2 (<break>); v3 usa parrafos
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
    color_activo: str = "FFFF00"  # RGB hex
    color_enfasis: str = "FF8C00"  # naranja
    escala_enfasis: float = 1.25
    umbral_coincidencia: float = 0.8  # voz manual: similitud minima con el guion para corregir


class CartelesCfg(_Seccion):
    """Carteles con una palabra o dato clave ("30 PAGINAS") que el storyboard marca en una
    escena; se dibujan en la pasada final cuando la voz dice su palabra."""

    max_por_reel: int = 4  # se valida en el storyboard (0 = sin carteles)
    duracion_s: float = 1.6
    fuente: str = "DejaVu Sans"
    tamano: int = 110
    color_texto: str = "FFD400"  # RGB hex, en negrita
    color_fondo: str = "141414"
    opacidad_fondo: float = 0.85
    radio: int = 36  # esquinas redondeadas (px)
    relleno: int = 44  # margen del texto dentro del fondo (px)
    posicion_y: float = 0.30  # centro del cartel (fraccion del alto)
    # subtitulos mientras hay un cartel: "reducir" (mas pequenos y tenues), "ocultar" o "normal"
    subtitulos: Literal["reducir", "ocultar", "normal"] = "reducir"
    escala_subtitulos: float = 0.7


class ImagenesCfg(_Seccion):
    proveedor: str = "openrouter"
    modelo: str = "google/gemini-2.5-flash-image"
    aspect_ratio: str = "9:16"
    paralelo: int = 4
    reintentos: int = 4


class EdicionCfg(_Seccion):
    """Editor: decide movimientos y efectos (edicion.json). `sobrio` = solo reglas, sin LLM."""

    modo: Literal["llm", "sobrio"] = "llm"
    proveedor: str = "claude"
    modelo: str = "sonnet"
    modelo_openrouter: str = "anthropic/claude-sonnet-4.5"
    prompt: str = "edicion.md"
    reintentos: int = 2
    golpe_zoom_max: int = 3
    pop_max: int = 3
    whoosh_max: int = 4
    transicion_max: int = 1
    separacion_min_s: float = 3.0  # entre eventos (salvo golpe de zoom + pop del climax)
    inicio_libre_s: float = 0.5  # sin efectos al principio, solo el titular
    animo_preferido: str = ""  # si el catalogo de musica tiene canciones con ese animo, solo esas


class ProfundidadCfg(_Seccion):
    """Mapa de profundidad por imagen (profundidad_NN.png) para el parallax."""

    proveedor: str = "depth_anything"
    modelo: str = "depth-anything/Depth-Anything-V2-Small-hf"


class ParallaxCfg(_Seccion):
    # desplazamiento extra del primer plano frente al fondo (fraccion del ancho); ~20 px por
    # escena a 1080. Mas de ~0,04 estira los contornos
    amplitud: float = 0.03
    # radio del suavizado del mapa (fraccion del ancho): evita desgarros en los contornos
    suavizado: float = 0.008
    umbral_uniforme: float = 0.15  # si el mapa varia menos (p98 - p2), la escena va sin parallax
    # en los planos con parallax: desenfoque del fondo segun la profundidad, con el foco en el
    # primer plano (sigma maximo, fraccion del ancho; 0 = sin) y vineta suave (0 = sin)
    desenfoque: float = 0.005
    vineta: float = 0.25


class MontajeCfg(_Seccion):
    ancho: int = 1080
    alto: int = 1920
    fps: int = 30
    zoom: float = 0.06  # amplitud base del movimiento de camara
    movimiento: Literal["parallax", "plano"] = "parallax"  # plano: sin mapas de profundidad
    codec: Literal["libx264", "h264_nvenc"] = "libx264"
    preset: str = "veryfast"
    preset_nvenc: str = "p4"
    crf: int = 20
    lufs: float = -14.0
    cola_s: float = 0.5  # silencio final tras la voz
    plano_max_s: float = 3.0  # ningun plano dura mas: las escenas largas se dividen
    semilla: int | None = None  # None: derivada de la idea (reproducible)
    punch: bool = True  # golpe de zoom en las palabras de enfasis
    punch_s: float = 0.4  # pulso de coseno; con menos de ~0,3 s se ve como un salto
    punch_zoom: float = 0.04
    titular: bool = True
    titular_s: float = 1.5
    barra_progreso: bool = True
    barra_altura: int = 12
    musica: bool = True  # sin musica.mp3 en el video, una aleatoria de assets/musica/
    vol_musica: float = 0.15
    techo_db: float = -1.0  # limitador final de toda la mezcla (dBTP)
    ducking: bool = True
    ducking_ratio: float = 4.0
    musica_fade_in_s: float = 1.0
    musica_fade_out_s: float = 2.0
    sfx: bool = (
        True  # assets/sfx/: whoosh_*, pop_* y transicion_* segun los eventos de edicion.json
    )
    vol_whoosh: float = 0.18
    vol_pop: float = 0.15
    vol_transicion: float = 0.15


class CliCfg(_Seccion):
    abrir_al_terminar: bool = True
    confirmar_si_coste_usd: float = 0.20
    max_coste_sin_tty_usd: float = 1.0  # sin TTY y sin --si, aborta si el coste estimado lo supera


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
    carteles: CartelesCfg = CartelesCfg()
    edicion: EdicionCfg = EdicionCfg()
    profundidad: ProfundidadCfg = ProfundidadCfg()
    montaje: MontajeCfg = MontajeCfg()
    parallax: ParallaxCfg = ParallaxCfg()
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
